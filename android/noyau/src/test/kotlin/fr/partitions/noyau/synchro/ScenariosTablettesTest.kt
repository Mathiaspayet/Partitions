package fr.partitions.noyau.synchro

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.UtilisateurDistant
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.longOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.IOException
import java.time.Duration
import java.time.Instant

/** « attendu » est-il contenu dans « obtenu » ? Mêmes règles que sous_ensemble() du banc Python. */
fun sousEnsemble(attendu: JsonElement?, obtenu: JsonElement?): Boolean = when (attendu) {
    null, is JsonNull -> obtenu == null || obtenu is JsonNull
    is JsonObject -> obtenu is JsonObject && attendu.all { (cle, valeur) -> cle in obtenu && sousEnsemble(valeur, obtenu[cle]) }
    is JsonArray -> obtenu is JsonArray && obtenu.size == attendu.size && attendu.indices.all { sousEnsemble(attendu[it], obtenu[it]) }
    is JsonPrimitive -> obtenu is JsonPrimitive && obtenu !is JsonNull && attendu.isString == obtenu.isString && attendu.content == obtenu.content
}

/**
 * Rejoue contrats/synchro/tablettes.json : les étapes « tablette » passent par le VRAI moteur de
 * synchro du noyau ([MoteurSynchro] sur un [DepotMemoire]), les étapes « serveur » par
 * [ServeurSimule]. Les échanges passent par un aller-retour JSON, comme sur le réseau.
 *
 * La classe est ouverte : l'appli rejoue les mêmes scénarios sur sa base Room en remplaçant
 * [nouveauDepot] (android/app, ScenariosTablettesRoomTest).
 */
open class ScenariosTablettesTest {
    private val contrat = Contrats.lire("synchro/tablettes.json")

    /** Le dépôt de chaque tablette simulée (en mémoire ici ; Room dans les tests de l'appli). */
    protected open fun nouveauDepot(): DepotMemoire = DepotMemoire()

    private fun JsonElement?.texte() = (this as? JsonPrimitive)?.contentOrNull
    private fun JsonElement?.entier() = (this as? JsonPrimitive)?.longOrNull

    /** API vue par une tablette : le serveur simulé, avec coupure et modification pendant l'envoi. */
    private class ApiSimulee(val serveur: ServeurSimule, val profil: String, val appareil: String) : fr.partitions.noyau.synchro.ApiSynchro {
        var perdreReponse = false
        var pendant: (() -> Unit)? = null

        override fun moi() = ReponseMoi(
            utilisateur = UtilisateurDistant(profil),
            serveur = EtatServeur(revision = serveur.compteur, seuil = serveur.seuil, epoque = serveur.epoque),
        )

        override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage {
            val texte = JsonApi.encodeToString(ReponseTirage.serializer(), serveur.tirer(depuis, limite, complet))
            return JsonApi.decodeFromString(ReponseTirage.serializer(), texte)
        }

        override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
            val corps = Contrats.json.parseToJsonElement(JsonApi.encodeToString(RequeteEnvoi.serializer(), requete)).jsonObject
            val resultats = serveur.appliquer(
                corps["changements"]!!.jsonArray.map { it.jsonObject }, profil, appareil, "tablette", (corps["horloge_envoi"] as JsonPrimitive).content,
                restitution = (corps["restitution"] as? JsonPrimitive)?.booleanOrNull == true,
            )
            pendant?.invoke()
            if (perdreReponse) throw IOException("coupure : la réponse n'arrive jamais")
            return JsonApi.decodeFromString(ReponseEnvoi.serializer(), JsonObject(mapOf("resultats" to JsonArray(resultats))).toString())
        }

