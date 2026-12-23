package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.ReponseTirage
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.time.Instant
import java.util.UUID

/**
 * Serveur de test en mémoire : les règles du NAS qui comptent pour le moteur de la tablette, portées
 * de `serveur/bibliotheque/echanges.py` (tirage §6.2, envoi §6.4.3 avec fusion par champ, dates
 * §6.4.4 et copie des setlists perdantes) et de `corbeille.py` (corbeille par lot, restauration,
 * vidage et seuil §4.0.5) et de `exploitation/sauvegardes.py` (restauration : le compteur ne recule
 * jamais, `revision_restauration` publié, §6.5). Il sert à rejouer `contrats/synchro/tablettes.json`
 * sans Django ; le vrai serveur est essayé par le test d'intégration (`-Pintegration`).
 *
 * À garder en miroir exact de echanges.py : une modification ne sort jamais seule de la corbeille une
 * partie mise à la corbeille directement ; en mode complet, seule la première page (depuis = 0) écarte
 * les pierres tombales. (Le seuil relu après les requêtes, étape 6 du tirage, n'a pas d'objet ici :
 * rien ne vide la corbeille pendant un tirage simulé.)
 */
class ServeurSimule(var maintenant: Instant) {
    class Objet(
        val type: String,
        val uuid: String,
        var revision: Long = 0,
        var supprime: Boolean = false,
        var directe: Boolean = false,
        var lot: String? = null,
        var modifieLe: Instant? = null,
        var donnees: JsonObject = JsonObject(emptyMap()),
        var dernierChangement: String? = null,
    ) {
        fun copie() = Objet(type, uuid, revision, supprime, directe, lot, modifieLe, donnees, dernierChangement)
    }

    /** Une ligne d'historique ; `par` : uuid du profil du compte qui a agi (null : système). */
    data class Trace(val action: String, val objetUuid: String?, val details: String, val appareil: String?, val via: String, val par: String? = null)

    val objets = LinkedHashMap<String, Objet>()
    var compteur = 0L
    var seuil = 0L
    var epoque: String = UUID.randomUUID().toString()
    /** Compteur de la dernière sauvegarde restaurée (§6.5) : 0 sans restauration ; null pour un NAS d'avant ce champ. */
    var revisionRestauration: Long? = 0
    val historique = ArrayList<Trace>()
    private var sauvegarde: Triple<List<Objet>, Long, Long>? = null

    /** Changements (création ou modification) que le NAS refusera encore en « erreur_serveur » (panne passagère). */
    var pannes = 0

    /**
     * Révision du dernier changement de droits du compte de la tablette (EtatCompte.revision_droits, §4.6) : une
     * tablette qui a tiré avant refait un tirage complet, avec « motif: droits ». 0 : aucun changement.
     * `invisibles` : objets que ce compte ne peut plus voir, absents de son tirage.
     */
    var revisionDroits = 0L
    val invisibles = HashSet<String>()

    /** Un NAS d'avant « motif: droits » : il demande la réinitialisation sans dire pourquoi. */
    var publieMotif = true

    /** L'administrateur ferme ce groupe d'objets à la personne. */
    fun fermer(uuids: Collection<String>) {
        invisibles += uuids
        revisionDroits = ++compteur
    }

