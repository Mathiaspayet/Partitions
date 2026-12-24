package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.Changement
import fr.partitions.noyau.modeles.EtatTablette
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.IOException
import java.util.UUID
import kotlin.math.max

/** Comment s'est terminée une synchro. */
enum class IssueSynchro {
    TERMINEE,
    DEJA_EN_COURS, // une autre synchro tournait : celle-ci s'est arrêtée aussitôt
    SCENE, // mode scène : arrêt propre, rien n'est montré
    JETON_REFUSE, // 401 : « Tablette déconnectée du NAS : reliez-la de nouveau » ; rien n'est effacé
    MAJ_REQUISE, // version_app_minimale : la lecture continue, la synchro attend la mise à jour
    NAS_INJOIGNABLE, // éteint ou hors de portée : tout reste disponible hors ligne
    ERREUR,
}

data class BilanSynchro(
    val issue: IssueSynchro,
    val resultats: List<ResultatChangement> = emptyList(),
    val message: String? = null,
) {
    /** Nombre de changements par statut (applique, conflit, refuse). */
    val statuts: Map<String, Int> get() = resultats.groupingBy { it.statut }.eachCount()
}

/**
 * Ce que l'appli fait après le tirage (§12.3 règle 2) : état des imports envoyés, recalcul du
 * périmètre, téléchargements. Elle appelle `continuer()` avant chaque fichier et s'arrête s'il
 * renvoie faux (mode scène). Elle renvoie l'état à envoyer au NAS par PATCH /moi (ou null).
 */
fun interface SuiteSynchro {
    fun apresTirage(continuer: () -> Boolean): EtatTablette?
}

/**
 * Moteur de synchro de la tablette (architecture §12.3, §6.2 à §6.5). Mêmes règles que le modèle de
 * référence `TabletteSimulee` du banc Python (`serveur/bibliotheque/tests/test_echanges_banc.py`),
 * rejoué ici sur `contrats/synchro/tablettes.json`.
 *
 * Règles d'or : un changement n'est jamais perdu (il est acquitté, rebasé, renvoyé ou gardé dans les
 * rejets) ; une ligne en attente n'est jamais écrasée par le tirage ; un 401 n'efface rien.
 */