        override fun modifierMoi(requete: RequeteMoi) = moi()
    }

    private inner class Tablette(val nom: String, val serveur: ServeurSimule, val profil: String, appareil: String, decalageS: Long, avecAge: Boolean, limite: Int) {
        val depot = nouveauDepot().also { it.ecrireEtat(EtatSynchro(utilisateur = profil)) }
        var boot = 0L
        var debutBoot: Instant = serveur.maintenant
        val api = ApiSimulee(serveur, profil, appareil)
        val horloges = object : Horloges {
            override fun maintenant(): Instant = serveur.maintenant.plusSeconds(decalageS)
            override fun ecouleMs() = Duration.between(debutBoot, serveur.maintenant).toMillis()
            override fun boot(): Long? = if (avecAge) boot else null
        }
        val moteur = MoteurSynchro(depot, api, horloges, limite = limite, verrou = Mutex())
    }

    private inner class Banc(val scenario: JsonObject) {
        val serveur = ServeurSimule(Instant.parse(scenario["maintenant"].texte()))
        val comptes = HashMap<String, String>() // nom -> uuid du profil
        val noms = HashMap<String, String>() // uuid du profil -> nom affiché
        val appareils = HashMap<String, String>() // nom -> compte
        val tablettes = LinkedHashMap<String, Tablette>()
        val marques = HashMap<String, Long>()
        val nomScenario = scenario["nom"].texte()!!

        // Règle d'or n° 5, contrôle final (aucuneAnnotationPerdue), comme verifier_aucune_annotation_perdue du
        // banc Python : les annotations suivies (uuid -> d'où elle vient), celles qu'une personne a effacées,
        // et celles qui ne vivaient que sur le NAS quand une sauvegarde plus ancienne a été restaurée.
        val suivies = sortedMapOf<String, String>()
        val effacees = HashSet<String>()
        val perduesAvecLaBase = HashSet<String>()

        fun suivreObjetCree(d: JsonObject, origine: String) {
            val uuid = d["uuid"].texte() ?: return
            if (d["type"].texte() == "annotation" && (d["supprime"] as? JsonPrimitive)?.booleanOrNull != true) suivies.putIfAbsent(uuid, origine)
        }

        /** uuid -> nom d'une tablette qui en a une copie (pas effacée), quel qu'en soit l'auteur. */
        fun annotationsSurLesTablettes(): Map<String, String> {
            val presentes = LinkedHashMap<String, String>()
            for (t in tablettes.values) for (l in t.depot.lignes()) if (l.type == "annotation" && !l.supprime) presentes.putIfAbsent(l.uuid, t.nom)
            return presentes
        }

        fun creerObjet(d: JsonObject) {
            serveur.creerObjet(
                type = d["type"].texte()!!, uuid = d["uuid"].texte() ?: java.util.UUID.randomUUID().toString(),
                donnees = d["donnees"] as? JsonObject ?: JsonObject(emptyMap()),
                supprime = (d["supprime"] as? JsonPrimitive)?.booleanOrNull ?: false,
                directe = (d["suppression_directe"] as? JsonPrimitive)?.booleanOrNull ?: true,
                lot = d["lot"].texte(), modifieLe = d["modifie_le_contenu"].texte()?.let { Instant.parse(it) },
            )
        }

        fun charger() {
            val etat = scenario["etat_initial"] as? JsonObject ?: JsonObject(emptyMap())
            for (c in etat["comptes"]?.jsonArray.orEmpty()) {
                val o = c.jsonObject
                comptes[o["nom"].texte()!!] = o["profil"].texte()!!
                noms[o["profil"].texte()!!] = o["nom_affiche"].texte() ?: o["nom"].texte()!!
                serveur.creerObjet("utilisateur", o["profil"].texte()!!, JsonObject(mapOf("nom_affiche" to JsonPrimitive(noms[o["profil"].texte()!!]))))
            }
            for (a in etat["appareils"]?.jsonArray.orEmpty()) appareils[a.jsonObject["nom"].texte()!!] = a.jsonObject["compte"].texte()!!
            etat["objets"]?.jsonArray.orEmpty().forEach {
                creerObjet(it.jsonObject)
                suivreObjetCree(it.jsonObject, "état initial du NAS")
            }
            assertTrue("séries non prises en charge ici", etat["series"] == null)
            for (t in etat["tablettes"]?.jsonArray.orEmpty()) {
                val o = t.jsonObject
                val nom = o["nom"].texte()!!
                tablettes[nom] = Tablette(
                    nom, serveur, comptes.getValue(o["compte"].texte()!!), o["appareil"].texte()!!,
                    o["decalage_s"].entier() ?: 0, (o["age_ms"] as? JsonPrimitive)?.booleanOrNull ?: true, o["limite"].entier()?.toInt() ?: 500,
                )
            }
        }

        fun resoudre(valeur: JsonElement): JsonElement = when (valeur) {
            is JsonObject -> JsonObject(valeur.mapValues { resoudre(it.value) })
            is JsonArray -> JsonArray(valeur.map { resoudre(it) })
            is JsonPrimitive -> {
                val t = if (valeur.isString) valeur.content else null
                when {
                    t != null && t.startsWith("marque:") -> JsonPrimitive(marques.getValue(t.removePrefix("marque:")))
                    t != null && t.startsWith("actuelle:") -> JsonPrimitive(serveur.objets.getValue(t.removePrefix("actuelle:")).revision)
                    else -> valeur
                }
            }
        }

        fun ctx(numero: Int, etape: JsonObject) = "$nomScenario, étape $numero (${etape["action"].texte()})"

        fun executer() {
            charger()
            scenario["etapes"]?.jsonArray.orEmpty().forEachIndexed { i, e -> executerEtape(i + 1, e.jsonObject) }
            (scenario["attendu_final"] as? JsonObject)?.let { verifierFinal("$nomScenario, fin", it) }
            if (tablettes.isNotEmpty()) aucuneAnnotationPerdue()
        }

        fun executerEtape(numero: Int, etape: JsonObject) {
            val ou = ctx(numero, etape)
            etape["tablette"].texte()?.let { return etapeTablette(ou, tablettes.getValue(it), etape) }
            when (val action = etape["action"].texte()) {
                "avancer" -> serveur.maintenant = serveur.maintenant.plusSeconds(etape["secondes"].entier()!!)
                "marquer" -> marques[etape["nom"].texte()!!] = serveur.compteur
                "creer" -> {
                    creerObjet(etape)
                    suivreObjetCree(etape, "créée sur le NAS")
                }
                "mettre_a_la_corbeille" -> {
                    if (etape["type"].texte() == "annotation") effacees.add(etape["uuid"].texte()!!)
                    serveur.mettreALaCorbeille(etape["uuid"].texte()!!, etape["compte"].texte())
                }
                "restaurer" -> serveur.restaurer(etape["uuid"].texte()!!, etape["compte"].texte())
                "vider_corbeille" -> {
                    val aLaCorbeille = serveur.objets.values.filter { it.type == "annotation" && it.supprime }.map { it.uuid }
                    serveur.viderCorbeille()
                    effacees.addAll(aLaCorbeille.filter { it !in serveur.objets }) // vidée par une personne
                }
                "sauvegarder" -> serveur.sauvegarder()
                "restaurer_sauvegarde" -> {
                    val surLesTablettes = annotationsSurLesTablettes()
                    surLesTablettes.forEach { (uuid, nom) -> suivies.putIfAbsent(uuid, "sur $nom avant la restauration") }
                    serveur.restaurerSauvegarde(ancienNas = (etape["ancien_nas"] as? JsonPrimitive)?.booleanOrNull == true)
                    perduesAvecLaBase.addAll(suivies.keys.filter { it !in surLesTablettes && serveur.objets[it]?.type != "annotation" })
                }
                "ecrire" -> serveur.ecrire(etape["uuid"].texte()!!, etape["donnees"]!!.jsonObject, etape["compte"].texte()?.let { comptes.getValue(it) })
                "panne" -> serveur.pannes = etape["nombre"].entier()!!.toInt()
                "verifier" -> verifierFinal(ou, etape)
                "envoyer" -> {
                    val corps = resoudre(etape["corps"]!!).jsonObject
                    val appareil = etape["appareil"].texte()
                    val resultats = serveur.appliquer(
                        corps["changements"]!!.jsonArray.map { it.jsonObject }, comptes.getValue(etape["compte"].texte()!!), appareil,
                        if (appareil == null) "web" else "tablette", corps["horloge_envoi"].texte(),
                    )
                    for (c in corps["changements"]!!.jsonArray.map { it.jsonObject }.filter { it["type"].texte() == "annotation" }) {
                        val uuid = c["uuid"].texte()!!
                        if ((c["supprime"] as? JsonPrimitive)?.booleanOrNull == true) effacees.add(uuid)
                        else if (serveur.objets[uuid]?.type == "annotation") suivies.putIfAbsent(uuid, "envoyée par ${appareil ?: "le lecteur web"}")
                    }
                    verifierResultats(ou, resultats, etape["attendu"] as? JsonObject)
                }
                else -> fail("$ou : action « $action » non prise en charge par le serveur simulé")
            }
        }

        fun verifierResultats(ou: String, resultats: List<JsonElement>, attendu: JsonObject?) {
            if (attendu == null) return
            attendu["statuts"]?.let { voulus ->
                val obtenus = resultats.groupingBy { it.jsonObject["statut"].texte()!! }.eachCount()
                assertEquals("$ou : statuts ($resultats)", voulus.jsonObject.mapValues { it.value.entier()!!.toInt() }, obtenus)
            }
            for (voulu in attendu["resultats"]?.jsonArray.orEmpty()) {
                val v = voulu.jsonObject
                val trouve = resultats.lastOrNull { it.jsonObject["uuid"].texte() == v["uuid"].texte() }
                    ?: fail("$ou : pas de résultat pour ${v["uuid"]}") as JsonElement
                val simple = JsonObject(v.filterKeys { it !in setOf("message_contient", "revision_inchangee") })
                assertTrue("$ou : $v attendu, $trouve obtenu", sousEnsemble(simple, trouve))
                v["message_contient"].texte()?.let { assertTrue("$ou : message", trouve.jsonObject["message"].texte()!!.contains(it)) }
            }
        }

        fun etapeTablette(ou: String, t: Tablette, etape: JsonObject) {
            when (val action = etape["action"].texte()) {
                "creer" -> {
                    t.moteur.creer(etape["type"].texte()!!, etape["uuid"].texte()!!, etape["donnees"]!!.jsonObject)
                    if (etape["type"].texte() == "annotation") suivies.putIfAbsent(etape["uuid"].texte()!!, "créée sur ${t.nom}")
                }
                "modifier" -> t.moteur.modifier(etape["uuid"].texte()!!, etape["donnees"]!!.jsonObject)
                "supprimer" -> {
                    val ligne = t.moteur.supprimer(etape["uuid"].texte()!!)
                    if (ligne.type == "annotation") effacees.add(ligne.uuid)
                }
                "redemarrer" -> {
                    t.boot++
                    t.debutBoot = serveur.maintenant
                }
                "synchroniser" -> {
                    val bilan = t.moteur.synchroniser()
                    assertEquals("$ou : ${bilan.message}", IssueSynchro.TERMINEE, bilan.issue)
                    verifierResultats(ou, bilan.resultats.map { JsonApi.encodeToJsonElement(ResultatChangement.serializer(), it) }, etape["attendu"] as? JsonObject)
                }
                "envoyer" -> {
                    val perdre = (etape["perdre_reponse"] as? JsonPrimitive)?.booleanOrNull ?: false
                    t.api.perdreReponse = perdre
                    t.api.pendant = etape["pendant"]?.jsonArray?.let { etapes -> { etapes.forEach { etapeTablette("$ou (pendant)", t, it.jsonObject) } } }
                    val bilan = t.moteur.envoyer()
                    t.api.perdreReponse = false
                    t.api.pendant = null
                    assertEquals(ou, if (perdre) IssueSynchro.NAS_INJOIGNABLE else IssueSynchro.TERMINEE, bilan.issue)
                    verifierResultats(ou, bilan.resultats.map { JsonApi.encodeToJsonElement(ResultatChangement.serializer(), it) }, etape["attendu"] as? JsonObject)
                }
                "tirer" -> assertEquals(ou, IssueSynchro.TERMINEE, t.moteur.tirerSeulement().issue)
                "confirmer_retrait" -> {
                    val bilan = t.moteur.confirmerRetrait()
                    assertEquals("$ou : ${bilan.message}", IssueSynchro.TERMINEE, bilan.issue)
                    verifierResultats(ou, bilan.resultats.map { JsonApi.encodeToJsonElement(ResultatChangement.serializer(), it) }, etape["attendu"] as? JsonObject)
                }
                "verifier" -> verifierTablette(ou, t, etape)
                else -> fail("$ou : action de tablette « $action » inconnue")
            }
        }

        fun verifierTablette(ou: String, t: Tablette, etape: JsonObject) {
            for (voulu in etape["objets"]?.jsonArray.orEmpty()) {
                val v = voulu.jsonObject
                val ligne = t.depot.ligne(v["uuid"].texte()!!) ?: fail("$ou : ${v["uuid"]} absent de la tablette ${t.nom}") as LigneLocale
                v["donnees"]?.let { assertTrue("$ou : $it attendu sur ${t.nom}, ${ligne.donnees} obtenu", sousEnsemble(it, ligne.donnees)) }
                (v["en_attente"] as? JsonPrimitive)?.booleanOrNull?.let { assertEquals("$ou : en attente ${ligne.uuid}", it, ligne.enAttente) }
            }
            for (absent in etape["absents"]?.jsonArray.orEmpty()) {
                assertEquals("$ou : $absent devrait être absent de ${t.nom}", null, t.depot.ligne(absent.texte()!!))
            }
            etape["rejets"].entier()?.let { assertEquals("$ou : rejets ${t.depot.rejets()}", it.toInt(), t.depot.rejets().size) }
            etape["en_attente"].entier()?.let { assertEquals("$ou : file d'envoi", it.toInt(), t.moteur.file().size) }
            (etape["nombre"] as? JsonObject)?.forEach { (type, n) ->
                assertEquals("$ou : nombre de $type", n.entier()!!.toInt(), t.depot.lignes().count { it.type == type })
            }
            etape["journal_contient"].texte()?.let { mot -> assertTrue("$ou : journal ${t.depot.journal}", t.depot.journal.any { it.contains(mot) }) }
            etape["curseur"]?.let { c ->
                val voulu = if (c.texte() == "serveur") serveur.compteur else c.entier()!!
                assertEquals("$ou : curseur", voulu, t.depot.etat().curseur)
            }
            (etape["garde_fou"] as? JsonPrimitive)?.booleanOrNull?.let { assertEquals("$ou : garde-fou ${t.depot.journal}", it, t.depot.etat().gardeFou) }
        }

        fun verifierFinal(ou: String, attendu: JsonObject) {
            for (voulu in attendu["objets"]?.jsonArray.orEmpty()) {
                val v = voulu.jsonObject
                val o = serveur.objets[v["uuid"].texte()] ?: fail("$ou : ${v["uuid"]} absent du serveur") as ServeurSimule.Objet
                val obtenu = JsonApi.encodeToJsonElement(fr.partitions.noyau.modeles.ObjetSynchro.serializer(), serveur.serialiser(o)).jsonObject +
                    ("suppression_directe" to JsonPrimitive(o.directe)) + ("supprime" to JsonPrimitive(o.supprime))
                assertTrue("$ou : $v attendu, $obtenu obtenu", sousEnsemble(JsonObject(v - "type"), JsonObject(obtenu)))
            }
            for (absent in attendu["absents"]?.jsonArray.orEmpty()) {
                assertTrue("$ou : $absent devrait être effacé", absent.jsonObject["uuid"].texte() !in serveur.objets)
            }
            for (compte in attendu["compter"]?.jsonArray.orEmpty()) {
                val c = compte.jsonObject
                val n = serveur.objets.values.count { o ->
                    o.type == c["type"].texte() &&
                        ((c["supprime"] as? JsonPrimitive)?.booleanOrNull?.let { it == o.supprime } ?: true) &&
                        (c["titre_contient"].texte()?.let { (o.donnees["titre"].texte() ?: "").contains(it) } ?: true)
                }
                assertEquals("$ou : $c", c["nombre"].entier()!!.toInt(), n)
            }
            for (voulu in attendu["historique"]?.jsonArray.orEmpty()) {
                val v = voulu.jsonObject
                val lignes = serveur.historique.filter { h -> h.action == v["action"].texte() && (v["objet_uuid"].texte()?.let { it == h.objetUuid } ?: true) }
                val n = v["nombre"].entier()
                if (n != null) assertEquals("$ou : historique $v", n.toInt(), lignes.size) else assertTrue("$ou : historique $v", lignes.isNotEmpty())
                v["details_contient"].texte()?.let { mot -> assertTrue("$ou : $v", lignes.any { it.details.contains(mot) }) }
            }
            attendu["seuil"]?.let { s ->
                if (s.texte() == "positif") assertTrue(ou, serveur.seuil > 0) else assertEquals(ou, s.entier(), serveur.seuil)
            }
            (attendu["tablettes"] as? JsonObject)?.forEach { (nom, v) -> verifierTablette(ou, tablettes.getValue(nom), v.jsonObject) }
        }

        /**
         * Règle d'or n° 5, à la fin de chaque scénario (même contrôle que verifier_aucune_annotation_perdue du banc
         * Python). Toute annotation suivie (créée sur une tablette, envoyée ou créée sur le NAS, ou présente sur
         * une tablette, de n'importe quel auteur, juste avant une restauration de la base) et qu'aucune personne
         * n'a effacée doit être : sur le NAS (active, ou dans le lot d'un parent à la corbeille dont la tête est
         * encore là), ou en attente d'envoi sur une tablette, ou gardée dans les rejets d'une tablette avec sa
         * ligne « rejet » dans l'historique. Seule exception : une annotation qui ne vivait que sur le NAS quand
         * une sauvegarde plus ancienne a été restaurée (aucune copie nulle part).
         */
        fun aucuneAnnotationPerdue() {
            for ((uuid, origine) in suivies) {
                if (uuid in effacees || uuid in perduesAvecLaBase) continue
                val o = serveur.objets[uuid]?.takeIf { it.type == "annotation" }
                if (o != null && !o.supprime) continue
                if (o != null && !o.directe) {
                    // Supprimée en cascade : sauve seulement si la tête de son lot est encore à la corbeille.
                    assertTrue("$nomScenario : annotation $uuid ($origine) dans un lot sans tête à la corbeille", serveur.teteDuLot(o.lot) != null)
                    continue
                }
                val enAttente = tablettes.values.any { t -> t.depot.ligne(uuid)?.enAttente == true }
                val rejetee = tablettes.values.any { t -> t.depot.rejets().any { it.uuid == uuid } } &&
                    serveur.historique.any { it.action == "rejet" && it.objetUuid == uuid }
                val ailleurs = tablettes.values.filter { it.depot.ligne(uuid) != null }.map { it.nom }.sorted()
                assertTrue(
                    "$nomScenario : annotation $uuid ($origine) perdue : sur le NAS ${if (o != null) "à la corbeille" else "absente"}, " +
                        "sur les tablettes ${ailleurs.ifEmpty { "nulle part" }}, ni en attente ni dans les rejets",
                    enAttente || rejetee,
                )
            }
        }
    }

    @Test
    fun `tous les scenarios des tablettes`() {
        val scenarios = contrat["scenarios"]!!.jsonArray
        assertTrue(scenarios.size >= 13)
        // Tous les scénarios sont rejoués, puis les échecs sont rapportés ensemble (un par scénario).
        val echecs = scenarios.mapNotNull { s ->
            try {
                Banc(s.jsonObject).executer()
                null
            } catch (e: AssertionError) {
                "${s.jsonObject["nom"].texte()} : ${e.message}"
            }
        }
        if (echecs.isNotEmpty()) fail("${echecs.size} scénario(s) en échec :\n" + echecs.joinToString("\n\n"))
    }
}