    companion object {
        val CLES_PAGE = listOf("rotation", "rognage", "coupure")
        val PAGE_VIERGE = buildJsonObject {
            put("rotation", 0); put("rognage", JsonNull); put("rognage_auto", JsonNull); put("coupure", JsonNull); put("coupure_auto", JsonNull)
        }

        /** Parents « en cascade » (corbeille.PARENTS). */
        val PARENTS = mapOf(
            "partie" to listOf("oeuvre"),
            "repertoire" to listOf("ensemble", "oeuvre"),
            "pupitre" to listOf("ensemble"),
            "choix_partie" to listOf("partie", "oeuvre", "ensemble"),
            "lecture" to listOf("partie"),
            "annotation" to listOf("partie"),
            "favori" to listOf("oeuvre"),
            "morceau_archive" to listOf("ensemble", "oeuvre"),
        )

        /** Toutes les références entre objets (clés étrangères), pour le vidage de la corbeille. */
        val REFERENCES = mapOf(
            "partie" to listOf("oeuvre", "remplacee_par"),
            "repertoire" to listOf("ensemble", "oeuvre"),
            "pupitre" to listOf("ensemble", "utilisateur"),
            "choix_partie" to listOf("utilisateur", "oeuvre", "ensemble", "partie"),
            "lecture" to listOf("utilisateur", "partie"),
            "annotation" to listOf("utilisateur", "partie"),
            "favori" to listOf("utilisateur", "oeuvre"),
            "morceau_archive" to listOf("utilisateur", "ensemble", "oeuvre"),
            "setlist" to listOf("ensemble", "proprietaire"),
        )

        class Spec(val champs: Set<String>, val obligatoires: List<String>, val identite: List<String>, val proprietaire: String?, val creation: Boolean = true)

        val SPECS = mapOf(
            "annotation" to Spec(setOf("utilisateur", "partie", "page", "type", "donnees", "cree_le_client"), listOf("utilisateur", "partie", "page", "type", "donnees"), listOf("utilisateur", "partie"), "utilisateur"),
            "favori" to Spec(setOf("utilisateur", "oeuvre"), listOf("utilisateur", "oeuvre"), listOf("utilisateur", "oeuvre"), "utilisateur"),
            "morceau_archive" to Spec(
                setOf("utilisateur", "ensemble", "oeuvre"), listOf("utilisateur", "ensemble", "oeuvre"), listOf("utilisateur", "ensemble", "oeuvre"), "utilisateur",
            ),
            "choix_partie" to Spec(setOf("utilisateur", "oeuvre", "ensemble", "partie"), listOf("utilisateur", "oeuvre"), listOf("utilisateur", "oeuvre", "ensemble"), "utilisateur"),
            "lecture" to Spec(setOf("utilisateur", "partie", "derniere_position", "minutage"), listOf("utilisateur", "partie"), listOf("utilisateur", "partie"), "utilisateur"),
            "setlist" to Spec(setOf("titre", "ensemble", "type", "date", "heure", "lieu", "notes", "elements", "proprietaire"), listOf("titre"), emptyList(), null),
            "partie" to Spec(setOf("pages", "ordre_lecture", "rognage_independant"), emptyList(), emptyList(), null, creation = false),
        )

        /** Champs-références : vers un compte (profil) ou vers un objet ; « souple » : null si l'objet a disparu. */
        val COMPTES = setOf("utilisateur", "proprietaire")
        val RESTITUABLES = setOf("annotation", "favori", "choix_partie", "lecture", "morceau_archive") // echanges.TYPES_RESTITUABLES
        val REFS = mapOf("partie" to false, "oeuvre" to false, "ensemble" to false)
        fun souple(type: String, champ: String) = type == "setlist" && champ == "ensemble"

        fun defauts(type: String, donnees: JsonObject): JsonObject {
            val d: Map<String, JsonElement> = when (type) {
                "setlist" -> mapOf(
                    "titre" to JsonPrimitive(""), "ensemble" to JsonNull, "type" to JsonPrimitive("concert"), "date" to JsonNull,
                    "heure" to JsonNull, "lieu" to JsonPrimitive(""), "notes" to JsonPrimitive(""), "elements" to JsonArray(emptyList()),
                    "proprietaire" to JsonNull,
                )
                "annotation" -> mapOf("cree_le_client" to JsonNull)
                "lecture" -> mapOf("derniere_position" to JsonPrimitive(0), "minutage" to JsonNull)
                "choix_partie" -> mapOf("ensemble" to JsonNull, "partie" to JsonNull)
                "instrument" -> mapOf("groupe" to JsonPrimitive(""))
                "utilisateur" -> mapOf("nom_affiche" to JsonPrimitive(""), "couleur" to JsonPrimitive(""))
                else -> emptyMap()
            }
            return JsonObject(d + donnees)
        }
    }

    // --- écriture d'une révision (§4.0.1) ---

    private fun sauver(o: Objet, contenu: Instant?) {
        o.revision = ++compteur
        if (contenu != null) o.modifieLe = contenu
        objets[o.uuid] = o
    }

    fun serialiser(o: Objet) = ObjetSynchro(o.type, o.uuid, o.revision, o.supprime, o.modifieLe?.let { OutilsJson.texteDate(it) }, o.donnees)

    private fun ref(o: Objet, champ: String) = (o.donnees[champ] as? JsonPrimitive)?.contentOrNull