class MoteurSynchro(
    private val depot: Depot,
    private val api: ApiSynchro,
    private val horloges: Horloges = Horloges.SYSTEME,
    private val modeScene: () -> Boolean = { false },
    private val limite: Int = 500,
    private val versionCode: Long? = null,
    private val suite: SuiteSynchro? = null,
    private val enSuspens: (LigneLocale) -> Boolean = { false },
    private val verrou: Mutex = VERROU_GLOBAL,
    private val nouvelId: () -> String = { UUID.randomUUID().toString() },
) {
    companion object {
        /** Une seule synchro à la fois dans tout le processus (§12.3 règle 1). */
        val VERROU_GLOBAL = Mutex()
        const val CHANGEMENTS_PAR_LOT = 200
        const val OCTETS_PAR_LOT = 900_000 // sous la limite de 1 Mo du NAS, enveloppe comprise
        const val GARDE_FOU = "garde-fou : le NAS a beaucoup moins de partitions que la tablette, rien n'a été retiré"

        /** Journal d'une réinitialisation « motif: droits » : voulue par l'administrateur, donc sans garde-fou des 50 %. */
        const val DROITS_CHANGES = "Les formations ou les partages de ce compte ont changé sur le NAS : la tablette se remet à jour. Vos annotations restent sur le NAS."

        /** Texte du bandeau du garde-fou (§6.3 étape 5), affiché hors scène avec le bouton qui appelle [confirmerRetrait]. */
        const val TEXTE_GARDE_FOU = "Le NAS a beaucoup moins de partitions que la tablette : rien n'a été retiré."

        /**
         * `revisionBase` d'une ligne dont la base n'a plus de numéro fiable (réconciliation après une
         * restauration du NAS, §12.3 règle 8 b) : elle part avec `base_revision: 0`, donc le NAS fusionne
         * champ par champ ; les champs modifiés depuis `donneesBase` partent avec leur base, les autres
         * sans base (tranchés par la date, §6.4.3 étape 6). Le NAS ne donne jamais la révision 0.
         */
        const val REVISION_INCONNUE = 0L

        /** Refus d'une panne passagère du NAS : le changement est gardé et renvoyé (contrats/erreurs.json). */
        const val ERREUR_SERVEUR = "erreur_serveur"

        /** Refus d'un objet dont la partie ou l'œuvre n'est plus sur le NAS (contrats/erreurs.json). */
        const val PARENT_EFFACE = "parent_efface"
    }

    private class Interrompue : Exception()

    private val profil: String? get() = depot.etat().utilisateur

    // ------------------------------------------------------------------------------------------
    // Modifications locales (hors ligne)
    // ------------------------------------------------------------------------------------------

    private fun toucher(ligne: LigneLocale) = ligne.copy(
        versionLocale = ligne.versionLocale + 1,
        modifieLe = OutilsJson.texteDate(horloges.maintenant()),
        ecouleMs = horloges.ecouleMs(),
        boot = horloges.boot(),
    )

    /** Création locale (annotation, setlist, favori…) : l'auteur est l'utilisateur du jeton. */
    fun creer(type: String, uuid: String, donnees: JsonObject): LigneLocale = depot.transaction {
        val ligne = toucher(LigneLocale(type = type, uuid = uuid, donnees = donnees, auteur = profil))
        depot.ecrire(ligne)
        ligne
    }

    /**
     * Modification locale : les champs donnés remplacent les anciens. Pour `pages`, un objet
     * `{"2": {"rotation": 90}}` ne change que les réglages cités de la page 2.
     */
    fun modifier(uuid: String, champs: JsonObject): LigneLocale = depot.transaction {
        val ligne = depot.ligne(uuid) ?: throw IllegalArgumentException("Élément inconnu de la tablette : $uuid")
        val donnees = LinkedHashMap(ligne.donnees)
        for ((cle, valeur) in champs) {
            if (cle == "pages" && valeur is JsonObject) {
                val pages = (donnees["pages"] as? JsonArray)?.toMutableList() ?: mutableListOf()
                for ((index, reglages) in valeur) {
                    val i = index.toInt()
                    while (pages.size <= i) pages.add(JsonObject(emptyMap()))
                    pages[i] = JsonObject((pages[i] as? JsonObject ?: JsonObject(emptyMap())) + (reglages as JsonObject))
                }
                donnees["pages"] = JsonArray(pages)
            } else {
                donnees[cle] = valeur
            }
        }
        val nouvelle = toucher(ligne.copy(donnees = JsonObject(donnees)))
        depot.ecrire(nouvelle)
        nouvelle
    }

    /** Suppression locale (gomme, setlist supprimée…) : elle part au NAS comme les autres changements. */
    fun supprimer(uuid: String): LigneLocale = depot.transaction {
        val ligne = depot.ligne(uuid) ?: throw IllegalArgumentException("Élément inconnu de la tablette : $uuid")
        val nouvelle = toucher(ligne.copy(supprime = true))
        depot.ecrire(nouvelle)
        nouvelle
    }

    // ------------------------------------------------------------------------------------------
    // Envoi (§6.4, §12.3 règles 3 et 4)
    // ------------------------------------------------------------------------------------------

    private fun ecrivable(ligne: LigneLocale) = ligne.type == TypesObjet.SETLIST || ligne.auteur == null || ligne.auteur == profil

    /** Les changements en attente que ce jeton peut envoyer (§12.3 règle 9). */
    fun file(): List<LigneLocale> = depot.lignesEnAttente().filter { ecrivable(it) }

    /** Changements en attente d'un autre compte (« N annotations de Camille en attente »), par auteur. */
    fun enAttenteDAutres(): Map<String, Int> =
        depot.lignesEnAttente().filter { !ecrivable(it) }.groupingBy { it.auteur ?: "" }.eachCount()

    /** Champ qu'une tablette écrit (§6.4.1) : tous, sauf pour une partie. */
    private fun ecrit(type: String, cle: String) = type != TypesObjet.PARTIE || cle in TypesObjet.CHAMPS_PARTIE_ECRITS

    private fun page(pages: JsonElement?, index: Int): JsonObject = (pages as? JsonArray)?.getOrNull(index) as? JsonObject ?: JsonObject(emptyMap())

    /** Même contenu pour tout ce qu'une tablette écrit ? (Pages : réglage par réglage, comme le NAS les fusionne.) */
    private fun memeContenu(type: String, a: JsonObject, b: JsonObject): Boolean = (a.keys + b.keys).filter { ecrit(type, it) }.all { cle ->
        val x = a[cle]
        val y = b[cle]
        if (cle == "pages" && (x is JsonArray || y is JsonArray)) {
            val n = max((x as? JsonArray)?.size ?: 0, (y as? JsonArray)?.size ?: 0)
            (0 until n).all { i -> TypesObjet.CLES_PAGE.all { k -> OutilsJson.egaux(page(x, i)[k], page(y, i)[k]) } }
        } else {
            OutilsJson.egaux(x, y)
        }
    }

    /**
     * Les champs modifiés depuis la version de base, et leurs valeurs de base (création : base = null).
     * Base de révision inconnue ([REVISION_INCONNUE], après une restauration du NAS) : les autres champs
     * écrits partent aussi, sans base, pour que le NAS les tranche par la date au lieu de les ignorer.
     */
    private fun difference(ligne: LigneLocale): Pair<JsonObject, JsonObject?> {
        val base = ligne.donneesBase
        if (ligne.revisionBase == null || base == null) {
            return JsonObject(ligne.donnees.filterKeys { ecrit(ligne.type, it) }) to null
        }
        val sansBase = ligne.revisionBase == REVISION_INCONNUE
        val donnees = LinkedHashMap<String, JsonElement>()
        val valeursBase = LinkedHashMap<String, JsonElement>()
        for ((cle, valeur) in ligne.donnees) {
            if (!ecrit(ligne.type, cle)) continue
            val ancienne = base[cle] ?: JsonNull
            if (cle == "pages" && valeur is JsonArray) {
                val pages = LinkedHashMap<String, JsonElement>()
                val pagesBase = LinkedHashMap<String, JsonElement>()
                valeur.forEachIndexed { index, element ->
                    val p = element as? JsonObject ?: JsonObject(emptyMap())
                    val pb = page(ancienne, index)
                    val changes = TypesObjet.CLES_PAGE.filter { !OutilsJson.egaux(p[it], pb[it]) }
                    // Base inconnue : toute la page part (une page à moitié sans base est tranchée par la date).
                    val envoyes = if (sansBase) TypesObjet.CLES_PAGE else changes
                    if (envoyes.isNotEmpty()) pages[index.toString()] = JsonObject(envoyes.associateWith { p[it] ?: JsonNull })
                    if (changes.isNotEmpty()) pagesBase[index.toString()] = JsonObject(changes.associateWith { pb[it] ?: JsonNull })
                }
                if (pages.isNotEmpty()) donnees["pages"] = JsonObject(pages)
                if (pagesBase.isNotEmpty()) valeursBase["pages"] = JsonObject(pagesBase)
                continue
            }
            if (OutilsJson.egaux(valeur, ancienne)) {
                if (sansBase) donnees[cle] = valeur
                continue
            }
            donnees[cle] = valeur
            valeursBase[cle] = ancienne
        }
        return JsonObject(donnees) to JsonObject(valeursBase)
    }

    /** Prépare le changement d'une ligne (et lui donne son id_changement, gardé pour un renvoi). */
    private fun preparer(ligne: LigneLocale): Pair<LigneLocale, Changement> {
        val avecId = if (ligne.idChangement == null || ligne.idVersion != ligne.versionLocale) {
            ligne.copy(idChangement = nouvelId(), idVersion = ligne.versionLocale).also { depot.ecrire(it) }
        } else {
            ligne
        }
        val (donnees, base) = difference(avecId)
        val boot = horloges.boot()
        val age = if (boot != null && avecId.boot == boot && avecId.ecouleMs != null) horloges.ecouleMs() - avecId.ecouleMs else null
        val changement = Changement(
            type = avecId.type,
            uuid = avecId.uuid,
            idChangement = avecId.idChangement!!,
            supprime = avecId.supprime,
            baseRevision = avecId.revisionBase,
            modifieLe = avecId.modifieLe,
            ageMs = age,
            donnees = donnees,
            base = base,
        )
        return avecId to changement
    }

    private fun taille(changement: Changement) = JsonApi.encodeToString(Changement.serializer(), changement).toByteArray().size

    /**
     * Envoie toute la file, par lots (au plus 200 changements et environ 900 Ko par requête). Les lignes qui
     * repartent avec la date que le NAS leur avait donnée (réconciliation) sont dans des lots à part : elles
     * partent sans `horloge_envoi` ([envoyerLot]).
     */
    private fun envoyerFile(): List<ResultatChangement> {
        val resultats = ArrayList<ResultatChangement>()
        val (duNas, deLaTablette) = file().filter { !enSuspens(it) }.partition { it.dateDuNas }
        envoyerParLots(deLaTablette, resultats)
        envoyerParLots(duNas, resultats)
        return resultats
    }

    private fun envoyerParLots(file: List<LigneLocale>, resultats: MutableList<ResultatChangement>) {
        var lot = ArrayList<LigneLocale>()
        var octets = 0
        for (ligne in file) {
            val t = taille(preparerSansEcrire(ligne))
            if (lot.isNotEmpty() && (lot.size >= CHANGEMENTS_PAR_LOT || octets + t > OCTETS_PAR_LOT)) {
                envoyerLot(lot, resultats)
                lot = ArrayList()
                octets = 0
            }
            lot.add(ligne)
            octets += t
        }
        if (lot.isNotEmpty()) envoyerLot(lot, resultats)
    }

    private fun preparerSansEcrire(ligne: LigneLocale): Changement {
        val (donnees, base) = difference(ligne)
        return Changement(ligne.type, ligne.uuid, ligne.idChangement ?: "", ligne.supprime, ligne.revisionBase, ligne.modifieLe, null, donnees, base)
    }

    private fun envoyerLot(lot: List<LigneLocale>, resultats: MutableList<ResultatChangement>) {
        if (modeScene()) throw Interrompue()
        val prepares = depot.transaction {
            lot.mapNotNull { depot.ligne(it.uuid)?.takeIf { l -> l.enAttente }?.let { l -> preparer(l) } }
        }
        if (prepares.isEmpty()) return
        val envois = prepares.associate { (ligne, changement) -> ligne.uuid to Triple(ligne.versionLocale, ligne.donneesBase, changement) }
        // Une date donnée par le NAS (réconciliation) part sans `horloge_envoi` : il la prend telle quelle (§6.4.4),
        // sans la décaler comme une heure de la tablette. Une ligne que la personne vient de modifier entre-temps
        // garde son `age_ms`, qui se passe d'horloge.
        val horloge = if (prepares.any { it.first.dateDuNas }) null else OutilsJson.texteDate(horloges.maintenant())
        val requete = RequeteEnvoi(horloge, prepares.map { it.second })
        val reponse = try {
            api.envoyer(requete)
        } catch (e: ErreurApi) {
            if (!e.tropGros) throw e
            if (prepares.size > 1) { // 413 : on coupe le lot en deux (§6.4.2)
                val moitie = prepares.size / 2
                envoyerLot(prepares.take(moitie).map { it.first }, resultats)
                envoyerLot(prepares.drop(moitie).map { it.first }, resultats)
            } else {
                depot.journal("erreur", "Changement trop gros pour le NAS, gardé sur la tablette : ${prepares[0].first.type} ${prepares[0].first.uuid}")
            }
            return
        }
        depot.transaction {
            for (resultat in reponse.resultats) {
                val (version, base, changement) = envois[resultat.uuid] ?: continue
                accuser(resultat, version, base, changement)
            }
        }
        resultats.addAll(reponse.resultats)
    }

    /** Accusé de réception d'un changement (§12.3 règle 4). */
    private fun accuser(resultat: ResultatChangement, versionEnvoyee: Long, baseEnvoyee: JsonObject?, changement: Changement) {
        val ligne = depot.ligne(resultat.uuid) ?: return
        if (resultat.statut == Statuts.REFUSE) {
            if (resultat.erreur == ERREUR_SERVEUR) {
                // Panne passagère du NAS (§6.4.3) : rien n'est enregistré là-bas. Le changement reste en
                // attente, avec le même id_changement (le NAS le reconnaîtra s'il l'avait écrit malgré
                // tout), et repart à la prochaine synchro, comme le promet contrats/erreurs.json. Il ne va
                // pas dans les rejets : une réinitialisation l'effacerait alors de la tablette.
                depot.journal(
                    "erreur",
                    "Le NAS n'a pas pu enregistrer ${ligne.type} ${ligne.uuid} (${resultat.message}) : gardé sur la tablette, renvoyé à la prochaine synchro.",
                )
                return
            }
            if (resultat.erreur == "objet_efface" && ligne.type in TypesObjet.CREES_PAR_TABLETTE && ecrivable(ligne) && ligne.revisionBase != null) {
                // Modification d'un objet effacé du NAS : la ligne repart en entier comme une création.
                depot.ecrire(ligne.copy(revisionBase = null, donneesBase = null, idChangement = null, idVersion = null))
                return
            }
            depot.ajouterRejet(
                Rejet(
                    uuid = resultat.uuid, type = ligne.type, idChangement = resultat.idChangement, erreur = resultat.erreur,
                    message = resultat.message, changement = JsonApi.encodeToString(Changement.serializer(), changement),
                    quand = OutilsJson.texteDate(horloges.maintenant()),
                ),
            )
            depot.ecrire(ligne.copy(versionEnvoyee = max(ligne.versionEnvoyee, versionEnvoyee)))
            return
        }
        val objet = resultat.objet
        if (objet == null) { // suppression d'un objet inconnu du NAS : plus rien à garder
            if (ligne.versionLocale == versionEnvoyee) depot.retirer(ligne.uuid)
            return
        }
        val nouvelle = if (ligne.versionLocale == versionEnvoyee) {
            if (objet.supprime) {
                depot.retirer(ligne.uuid)
                return
            }
            ligne.copy(donnees = objet.donnees, supprime = false, versionEnvoyee = versionEnvoyee).dateeParLeNas(objet)
        } else {
            ligne.copy(donnees = rebaser(ligne, objet.donnees, baseEnvoyee, changement), versionEnvoyee = versionEnvoyee)
        }
        depot.ecrire(nouvelle.copy(revisionBase = objet.revision, donneesBase = objet.donnees))
    }

    /**
     * Rebasage (§12.3 règle 4) : la personne a modifié la ligne pendant l'aller-retour de l'envoi. On part
     * de la version du NAS et on y repose seulement ce qu'elle a changé DEPUIS L'ENVOI : un champ envoyé qui
     * a perdu un conflit n'est pas reposé (il défairait la version gagnante sans trace), et les pages se
     * reposent réglage par réglage, comme le NAS les fusionne (le réglage d'une page posé par un autre
     * appareil reste). La valeur au moment de l'envoi est celle envoyée, sinon celle de la base d'alors.
     */
    private fun rebaser(ligne: LigneLocale, serveur: JsonObject, baseEnvoyee: JsonObject?, changement: Changement): JsonObject {
        val envoyees = changement.donnees
        val resultat = LinkedHashMap(serveur)
        for ((cle, locale) in ligne.donnees) {
            if (cle == "pages" && ligne.type == TypesObjet.PARTIE && locale is JsonArray) {
                resultat["pages"] = rebaserPages(locale, serveur["pages"], baseEnvoyee?.get("pages"), envoyees["pages"])
                continue
            }
            val aLEnvoi = if (cle in envoyees) envoyees[cle] else baseEnvoyee?.get(cle)
            if (!OutilsJson.egaux(locale, aLEnvoi)) resultat[cle] = locale
        }
        return JsonObject(resultat)
    }

    private fun rebaserPages(locales: JsonArray, serveur: JsonElement?, base: JsonElement?, envoyees: JsonElement?): JsonArray {
        val pagesServeur = serveur as? JsonArray ?: JsonArray(emptyList())
        return JsonArray(
            (0 until max(pagesServeur.size, locales.size)).map { i ->
                val envoyee = when (envoyees) { // pages envoyées : {"2": {...}} (modification) ou tableau (création)
                    is JsonObject -> envoyees[i.toString()] as? JsonObject
                    is JsonArray -> envoyees.getOrNull(i) as? JsonObject
                    else -> null
                }
                val p = LinkedHashMap(page(pagesServeur, i))
                for (k in TypesObjet.CLES_PAGE) {
                    val locale = page(locales, i)[k]
                    val aLEnvoi = if (envoyee != null && k in envoyee) envoyee[k] else page(base, i)[k]
                    if (!OutilsJson.egaux(locale, aLEnvoi)) p[k] = locale ?: JsonNull
                }
                JsonObject(p)
            },
        )
    }

    // ------------------------------------------------------------------------------------------
    // Tirage (§6.2, §6.3, §12.3 règles 5, 7 et 8)
    // ------------------------------------------------------------------------------------------

    /** La ligne porte la version `objet` du NAS : elle en prend la date (§12.3 règle 3 ; [LigneLocale.dateDuNas]). */
    private fun LigneLocale.dateeParLeNas(objet: ObjetSynchro): LigneLocale =
        if (objet.modifieLeContenu == null) this else copy(modifieLe = objet.modifieLeContenu, ecouleMs = null, boot = null)

    /** Une ligne tirée (§12.3 règle 5). */
    private fun prendre(objet: ObjetSynchro, forcer: Boolean = false) {
        if (objet.type !in TypesObjet.TOUS) return // type inconnu : sauté (§6.7)
        val ligne = depot.ligne(objet.uuid)
        if (ligne != null && ligne.enAttente) return
        val base = ligne?.revisionBase
        if (ligne != null && !forcer && base != null && objet.revision <= base) return
        if (objet.supprime) {
            depot.retirer(objet.uuid)
            return
        }
        val auteur = if (objet.type != TypesObjet.SETLIST) (objet.donnees["utilisateur"] as? JsonPrimitive)?.contentOrNull else null
        depot.ecrire(
            LigneLocale(
                type = objet.type, uuid = objet.uuid, donnees = objet.donnees,
                revisionBase = objet.revision, donneesBase = objet.donnees, auteur = auteur,
            ).dateeParLeNas(objet),
        )
    }

    /**
     * Une ligne reçue pendant une réconciliation (§12.3 règle 8 a et b), pour une ligne que la tablette
     * peut écrire. M = compteur de la sauvegarde restaurée (`revision_restauration`, §6.5 ; 0 si le NAS ne
     * le publie pas) : une version acquittée avec une révision b ≤ M est dans la sauvegarde, une version
     * b > M a été perdue par la restauration. Pour le reste on compare les CONTENUS, jamais b et la
     * révision reçue r : un NAS restauré sans ce correctif redonne des numéros déjà vus par la tablette.
     *
     * - même contenu que le NAS : la ligne prend la version reçue ;
     * - b ≤ M : la version de la tablette est dans la sauvegarde (le NAS a elle ou une suite) : prise ;
     * - b > M et r ≤ M (objet pas retouché depuis la restauration) : renvoi de la version acquittée en b
     *   comme modification, base = la version reçue, appliqué sans conflit ;
     * - sinon, si c'est la dernière version que CETTE tablette a fait accepter, ou une version reçue du NAS
     *   plus récente que celle qu'il a maintenant ([plusRecente] : une autre tablette vient de lui rendre une
     *   copie périmée) : renvoi avec une base de révision inconnue, daté de sa vraie modification : le NAS
     *   tranche champ par champ par la date, trace le conflit et garde la version perdante (copie
     *   « (version de …) » pour une setlist) ;
     * - sinon (version tirée d'un autre appareil, plus ancienne ou sans date) : celle du NAS est prise.
     *
     * Une ligne en attente garde sa base si le NAS l'a encore, ou si b ≤ M ; sinon sa base devient la
     * version reçue (r ≤ M) ou une base de révision inconnue. Rien n'est écrasé ni défait en silence.
     */
    private fun prendreReconciliation(objet: ObjetSynchro, m: Long, rejetes: Set<String?>) {
        val ligne = depot.ligne(objet.uuid)
        if (objet.type !in TypesObjet.ECRITS_PAR_TABLETTE || ligne == null || (!ecrivable(ligne) && !ligne.enAttente)) {
            prendre(objet, forcer = true)
            return
        }
        if (!ecrivable(ligne)) return // changement en attente d'un autre compte : gardé tel quel (règle 9)
        val b = ligne.revisionBase
        val perdue = b != null && b > m // version acquittée après la sauvegarde restaurée
        if (ligne.enAttente) {
            val base = ligne.donneesBase
            if (b == null || base == null || memeContenu(ligne.type, base, objet.donnees) || !perdue) return
            val nouvelle = if (objet.revision <= m) {
                ligne.copy(revisionBase = objet.revision, donneesBase = objet.donnees)
            } else {
                ligne.copy(revisionBase = REVISION_INCONNUE)
            }
            depot.ecrire(nouvelle.copy(idChangement = null, idVersion = null))
            return
        }
        val propre = ligne.idChangement != null && ligne.idChangement !in rejetes
        when {
            memeContenu(ligne.type, ligne.donnees, objet.donnees) || !perdue -> prendre(objet, forcer = true)
            // La version acquittée (donneesBase), pas un changement refusé depuis, qui reste dans les rejets.
            objet.revision <= m -> depot.ecrire(rejouer(ligne.copy(donnees = ligne.donneesBase ?: ligne.donnees), objet.revision, objet.donnees))
            propre || plusRecente(ligne, objet) ->
                depot.ecrire(rejouer(ligne, revisionBase = REVISION_INCONNUE, donneesBase = ligne.donnees))
            else -> prendre(objet, forcer = true)
        }
    }

    /**
     * La version de la ligne, datée par le NAS, est-elle plus récente que celle qu'il envoie ? Les deux dates
     * viennent de son horloge, celle de la tablette ne compte pas. Un objet reçu sans date est une copie rendue
     * par une tablette qui n'en connaissait pas la date (§6.4.1) : elle ne passe jamais pour plus récente.
     */
    private fun plusRecente(ligne: LigneLocale, objet: ObjetSynchro): Boolean {
        val locale = (if (ligne.dateDuNas) OutilsJson.lireDate(ligne.modifieLe) else null) ?: return false
        val recue = OutilsJson.lireDate(objet.modifieLeContenu) ?: return true
        return locale.isAfter(recue)
    }

    /**
     * La ligne repart vers le NAS (nouvelle version locale, nouvel id_changement) en gardant la date de sa
     * dernière modification réelle (§6.4.4), pas celle de la réconciliation : sinon une vieille version
     * battrait une retouche faite sur le site après la restauration.
     */
    private fun rejouer(ligne: LigneLocale, revisionBase: Long?, donneesBase: JsonObject?): LigneLocale {
        val datee = if (ligne.modifieLe != null) ligne else toucher(ligne).copy(versionLocale = ligne.versionLocale)
        return datee.copy(
            versionLocale = ligne.versionLocale + 1, revisionBase = revisionBase, donneesBase = donneesBase, idChangement = null, idVersion = null,
        )
    }

    private fun tirer() {
        if (depot.etat().modeComplet != null) {
            continuerComplet()
            return
        }
        while (true) {
            if (modeScene()) throw Interrompue()
            val page = api.tirer(depot.etat().curseur, limite, false)
            if (page.reinitialiser) {
                if (page.motif == ReponseTirage.MOTIF_DROITS) {
                    depot.journal("info", DROITS_CHANGES)
                    demarrerComplet(ModesComplets.REINITIALISATION_CONFIRMEE, depot.etat().epoque)
                } else {
                    demarrerComplet(ModesComplets.REINITIALISATION, depot.etat().epoque)
                }
                continuerComplet()
                return
            }
            depot.transaction {
                page.objets.forEach { prendre(it) }
                val etat = depot.etat()
                depot.ecrireEtat(etat.copy(curseur = max(etat.curseur, page.revision), seuil = page.seuil))
            }
            if (!page.encore) return
        }
    }

    private fun demarrerComplet(mode: String, epoqueCible: String?) = depot.transaction {
        depot.viderVus()
        depot.ecrireEtat(depot.etat().copy(modeComplet = mode, depuisComplet = 0, seuilComplet = null, epoqueCible = epoqueCible))
    }

    /**
     * Tirage complet page après page (reprise possible après une coupure), puis fin du mode complet.
     * Renvoie les résultats des changements renvoyés par une réconciliation.
     */
    private fun continuerComplet(): List<ResultatChangement> {
        while (true) {
            if (modeScene()) throw Interrompue()
            val etat = depot.etat()
            val page = api.tirer(etat.depuisComplet, limite, true)
            if (etat.seuilComplet != null && page.seuil != etat.seuilComplet) {
                // Le seuil a changé pendant le mode complet : on recommence (§6.3 étape 4).
                depot.transaction {
                    depot.viderVus()
                    depot.ecrireEtat(depot.etat().copy(depuisComplet = 0, seuilComplet = null))
                }
                continue
            }
            depot.transaction {
                if (page.motif == ReponseTirage.MOTIF_DROITS && etat.modeComplet == ModesComplets.REINITIALISATION) {
                    // Un tirage complet déjà commencé pour une autre raison (mise à jour de l'appli…).
                    depot.journal("info", DROITS_CHANGES)
                    depot.ecrireEtat(depot.etat().copy(modeComplet = ModesComplets.REINITIALISATION_CONFIRMEE))
                }
                depot.ajouterVus(page.objets.map { it.uuid })
                val rejetes = if (etat.modeComplet == ModesComplets.RECONCILIATION) depot.rejets().map { it.idChangement }.toSet() else emptySet()
                for (objet in page.objets) {
                    if (etat.modeComplet == ModesComplets.RECONCILIATION) {
                        prendreReconciliation(objet, page.revisionRestauration ?: 0, rejetes)
                    } else {
                        prendre(objet)
                    }
                }
                depot.ecrireEtat(depot.etat().copy(depuisComplet = page.revision, seuilComplet = page.seuil))
            }
            if (!page.encore) break
        }
        return when (depot.etat().modeComplet) {
            ModesComplets.RECONCILIATION -> terminerReconciliation()
            ModesComplets.REINITIALISATION_CONFIRMEE -> terminerReinitialisation(confirme = true).let { emptyList() }
            else -> terminerReinitialisation(confirme = false).let { emptyList() }
        }
    }

    /**
     * Retire les lignes absentes du NAS, sauf en attente, avec le garde-fou des 50 % des parties (§6.3
     * étape 5) : s'il se déclenche, rien n'est retiré et l'indicateur `gardeFou` se lève ; il retombe dès
     * qu'un retrait a lieu (tirage complet normal, ou `confirme` : retrait confirmé par la personne, ou
     * changement de ce qu'elle peut voir, annoncé par le NAS).
     */
    private fun retirerAbsents(presents: Set<String>, confirme: Boolean = false, peutGarder: (LigneLocale) -> Boolean): Int {
        val lignes = depot.lignes()
        val aRetirer = lignes.filter { it.uuid !in presents && !it.enAttente && !peutGarder(it) }
        val partiesLocales = lignes.count { it.type == TypesObjet.PARTIE }
        val partiesRetirees = aRetirer.count { it.type == TypesObjet.PARTIE }
        if (!confirme && partiesLocales > 0 && partiesRetirees * 2 > partiesLocales) {
            depot.journal("avertissement", GARDE_FOU)
            depot.ecrireEtat(depot.etat().copy(gardeFou = true))
            return 0
        }
        aRetirer.forEach { depot.retirer(it.uuid) }
        if (confirme) depot.journal("info", "Retrait terminé : ${aRetirer.size} éléments absents du NAS retirés de la tablette.")
        if (depot.etat().gardeFou) depot.ecrireEtat(depot.etat().copy(gardeFou = false))
        return aRetirer.size
    }

    private fun terminerReinitialisation(confirme: Boolean) = depot.transaction {
        val vus = depot.vus()
        retirerAbsents(vus, confirme) { false }
        for (ligne in depot.lignes()) {
            if (ligne.uuid !in vus && ligne.enAttente && ligne.revisionBase != null && ligne.type in TypesObjet.CREES_PAR_TABLETTE) {
                // Gardée parce qu'en attente, mais effacée du NAS : elle repart comme une création. Une partie
                // (rotation, rognage…) ne se crée pas depuis une tablette : son changement garde sa base, le NAS
                // l'applique s'il a encore la partie, sinon il le refuse et il va dans les rejets.
                depot.ecrire(ligne.copy(revisionBase = null, donneesBase = null, idChangement = null, idVersion = null))
            }
        }
        val etat = depot.etat()
        depot.ecrireEtat(etat.copy(curseur = etat.depuisComplet, seuil = etat.seuilComplet, modeComplet = null))
        depot.viderVus()
    }

    /**
     * Fin d'une réconciliation (§12.3 règle 8 c). Les lignes que la tablette peut écrire et que le NAS
     * restauré n'a plus repartent comme créations ; celles d'un AUTRE compte (annotations, favoris, choix,
     * lectures reçus) lui sont rendues à part, marquées « restitution » ([restituer]). Puis seuls les objets
     * que personne ne peut recréer depuis une tablette (œuvres, parties…) sont retirés : une restauration
     * n'efface jamais une annotation, un favori, un choix ou une lecture de la tablette, quel qu'en soit
     * l'auteur (règle d'or n° 5). Si le NAS a eu une panne passagère sur une restitution, l'époque reste
     * l'ancienne : la synchro suivante refait la réconciliation et la restitution.
     */
    private fun terminerReconciliation(): List<ResultatChangement> {
        depot.transaction {
            val vus = depot.vus()
            for (ligne in depot.lignes()) {
                if (ligne.uuid in vus || ligne.supprime) continue
                if (ligne.type in TypesObjet.CREES_PAR_TABLETTE && ecrivable(ligne)) {
                    // Absente du NAS restauré : renvoyée comme création (base_revision null, nouvel id).
                    depot.ecrire(rejouer(ligne, revisionBase = null, donneesBase = null))
                }
            }
        }
        val resultats = ArrayList(envoyerFile())
        val aRefaire = restituer(resultats)
        depot.transaction {
            retirerAbsents(depot.vus()) { it.type in TypesObjet.CREES_PAR_TABLETTE }
            val etat = depot.etat()
            depot.ecrireEtat(
                etat.copy(
                    curseur = etat.depuisComplet, seuil = etat.seuilComplet,
                    epoque = if (aRefaire) etat.epoque else etat.epoqueCible ?: etat.epoque, modeComplet = null,
                ),
            )
            depot.viderVus()
        }
        return resultats
    }

    /**
     * Restitution (§6.4.1 exception, §6.5, §12.3 règle 8 c) : les lignes d'un autre compte que le NAS restauré
     * n'a plus (et qu'aucun rejet ne retient) repartent comme créations entières, nouvel id_changement, dans
     * des envois à part marqués « restitution », datées de la date que le NAS leur avait donnée : une vieille
     * copie ne doit pas passer devant la correction que l'auteur a sur sa tablette. Un rejet « parent_efface »
     * ne retient pas la ligne : le parent est peut-être revenu avec une autre sauvegarde. Le NAS les accepte
     * pour leur auteur si leur uuid lui est inconnu, et le trace. Réponse : version du NAS (acceptée, ou déjà connue de lui, même effacée) prise ;
     * refus sans version (parent effacé…) gardé dans les rejets, la ligne restant sur la tablette ; panne
     * passagère : la ligne reste, et la fonction renvoie vrai pour refaire la réconciliation.
     */
    private fun restituer(resultats: MutableList<ResultatChangement>): Boolean {
        val vus = depot.vus()
        val retenues = depot.rejets().filter { it.erreur != PARENT_EFFACE }.map { it.uuid }.toSet()
        val changements = depot.lignes()
            .filter { it.type in TypesObjet.RESTITUABLES && !ecrivable(it) && it.uuid !in vus && !it.supprime && !it.enAttente && it.uuid !in retenues }
            .map { Changement(it.type, it.uuid, nouvelId(), false, null, if (it.dateDuNas) it.modifieLe else null, null, it.donnees, null) }
        var aRefaire = false
        var lot = ArrayList<Changement>()
        var octets = 0
        for (changement in changements) {
            val t = taille(changement)
            if (lot.isNotEmpty() && (lot.size >= CHANGEMENTS_PAR_LOT || octets + t > OCTETS_PAR_LOT)) {
                aRefaire = envoyerRestitution(lot, resultats) || aRefaire
                lot = ArrayList()
                octets = 0
            }
            lot.add(changement)
            octets += t
        }
        if (lot.isNotEmpty()) aRefaire = envoyerRestitution(lot, resultats) || aRefaire
        return aRefaire
    }

    private fun envoyerRestitution(lot: List<Changement>, resultats: MutableList<ResultatChangement>): Boolean {
        if (modeScene()) throw Interrompue()
        val reponse = try {
            api.envoyer(RequeteEnvoi(null, lot, restitution = true)) // dates du NAS : prises telles quelles (§6.4.4)
        } catch (e: ErreurApi) {
            if (!e.tropGros) throw e
            if (lot.size > 1) { // 413 : on coupe le lot en deux (§6.4.2)
                val a = envoyerRestitution(lot.take(lot.size / 2), resultats)
                return envoyerRestitution(lot.drop(lot.size / 2), resultats) || a
            }
            depot.journal("erreur", "Élément trop gros pour être rendu au NAS, gardé sur la tablette : ${lot[0].type} ${lot[0].uuid}")
            return false
        }
        var aRefaire = false
        val envoyes = lot.associateBy { it.uuid }
        depot.transaction {
            for (resultat in reponse.resultats) {
                val changement = envoyes[resultat.uuid] ?: continue
                val ligne = depot.ligne(resultat.uuid) ?: continue
                val objet = resultat.objet
                when {
                    resultat.erreur == ERREUR_SERVEUR -> {
                        aRefaire = true
                        depot.journal(
                            "erreur",
                            "Le NAS n'a pas pu reprendre ${ligne.type} ${ligne.uuid} (${resultat.message}) : gardé sur la tablette, rendu à la prochaine synchro.",
                        )
                    }
                    objet != null -> prendre(objet, forcer = true)
                    // Déjà refusé pour la même raison à une réconciliation précédente : pas de second rejet.
                    resultat.statut == Statuts.REFUSE && depot.rejets().any { it.uuid == resultat.uuid && it.erreur == resultat.erreur } -> Unit
                    resultat.statut == Statuts.REFUSE -> depot.ajouterRejet(
                        Rejet(
                            uuid = resultat.uuid, type = ligne.type, idChangement = resultat.idChangement, erreur = resultat.erreur,
                            message = resultat.message, changement = JsonApi.encodeToString(Changement.serializer(), changement),
                            quand = OutilsJson.texteDate(horloges.maintenant()),
                        ),
                    )
                }
            }
        }
        resultats.addAll(reponse.resultats)
        return aRefaire
    }

    // ------------------------------------------------------------------------------------------
    // Cycle complet (§12.3 règle 2)
    // ------------------------------------------------------------------------------------------

    /** Envoi seul de la file (sans GET /moi ni tirage). */
    fun envoyer(): BilanSynchro = avecVerrou { BilanSynchro(IssueSynchro.TERMINEE, envoyerFile()) }

    /** Tirage seul. */
    fun tirerSeulement(): BilanSynchro = avecVerrou {
        tirer()
        BilanSynchro(IssueSynchro.TERMINEE)
    }

    /**
     * Synchro complète : GET /moi (époque, adresses, version minimale), réconciliation si l'époque a
     * changé, envoi de toute la file, tirage jusqu'au bout, suite de l'appli (imports, périmètre,
     * téléchargements), puis PATCH /moi avec l'état de la tablette.
     */
    fun synchroniser(): BilanSynchro = avecVerrou {
        val resultats = ArrayList<ResultatChangement>()
        debutSynchro(resultats)?.let { return@avecVerrou it }
        resultats += envoyerFile()
        tirer()
        val etatTablette = suite?.apresTirage { !modeScene() } ?: EtatTablette(enAttente = file().size, rejets = depot.rejets().size)
        if (modeScene()) throw Interrompue()
        api.modifierMoi(RequeteMoi(etat = etatTablette))
        depot.ecrireEtat(depot.etat().copy(derniereSynchro = OutilsJson.texteDate(horloges.maintenant())))
        BilanSynchro(IssueSynchro.TERMINEE, resultats)
    }

    /**
     * GET /moi (époque, adresses, version minimale), puis réconciliation si l'époque a changé (ses renvois
     * vont dans `resultats`). Renvoie un bilan si la synchro doit s'arrêter là.
     */
    private fun debutSynchro(resultats: MutableList<ResultatChangement>): BilanSynchro? {
        val moi = api.moi()
        val minimale = moi.serveur.versionAppMinimale
        if (versionCode != null && minimale != null && versionCode < minimale) {
            depot.ecrireEtat(depot.etat().copy(majRequise = true))
            return BilanSynchro(IssueSynchro.MAJ_REQUISE, message = "Mettez à jour l'appli pour synchroniser de nouveau.")
        }
        depot.ecrireEtat(
            depot.etat().copy(adresses = moi.adresses.ifEmpty { depot.etat().adresses }, majRequise = false, jetonRefuse = false),
        )
        val epoque = moi.serveur.epoque
        val etat = depot.etat()
        if (etat.modeComplet == ModesComplets.RECONCILIATION) {
            resultats += continuerComplet()
        } else if (etat.epoque != null && epoque != null && (epoque != etat.epoque || moi.serveur.revision < etat.curseur)) {
            demarrerComplet(ModesComplets.RECONCILIATION, epoque)
            resultats += continuerComplet()
        } else if (epoque != null && depot.etat().modeComplet == null) {
            // Hors réconciliation (première synchro après l'appairage…). Une réconciliation écrit elle-même la
            // nouvelle époque, sauf restitution à refaire (panne passagère du NAS) : elle sera reprise.
            depot.ecrireEtat(depot.etat().copy(epoque = epoque))
        }
        return null
    }

    /**
     * Bouton de confirmation du garde-fou des 50 % (§6.3 étape 5), en tête de l'écran d'état de la
     * synchro (dans l'appli, par `OrchestrateurSynchro.confirmerRetrait`, sous le verrou des synchros) :
     * la personne a lu [TEXTE_GARDE_FOU] et confirme. Le moteur envoie d'abord la file, puis refait un tirage complet et
     * retire cette fois tout ce qui n'existe plus sur le NAS, même au-delà de la moitié des parties (sauf
     * les changements en attente, jamais retirés). L'indicateur `gardeFou` retombe. Sans garde-fou levé,
     * rien n'est fait. Une coupure en route est reprise par la synchro suivante (mode complet mémorisé).
     */
    fun confirmerRetrait(): BilanSynchro = avecVerrou {
        if (!depot.etat().gardeFou) return@avecVerrou BilanSynchro(IssueSynchro.TERMINEE, message = "Rien à confirmer : aucun retrait n'attend.")
        val resultats = ArrayList<ResultatChangement>()
        debutSynchro(resultats)?.let { return@avecVerrou it }
        resultats += envoyerFile()
        if (depot.etat().gardeFou) {
            depot.journal("info", "Retrait confirmé par la personne.")
            demarrerComplet(ModesComplets.REINITIALISATION_CONFIRMEE, depot.etat().epoque)
            continuerComplet()
        }
        BilanSynchro(IssueSynchro.TERMINEE, resultats)
    }

    /**
     * Après un ré-appairage (§12.3 règle 9) : la base locale, la file et les fichiers sont gardés.
     * Même utilisateur et même époque : le curseur reste ; sinon tirage complet (réconciliation si
     * l'époque a changé), sans supprimer les lignes en attente.
     */
    fun apresAppairage(utilisateur: String, epoque: String?) = depot.transaction {
        val etat = depot.etat()
        val memeCompte = etat.utilisateur == null || etat.utilisateur == utilisateur
        depot.ecrireEtat(etat.copy(utilisateur = utilisateur, jetonRefuse = false))
        when {
            etat.epoque != null && epoque != null && epoque != etat.epoque -> {
                depot.viderVus()
                depot.ecrireEtat(depot.etat().copy(modeComplet = ModesComplets.RECONCILIATION, depuisComplet = 0, seuilComplet = null, epoqueCible = epoque))
            }
            !memeCompte -> {
                depot.viderVus()
                depot.ecrireEtat(depot.etat().copy(modeComplet = ModesComplets.REINITIALISATION, depuisComplet = 0, seuilComplet = null, epoqueCible = epoque))
            }
            etat.epoque == null && epoque != null -> depot.ecrireEtat(depot.etat().copy(epoque = epoque))
        }
    }

    private fun avecVerrou(bloc: () -> BilanSynchro): BilanSynchro {
        if (!verrou.tryLock()) return BilanSynchro(IssueSynchro.DEJA_EN_COURS)
        try {
            if (modeScene()) return BilanSynchro(IssueSynchro.SCENE)
            if (depot.etat().jetonRefuse) {
                return BilanSynchro(IssueSynchro.JETON_REFUSE, message = "Tablette déconnectée du NAS : reliez-la de nouveau.")
            }
            return bloc()
        } catch (e: Interrompue) {
            return BilanSynchro(IssueSynchro.SCENE)
        } catch (e: ErreurApi) {
            if (e.jetonRefuse) {
                // Rien n'est effacé : on note seulement que la tablette doit être ré-appairée.
                depot.ecrireEtat(depot.etat().copy(jetonRefuse = true))
                depot.journal(
                    "avertissement",
                    "Le NAS ne reconnaît plus cette tablette : synchronisation suspendue, rien n'a été effacé. " +
                        "Reliez-la de nouveau au NAS.",
                )
                return BilanSynchro(IssueSynchro.JETON_REFUSE, message = "Tablette déconnectée du NAS : reliez-la de nouveau.")
            }
            if (e.miseAJourRequise) {
                depot.ecrireEtat(depot.etat().copy(majRequise = true))
                return BilanSynchro(IssueSynchro.MAJ_REQUISE, message = "Mettez à jour l'appli pour synchroniser de nouveau.")
            }
            depot.journal("erreur", "Synchro interrompue : ${e.message}")
            return BilanSynchro(IssueSynchro.ERREUR, message = listOf(e.texte, e.action).filter { it.isNotEmpty() }.joinToString(" "))
        } catch (e: IOException) {
            return BilanSynchro(IssueSynchro.NAS_INJOIGNABLE, message = NasInjoignable.TEXTE)
        } finally {
            verrou.unlock()
        }
    }
}