    /** Création d'un objet du NAS (état initial, import…). */
    fun creerObjet(type: String, uuid: String, donnees: JsonObject, supprime: Boolean = false, directe: Boolean = true, lot: String? = null, modifieLe: Instant? = null) {
        var d = donnees
        if (type == "partie") {
            val fichier = d["fichier"] as? JsonObject
            val nb = (fichier?.get("nb_pages") as? JsonPrimitive)?.longOrNull ?: 1
            val defauts = mutableMapOf<String, JsonElement>(
                "type" to JsonPrimitive("partie"), "instrument" to JsonNull, "transposition" to JsonPrimitive(""), "cle" to JsonPrimitive(""),
                "pupitre" to JsonPrimitive(""), "tonalite" to JsonPrimitive(""), "libelle" to JsonPrimitive(""), "ordre" to JsonPrimitive(0),
                "pages" to JsonArray(List(nb.toInt()) { PAGE_VIERGE }), "ordre_lecture" to JsonNull, "rognage_independant" to JsonPrimitive(false),
                "remplacee_par" to JsonNull, "notes" to JsonPrimitive(""),
            )
            val f = buildJsonObject {
                put("sha256", fichier?.get("sha256") ?: JsonNull); put("taille", fichier?.get("taille") ?: JsonPrimitive(1000)); put("nb_pages", nb)
            }
            d = JsonObject(defauts + d + ("fichier" to f))
        } else {
            d = defauts(type, d)
        }
        val o = Objet(type, uuid, supprime = supprime, directe = supprime && directe, lot = if (supprime) lot ?: UUID.randomUUID().toString() else null, donnees = d)
        sauver(o, modifieLe ?: maintenant.minusSeconds(3600))
    }

    // --- tirage (§6.2) ---

    fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage {
        val plafond = compteur
        val seuil = maxOf(seuil, revisionDroits)
        if (!complet && (depuis in 1 until seuil || depuis > plafond)) {
            return ReponseTirage(
                revision = 0, revisionServeur = plafond, seuil = seuil, epoque = epoque, reinitialiser = true, revisionRestauration = revisionRestauration,
                motif = if (publieMotif && depuis in 1 until revisionDroits) ReponseTirage.MOTIF_DROITS else null,
            )
        }
        // Mode complet : seule la première page (depuis = 0) écarte les pierres tombales ; une page de reprise
        // les envoie, pour retirer un objet livré par une page déjà tirée puis mis à la corbeille (§6.2 étape 3).
        val sansPierres = complet && depuis == 0L
        val candidats = objets.values.filter { it.revision > depuis && it.revision <= plafond && (!sansPierres || !it.supprime) && it.uuid !in invisibles }.sortedBy { it.revision }
        val gardes = candidats.take(limite)
        val ecartes = candidats.size > limite
        return ReponseTirage(
            revision = if (ecartes) gardes.last().revision else plafond, revisionServeur = plafond, seuil = seuil, epoque = epoque,
            encore = ecartes, objets = gardes.map { serialiser(it) }, revisionRestauration = revisionRestauration,
        )
    }

    // --- corbeille (§4.0.5) ---

    private fun parents(o: Objet) = PARENTS[o.type].orEmpty().mapNotNull { ref(o, it) }.mapNotNull { objets[it] }

    private fun dependants(o: Objet): List<Objet> {
        val resultat = ArrayList<Objet>()
        var front = listOf(o.uuid)
        val vus = HashSet<String>()
        while (front.isNotEmpty()) {
            val enfants = objets.values.filter { e -> !e.supprime && e.uuid !in vus && parents(e).any { it.uuid in front } }
            enfants.forEach { vus.add(it.uuid) }
            resultat.addAll(enfants)
            front = enfants.map { it.uuid }
        }
        return resultat
    }

    /** La tête d'un lot (la ligne mise directement à la corbeille), ou null : lot orphelin (corbeille.tete_du_lot). */
    fun teteDuLot(lot: String?): Objet? = lot?.let { l -> objets.values.firstOrNull { it.lot == l && it.supprime && it.directe } }

    fun mettreALaCorbeille(uuid: String, par: String?) {
        val o = objets.getValue(uuid)
        val dependants = dependants(o)
        val lot = UUID.randomUUID().toString()
        o.supprime = true; o.directe = true; o.lot = lot
        sauver(o, maintenant)
        for (d in dependants) {
            d.supprime = true; d.directe = false; d.lot = lot
            sauver(d, null)
        }
        historique.add(Trace("corbeille", uuid, "", null, "web"))
    }

    fun restaurer(uuid: String, par: String?) {
        restaurerLot(objets.getValue(uuid), HashSet())
        historique.add(Trace("restaurer", uuid, "", null, "web"))
    }

    private fun restaurerLot(o: Objet, vus: MutableSet<String>) {
        val lot = o.lot
        val lignes = if (lot != null) {
            if (!vus.add(lot)) return
            objets.values.filter { it.lot == lot }.sortedBy { it.revision }
        } else {
            listOf(o)
        }
        for (ligne in lignes) for (p in parents(ligne)) if (p.supprime && p.lot != lot) restaurerLot(p, vus)
        for (ligne in lignes) {
            if (!ligne.supprime) continue
            ligne.supprime = false; ligne.directe = false; ligne.lot = null
            sauver(ligne, null)
        }
    }

    fun viderCorbeille() {
        val affiches = setOf("oeuvre", "partie", "ensemble", "setlist")
        val lots = objets.values.filter { it.type in affiches && it.supprime && it.directe }.mapNotNull { it.lot }.toSet()
        val purge = objets.values.filter { it.lot != null && it.lot in lots }.map { it.uuid }.toMutableSet()
        val aDetacher = HashSet<String>()
        var nouveau = true
        while (nouveau) {
            nouveau = false
            for (o in objets.values) {
                if (o.uuid in purge) continue
                for (champ in REFERENCES[o.type].orEmpty()) {
                    val cible = ref(o, champ) ?: continue
                    if (cible !in purge) continue
                    if ((o.type == "setlist" && champ == "ensemble" || o.type == "partie" && champ == "remplacee_par") && !o.supprime) {
                        aDetacher.add(o.uuid)
                    } else if (purge.add(o.uuid)) {
                        nouveau = true
                    }
                }
            }
        }
        if (purge.isEmpty()) return
        seuil = maxOf(seuil, purge.maxOf { objets.getValue(it).revision })
        for (uuid in aDetacher) {
            val o = objets.getValue(uuid)
            val champ = if (o.type == "setlist") "ensemble" else "remplacee_par"
            o.donnees = JsonObject(o.donnees + (champ to JsonNull))
            sauver(o, null)
        }
        purge.forEach { objets.remove(it) }
        historique.add(Trace("vider_corbeille", null, "", null, "web"))
    }

    // --- écriture faite sur le site web (setlists.enregistrer_setlist) ---

    /** `par` : uuid du profil du compte connecté au site (ou à Claude, `via` = « claude »). */
    fun ecrire(uuid: String, donnees: JsonObject, par: String? = null, via: String = "web") {
        val o = objets.getValue(uuid)
        val avant = o.donnees
        o.donnees = JsonObject(o.donnees + donnees)
        if (OutilsJson.egaux(avant, o.donnees)) return
        sauver(o, maintenant)
        historique.add(Trace("modifier", uuid, "{\"avant\": $avant, \"apres\": ${o.donnees}}", null, via, par))
    }

    /**
     * Le nom de qui écrit une version (setlists.nom_source) : l'appareil ; « Claude » ; sinon le nom affiché
     * du compte suivi de « site web » (« Sacha, site web »), ou « site web » sans compte connu.
     */
    fun nomSource(appareil: String?, via: String, par: String?): String {
        if (appareil != null) return appareil
        if (via == "claude") return "Claude"
        val nom = par?.let { (objets[it]?.donnees?.get("nom_affiche") as? JsonPrimitive)?.contentOrNull }?.trim().orEmpty()
        return if (nom.isNotEmpty()) "$nom, site web" else "site web"
    }

    // --- sauvegarde et restauration de la base (§6.5) ---

    fun sauvegarder() {
        sauvegarde = Triple(objets.values.map { it.copie() }, compteur, seuil)
    }

    /**
     * Comme sauvegardes.restaurer() : données de la sauvegarde, nouvelle époque, et le compteur reprend au
     * plus grand des deux (jamais un numéro redonné), avec M = celui de la sauvegarde publié (§6.5).
     * `ancienNas` : un NAS d'avant ce correctif, qui recopiait le compteur tel quel et ne publiait pas M.
     */
    fun restaurerSauvegarde(ancienNas: Boolean = false) {
        val (copies, c, _) = sauvegarde ?: error("aucune sauvegarde")
        objets.clear()
        copies.forEach { objets[it.uuid] = it.copie() }
        if (ancienNas) {
            compteur = c
            revisionRestauration = null
        } else {
            compteur = maxOf(c, compteur)
            revisionRestauration = c
        }
        epoque = UUID.randomUUID().toString()
    }

    // --- envoi (§6.4.3) ---

    class Contexte(val profil: String, val appareil: String?, val via: String, val maintenant: Instant, val horloge: Instant?, val restitution: Boolean = false)

    private class Refus(val code: String, val precision: String = "") : Exception(code)

    private class Unite(val nom: String, val champ: String, val recu: JsonElement, val aBase: Boolean, val base: JsonElement?, val serveur: JsonElement?, val index: Int? = null)

    private fun date(ch: JsonObject, ctx: Contexte): Instant {
        val age = (ch["age_ms"] as? JsonPrimitive)?.longOrNull
        val modifieLe = OutilsJson.lireDate((ch["modifie_le"] as? JsonPrimitive)?.contentOrNull)
        val d = when {
            age != null -> ctx.maintenant.minusMillis(age)
            modifieLe != null && ctx.horloge != null -> modifieLe.plusMillis(ctx.maintenant.toEpochMilli() - ctx.horloge.toEpochMilli())
            modifieLe != null -> modifieLe
            else -> ctx.maintenant
        }
        return if (d.isAfter(ctx.maintenant)) ctx.maintenant else d
    }

    /** `restitution` : envoi marqué « restitution » (echanges.appliquer_changements), ignoré sans appareil. */
    fun appliquer(changements: List<JsonObject>, profil: String, appareil: String?, via: String, horlogeEnvoi: String?, restitution: Boolean = false): List<JsonObject> {
        val ctx = Contexte(profil, appareil, via, maintenant, OutilsJson.lireDate(horlogeEnvoi), restitution && appareil != null)
        val resultats = changements.map { traiter(it, ctx) }
        historique.add(Trace("synchro", null, "", appareil, via, profil))
        return resultats
    }

    private fun texte(e: JsonElement?) = (e as? JsonPrimitive)?.takeIf { it.isString }?.content

    private fun traiter(ch: JsonObject, ctx: Contexte): JsonObject {
        val uuid = texte(ch["uuid"])
        val id = texte(ch["id_changement"])
        val type = texte(ch["type"])
        val spec = SPECS[type]
        try {
            if (spec == null || uuid == null || id == null || ch["donnees"] !is JsonObject) throw Refus("changement_invalide", "forme")
            val donnees = ch["donnees"] as JsonObject
            if (!spec.champs.containsAll(donnees.keys)) throw Refus("changement_invalide", "champ")
            // echanges._normaliser_page : une tablette n'écrit que ces réglages (jamais « decoupe », §5.3).
            val reglages = (donnees["pages"] as? JsonObject)?.values.orEmpty()
            if (reglages.any { r -> r !is JsonObject || r.isEmpty() || !CLES_PAGE.containsAll(r.keys) }) throw Refus("changement_invalide", "pages")
            val ligne = objets[uuid]?.takeIf { it.type == type }
            // Seul le renvoi identique d'une restitution déjà appliquée échappe à la règle du propriétaire.
            val renvoiRestitution = ligne != null && restitution(ch, type!!, ctx) && ligne.dernierChangement == id
            if (ligne != null && spec.proprietaire != null && !renvoiRestitution && ref(ligne, spec.proprietaire) != ctx.profil) throw Refus("proprietaire")
            val idempotent = ligne != null &&
                (ligne.dernierChangement == id || type == "setlist" && historique.any { it.objetUuid == uuid && it.details.contains(id) })
            if (!idempotent && pannes > 0) {
                // Panne passagère (exception imprévue dans echanges._traiter) : refusé sans trace dans l'historique.
                pannes--
                return resultat(uuid, id, "refuse", "erreur_serveur", "Le serveur n'a pas pu enregistrer cette modification. (détail n° 0000)")
            }
            val (statut, message) = when {
                ligne == null -> creer(ch, type!!, uuid, id, spec, ctx)
                idempotent -> "applique" to ""
                else -> modifier(ligne, ch, spec, ctx)
            }
            return resultat(uuid, id, statut, null, message)
        } catch (r: Refus) {
            historique.add(Trace("rejet", uuid, JsonApi.encodeToString(JsonObject.serializer(), ch), ctx.appareil, ctx.via, ctx.profil))
            return resultat(uuid, id, "refuse", r.code, "Refusé : ${r.code} ${r.precision}".trim())
        }
    }

    private fun resultat(uuid: String?, id: String?, statut: String, erreur: String?, message: String): JsonObject {
        val o = uuid?.let { objets[it] }
        return buildJsonObject {
            put("uuid", uuid); put("id_changement", id); put("statut", statut)
            if (erreur != null) put("erreur", erreur)
            if (o != null) put("revision", o.revision)
            put("message", message)
            if (o != null) put("objet", JsonApi.encodeToJsonElement(ObjetSynchro.serializer(), serialiser(o)))
        }
    }

    /** echanges._restitution : envoi marqué d'une tablette, type restituable, création entière. */
    private fun restitution(ch: JsonObject, type: String, ctx: Contexte): Boolean {
        val base = ch["base"] as? JsonObject
        return ctx.restitution && type in RESTITUABLES && (ch["supprime"] as? JsonPrimitive)?.booleanOrNull != true &&
            ((ch["base_revision"] as? JsonPrimitive)?.longOrNull ?: 0L) == 0L && (base == null || base.isEmpty())
    }

    /** Le NAS simulé n'a ni rôle ni partage : ses comptes se partagent tout, comme dans les scénarios (cercle du §6.4.1). */
    private fun resoudre(type: String, donnees: JsonObject, spec: Spec, ctx: Contexte, restitution: Boolean = false) {
        for ((nom, valeur) in donnees) {
            val v = texte(valeur) ?: continue
            if (nom in COMPTES) {
                if (nom == spec.proprietaire && v != ctx.profil && !(restitution && objets[v]?.type == "utilisateur")) throw Refus("proprietaire")
            } else if (nom in REFS && objets[v] == null && !souple(type, nom)) {
                throw Refus("parent_efface", nom)
            }
        }
    }

    private fun rangerSiParentALaCorbeille(o: Objet) {
        if (o.supprime) return
        val parent = parents(o).firstOrNull { it.supprime } ?: return
        o.supprime = true; o.directe = false; o.lot = parent.lot ?: UUID.randomUUID().toString()
    }

    private fun creer(ch: JsonObject, type: String, uuid: String, id: String, spec: Spec, ctx: Contexte): Pair<String, String> {
        if ((ch["supprime"] as? JsonPrimitive)?.booleanOrNull == true) return "applique" to ""
        if (!spec.creation) throw Refus("objet_efface")
        val baseRevision = (ch["base_revision"] as? JsonPrimitive)?.longOrNull ?: 0
        val base = ch["base"] as? JsonObject
        val restituee = restitution(ch, type, ctx)
        if (baseRevision != 0L || (base != null && base.isNotEmpty())) {
            if (ctx.restitution && type in RESTITUABLES) throw Refus("proprietaire")
            throw Refus("objet_efface", "renvoyer en entier")
        }
        val donnees = ch["donnees"] as JsonObject
        spec.obligatoires.firstOrNull { it !in donnees }?.let { throw Refus("changement_invalide", "« $it » manque") }
        resoudre(type, donnees, spec, ctx, restituee)
        var d = defauts(type, donnees)
        if (type == "setlist") {
            val ens = texte(d["ensemble"])
            if (ens != null && objets[ens] == null) d = JsonObject(d + ("ensemble" to JsonNull))
        }
        val o = Objet(type, uuid, donnees = d, dernierChangement = id)
        rangerSiParentALaCorbeille(o)
        val proprietaire = spec.proprietaire?.let { texte(donnees[it]) }
        val rendue = restituee && proprietaire != null && proprietaire != ctx.profil
        // Copie rendue sans date : gardée sans date, elle ne gagne jamais contre son auteur (echanges._creer).
        val datee = texte(ch["modifie_le"]) != null || (ch["age_ms"] as? JsonPrimitive)?.longOrNull != null
        sauver(o, if (rendue && !datee) null else date(ch, ctx))
        if (type == "setlist") historique.add(Trace("creer", uuid, "{\"id_changement\": \"$id\"}", ctx.appareil, ctx.via, ctx.profil))
        if (rendue) {
            // echanges._tracer_restitution : une ligne « creer » par objet rendu pour un autre compte.
            historique.add(
                Trace("creer", uuid, "{\"restitution\": true, \"restituee_par\": \"${ctx.appareil}\", \"proprietaire\": \"$proprietaire\", \"id_changement\": \"$id\"}", ctx.appareil, ctx.via, ctx.profil),
            )
        }
        return "applique" to ""
    }

    private fun pageServeur(o: Objet, index: Int): JsonObject {
        val page = (o.donnees["pages"] as? JsonArray)?.getOrNull(index) as? JsonObject ?: JsonObject(emptyMap())
        return JsonObject(PAGE_VIERGE + page)
    }

    private fun unites(ch: JsonObject, o: Objet): List<Unite> {
        val donnees = ch["donnees"] as JsonObject
        val base = ch["base"] as? JsonObject ?: JsonObject(emptyMap())
        val resultat = ArrayList<Unite>()
        for ((nom, valeur) in donnees) {
            if (nom == "pages" && valeur is JsonObject) {
                for ((indexTexte, reglages) in valeur) {
                    val index = indexTexte.toInt()
                    val r = reglages as JsonObject
                    val page = pageServeur(o, index)
                    val basePage = (base["pages"] as? JsonObject)?.get(indexTexte) as? JsonObject
                    val aBase = basePage != null && r.keys.all { it in basePage }
                    resultat.add(
                        Unite(
                            "pages/$index", "pages", r, aBase, if (aBase) JsonObject(r.keys.associateWith { basePage!![it]!! }) else null,
                            JsonObject(r.keys.associateWith { page[it] ?: JsonNull }), index,
                        ),
                    )
                }
            } else {
                resultat.add(Unite(nom, nom, valeur, nom in base, base[nom], o.donnees[nom] ?: JsonNull))
            }
        }
        return resultat
    }

    private fun appliquerUnite(o: Objet, u: Unite) {
        if (u.champ == "pages") {
            val pages = (o.donnees["pages"] as? JsonArray)?.toMutableList() ?: mutableListOf()
            while (pages.size <= u.index!!) pages.add(PAGE_VIERGE)
            pages[u.index] = JsonObject(PAGE_VIERGE + (pages[u.index] as JsonObject) + (u.recu as JsonObject))
            o.donnees = JsonObject(o.donnees + ("pages" to JsonArray(pages)))
        } else {
            o.donnees = JsonObject(o.donnees + (u.champ to u.recu))
        }
    }

    private fun egal(a: JsonElement?, b: JsonElement?) = OutilsJson.egaux(a, b)

    /**
     * Qui a écrit la version actuelle du contenu d'une setlist (setlists.auteur_version) : seules les
     * écritures de contenu comptent (« creer », « modifier ») ; ni une restauration, ni une mise à la
     * corbeille, ni un rejet ou un conflit ne font de quelqu'un l'auteur d'une version.
     */
    fun auteurVersion(uuid: String): String {
        val derniere = historique.lastOrNull { it.objetUuid == uuid && it.action in setOf("creer", "modifier") }
            ?: return nomSource(null, "web", null)
        return nomSource(derniere.appareil, derniere.via, derniere.par)
    }

    private fun modifier(o: Objet, ch: JsonObject, spec: Spec, ctx: Contexte): Pair<String, String> {
        val donnees = ch["donnees"] as JsonObject
        // Auteur de la version actuelle d'une setlist, lu AVANT toute écriture et toute trace de ce
        // changement (comme echanges._modifier : sa propre ligne « modifier » ne doit pas lui donner le nom
        // de la tablette qui écrit).
        val auteurServeur = if (o.type == "setlist") auteurVersion(o.uuid) else null
        for (nom in spec.identite) {
            if (nom in donnees && !egal(donnees[nom], o.donnees[nom])) {
                if (nom == spec.proprietaire) throw Refus("proprietaire")
                throw Refus("changement_invalide", "« $nom » ne change pas")
            }
        }
        resoudre(o.type, donnees, spec, ctx)
        val unites = unites(ch, o)
        val etat = if (!o.supprime) "actif" else if (o.directe) "directe" else "cascade"
        val supprimeRecu = (ch["supprime"] as? JsonPrimitive)?.booleanOrNull ?: false
        val baseRevision = (ch["base_revision"] as? JsonPrimitive)?.longOrNull ?: 0
        val date = date(ch, ctx)
        val memeEtat = supprimeRecu == o.supprime && (!supprimeRecu || etat == "directe")
        if (memeEtat && unites.all { egal(it.recu, it.serveur) }) return "applique" to ""

        val conflit = o.revision > baseRevision
        val type = o.type
        fun plusRecent() = o.modifieLe == null || date.isAfter(o.modifieLe)
        var suppressionRefusee = false
        var perteTotale = false
        var nouvelEtat = etat
        var restauree = false
        var serveurPerdant = false
        if (supprimeRecu) {
            if (etat == "actif") {
                if (!conflit || type in setOf("annotation", "favori", "morceau_archive")) {
                    nouvelEtat = "directe"
                    serveurPerdant = conflit && type == "annotation"
                } else if (type == "setlist") {
                    suppressionRefusee = true
                } else if (plusRecent()) {
                    nouvelEtat = "directe"; serveurPerdant = true
                } else {
                    suppressionRefusee = true
                }
            } else if (etat == "cascade") {
                nouvelEtat = "directe"
            }
        } else if (etat == "directe") {
            if (type == "partie") {
                // Jamais sortie seule de la corbeille par une modification (echanges._modifier) : la
                // modification est fusionnée sur la ligne supprimée, comme pour une cascade.
            } else if (!conflit || type in setOf("setlist", "favori", "choix_partie", "lecture", "morceau_archive")) {
                nouvelEtat = "actif"; restauree = true
            } else {
                perteTotale = true
            }
        }
        val appliquees = ArrayList<Unite>()
        val perdues = ArrayList<Unite>()
        val gagnees = ArrayList<Unite>()
        if (!suppressionRefusee && !perteTotale) {
            val recuSApplique = !conflit || (restauree && type in setOf("favori", "choix_partie", "lecture", "morceau_archive"))
            for (u in unites) {
                if (recuSApplique || (u.aBase && egal(u.serveur, u.base))) {
                    if (!egal(u.recu, u.serveur)) appliquees.add(u)
                } else if (egal(u.serveur, u.recu)) {
                    continue
                } else if (plusRecent()) {
                    appliquees.add(u); gagnees.add(u)
                } else {
                    perdues.add(u)
                }
            }
        }
        val estConflit = perdues.isNotEmpty() || suppressionRefusee || perteTotale
        val instantane = o.donnees
        appliquees.forEach { appliquerUnite(o, it) }
        if (nouvelEtat != etat) {
            if (nouvelEtat == "directe") {
                o.supprime = true; o.directe = true; o.lot = UUID.randomUUID().toString()
            } else if (nouvelEtat == "actif") {
                o.supprime = false; o.directe = false; o.lot = null
                rangerSiParentALaCorbeille(o)
            }
        }
        val contenuChange = appliquees.isNotEmpty() || nouvelEtat != etat
        o.dernierChangement = texte(ch["id_changement"])
        val ancienne = o.modifieLe
        sauver(o, if (contenuChange) (if (ancienne != null && ancienne.isAfter(date)) ancienne else date) else null)
        val id = texte(ch["id_changement"]) ?: ""
        if (contenuChange && type == "setlist") historique.add(Trace("modifier", o.uuid, "{\"id_changement\": \"$id\"}", ctx.appareil, ctx.via, ctx.profil))
        if (restauree && type == "setlist") historique.add(Trace("restaurer", o.uuid, "{\"id_changement\": \"$id\"}", ctx.appareil, ctx.via, ctx.profil))
        var copie: String? = null
        if (type == "setlist" && (perdues.isNotEmpty() || gagnees.isNotEmpty())) copie = copierSetlistPerdante(o, instantane, unites, perdues.isNotEmpty(), id, ctx, auteurServeur)
        if (estConflit || gagnees.isNotEmpty() || serveurPerdant) {
            // Les deux versions sont notées dans le détail, comme echanges._tracer_conflit.
            historique.add(
                Trace("conflit", o.uuid, "{\"id_changement\": \"$id\", \"copie\": ${copie?.let { "\"$it\"" } ?: "null"}, \"serveur\": $instantane, \"recu\": $donnees}", ctx.appareil, ctx.via, ctx.profil),
            )
        }
        val titreCopie = copie?.let { texte(objets[it]?.donnees?.get("titre")) }
        val message = when {
            perteTotale && type == "annotation" -> "Cette annotation avait été effacée entre-temps : la modification n'a pas été gardée."
            perteTotale -> "Cet élément avait été supprimé entre-temps : la modification n'a pas été gardée."
            suppressionRefusee -> "Cet élément a été modifié ailleurs entre-temps : il n'a pas été supprimé."
            titreCopie != null && perdues.isNotEmpty() -> "Une version plus récente était déjà sur le NAS ; la vôtre est gardée dans la setlist « $titreCopie »."
            titreCopie != null -> "Votre version a été gardée ; l'autre est gardée dans la setlist « $titreCopie »."
            perdues.isNotEmpty() -> "Une version plus récente était déjà sur le NAS : elle a été gardée."
            appliquees.isNotEmpty() && o.supprime && !supprimeRecu ->
                "Cet élément est à la corbeille : la modification est gardée avec elle et reviendra si on la restaure."
            else -> ""
        }
        return (if (estConflit) "conflit" else "applique") to message
    }

    private fun copierSetlistPerdante(o: Objet, instantane: JsonObject, unites: List<Unite>, tabletteAPerdu: Boolean, id: String, ctx: Contexte, auteurServeur: String?): String {
        historique.firstOrNull { it.action == "conflit" && it.objetUuid == o.uuid && it.details.contains(id) && !it.details.contains("\"copie\": null") }
            ?.let { return Regex("\"copie\": \"([^\"]+)\"").find(it.details)!!.groupValues[1] }
        var version = instantane
        val source: String
        if (tabletteAPerdu) {
            unites.forEach { version = JsonObject(version + (it.champ to it.recu)) }
            source = nomSource(ctx.appareil, ctx.via, ctx.profil)
        } else {
            source = auteurServeur ?: nomSource(null, "web", null) // lu avant les traces de ce changement (setlists.auteur_version)
        }
        val titre = ((version["titre"] as? JsonPrimitive)?.contentOrNull ?: "Setlist") + " (version de $source)"
        val uuid = UUID.randomUUID().toString()
        sauver(Objet("setlist", uuid, donnees = JsonObject(version + ("titre" to JsonPrimitive(titre)))), maintenant)
        historique.add(Trace("creer", uuid, "{\"origine\": \"${o.uuid}\", \"id_changement\": \"$id\"}", ctx.appareil, ctx.via, ctx.profil))
        return uuid
    }
}
