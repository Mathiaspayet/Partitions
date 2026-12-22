package fr.partitions.lecteur.imports

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.noyau.modeles.ImportDistant
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseImport
import fr.partitions.noyau.modeles.ReponseImports
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import java.io.File

/** Ce dont le suivi des reçues a besoin du NAS (une interface : les tests le simulent). */
interface ApiImports {
    /** POST /api/v1/imports (un fichier par requête). */
    fun envoyerImport(uuid: String, fichier: File, nom: String, typeMime: String, uuidPartie: String?): ReponseImport

    /** GET /api/v1/imports?uuids=… (200 uuids au plus par demande). */
    fun imports(uuids: List<String>): ReponseImports
}

/** Le vrai NAS, par le client du noyau. */
class ApiImportsClient(private val client: ClientApi) : ApiImports {
    override fun envoyerImport(uuid: String, fichier: File, nom: String, typeMime: String, uuidPartie: String?) =
        client.envoyerImport(uuid, fichier, nom, typeMime, uuidPartie)

    override fun imports(uuids: List<String>) = client.imports(uuids)
}

/** États d'un import sur le NAS (§4, `Import.etat`). */
object EtatsImportNas {
    const val RECU = "recu"
    const val ANALYSE = "analyse"
    const val EN_COURS = "en_cours"
    const val A_VERIFIER = "a_verifier"
    const val VALIDE = "valide"
    const val ECARTE = "ecarte"
    const val ERREUR = "erreur"
}

/**
 * L'envoi des partitions reçues au NAS et leur suivi (§12.11). Appelé par le moteur de synchro
 * (module `synchro`, dans sa [fr.partitions.noyau.synchro.SuiteSynchro], sous le verrou de la synchro,
 * sur un fil d'arrière-plan : toutes les fonctions sont bloquantes).
 *
 * À chaque synchro, dans cet ordre :
 * 1. [envoyer] : chaque reçue « à envoyer » part par `POST /api/v1/imports` (avec `uuid` et
 *    `uuid_partie`), réessayée à la synchro suivante si le NAS ne répond pas ;
 * 2. [suivre] : `GET /api/v1/imports?uuids=…` donne l'état de chaque import envoyé ;
 * 3. après les téléchargements, [verifierRangees] : une reçue dont la partie rangée est arrivée sur
 *    la tablette (PDF présent) quitte « Reçues ».
 *
 * Et pour le moteur : [enSuspens] (les annotations d'une reçue attendent que sa partie existe sur la
 * tablette) et [partiesRecues] (toujours dans le périmètre, §7.3).
 *
 * Les erreurs qui doivent arrêter la synchro (NAS injoignable, jeton refusé, appli trop ancienne,
 * NAS occupé) sont relancées telles quelles ; un fichier refusé par le NAS passe « à revoir ».
 */
class SuiviRecues(
    private val conteneur: Conteneur,
    apiFournie: ApiImports? = null,
) {
    /** Le NAS (créé seulement s'il sert : [verifierRangees] et [enSuspens] n'en ont pas besoin). */
    private val api: ApiImports by lazy { apiFournie ?: ApiImportsClient(conteneur.clientApi) }

    companion object {
        /** Au plus 200 uuids par `GET /api/v1/imports` (au-delà, le NAS répond 413). */
        const val UUIDS_PAR_DEMANDE = 200

        /** Ces refus-là ne viennent pas du fichier : on arrête et on réessaiera. */
        private val REFUS_PASSAGERS = setOf(401, 403, 408, 426, 429)

        /**
         * Les parties toujours gardées sur la tablette pour les reçues encore dans « Reçues » (§7.3,
         * `Perimetre.Contexte.partiesRecues`) : la partie prévue, et celles où le NAS l'a rangée
         * autrement (plusieurs parties, autre partie). Une reçue rangée ou supprimée n'en garde plus :
         * sa partie suit les règles du périmètre comme les autres. Règle unique, utilisée aussi par la
         * synchro (`PerimetreLocal`) et l'estimation des réglages.
         */
        fun partiesRecues(envois: List<EnvoiImport>): Set<String> = envois
            .filter { it.etat == EtatsEnvoi.A_ENVOYER || it.etat == EtatsEnvoi.ENVOYEE || it.etat == EtatsEnvoi.A_REVOIR }
            .flatMapTo(LinkedHashSet()) { listOf(it.uuidPartie) + lireListe(it.parties) }
    }

    private val envois get() = conteneur.base.envois()

    private fun maintenant() = OutilsJson.texteDate(conteneur.horloges.maintenant())

    // ------------------------------------------------------------------------------------------
    // 1. Envoi
    // ------------------------------------------------------------------------------------------

    /**
     * Envoie les reçues « à envoyer », les plus anciennes d'abord. `continuer()` est appelé avant
     * chaque fichier : faux (entrée en scène) arrête proprement. Renvoie le nombre envoyées.
     */
    fun envoyer(continuer: () -> Boolean = { true }): Int {
        var envoyees = 0
        for (envoi in envois.parEtat(EtatsEnvoi.A_ENVOYER)) {
            if (!continuer()) break
            val fichier = File(conteneur.dossiers.racine, envoi.chemin)
            if (!fichier.isFile) {
                envois.ecrire(
                    envoi.copy(
                        etat = EtatsEnvoi.A_REVOIR,
                        message = "Le fichier n'est plus sur la tablette : il ne peut pas être envoyé au NAS. Vous pouvez supprimer cette partition et la recevoir à nouveau.",
                    ),
                )
                conteneur.journal(NiveauxJournal.ERREUR, "Reçue sans fichier, non envoyée : ${envoi.nom}")
                continue
            }
            val reponse = try {
                api.envoyerImport(envoi.uuid, fichier, envoi.nom, envoi.typeMime, envoi.uuidPartie)
            } catch (e: ErreurApi) {
                if (e.statut !in 400..499 || e.statut in REFUS_PASSAGERS) {
                    envois.ecrire(envoi.copy(essais = envoi.essais + 1, derniereErreur = e.texte))
                    throw e
                }
                // Le NAS refuse ce fichier-là (trop gros, type refusé…) : il ne passera pas mieux demain.
                val raison = e.detailServeur.trim().takeIf { it.isNotEmpty() && e.definition == null } ?: e.texte
                envois.ecrire(
                    envoi.copy(
                        etat = EtatsEnvoi.A_REVOIR,
                        essais = envoi.essais + 1,
                        derniereErreur = raison,
                        message = "Le NAS a refusé ce fichier : ${raison.trimEnd('.')}. La partition reste lisible sur la tablette ; vous pouvez la supprimer, ou l'importer autrement depuis la page Import du NAS.",
                    ),
                )
                conteneur.journal(NiveauxJournal.ATTENTION, "Reçue refusée par le NAS (${e.statut} ${e.code}) : ${envoi.nom}")
                continue
            } catch (e: Exception) {
                envois.ecrire(envoi.copy(essais = envoi.essais + 1, derniereErreur = e.message))
                throw e
            }
            val relue = envois.parUuid(envoi.uuid) ?: envoi
            // La personne a pu supprimer la reçue pendant l'envoi : on ne la ressuscite pas.
            if (relue.etat != EtatsEnvoi.A_ENVOYER) continue
            envois.ecrire(
                appliquer(
                    relue.copy(etat = EtatsEnvoi.ENVOYEE, envoyeLe = maintenant(), essais = relue.essais + 1, derniereErreur = null),
                    reponse.import,
                ),
            )
            envoyees++
            conteneur.journal(NiveauxJournal.INFO, "Partition reçue envoyée au NAS : ${envoi.nom}")
        }
        return envoyees
    }

    // ------------------------------------------------------------------------------------------
    // 2. Suivi
    // ------------------------------------------------------------------------------------------

    /** Demande au NAS l'état des imports envoyés et met à jour les reçues. Renvoie le nombre changées. */
    fun suivre(continuer: () -> Boolean = { true }): Int {
        val suivies = envois.tous().filter { it.etat == EtatsEnvoi.ENVOYEE || it.etat == EtatsEnvoi.A_REVOIR && it.etatNas != null }
        var changees = 0
        for (lot in suivies.chunked(UUIDS_PAR_DEMANDE)) {
            if (!continuer()) break
            val distants = api.imports(lot.map { it.uuid }).imports.associateBy { it.uuid }
            for (envoi in lot) {
                val relue = envois.parUuid(envoi.uuid) ?: continue
                if (relue.etat != envoi.etat) continue // supprimée entre-temps
                val distant = distants[envoi.uuid]
                val nouvelle = if (distant == null) {
                    // Inconnu du NAS (base restaurée d'une vieille sauvegarde…) : on le renvoie.
                    if (relue.etat == EtatsEnvoi.ENVOYEE) relue.copy(etat = EtatsEnvoi.A_ENVOYER, etatNas = null, message = null) else relue
                } else {
                    appliquer(relue, distant)
                }
                if (nouvelle != relue) {
                    envois.ecrire(nouvelle)
                    changees++
                }
            }
        }
        return changees + verifierRangees()
    }

    /** Ce que l'état d'un import sur le NAS change pour la reçue. */
    private fun appliquer(envoi: EnvoiImport, distant: ImportDistant): EnvoiImport {
        val base = envoi.copy(
            etatNas = distant.etat.ifEmpty { envoi.etatNas },
            oeuvres = texteListe(distant.oeuvres),
            parties = texteListe(distant.parties),
            doublonParties = texteListe(distant.doublonParties),
        )
        return when (distant.etat) {
            EtatsImportNas.VALIDE -> if (envoi.uuidPartie in distant.parties) {
                // Rangée comme prévu : elle quittera « Reçues » quand son PDF sera sur la tablette.
                base.copy(etat = EtatsEnvoi.ENVOYEE, message = null)
            } else {
                base.copy(
                    etat = EtatsEnvoi.A_REVOIR,
                    message = "Rangée sur le NAS en plusieurs parties (ou sous une autre forme) : vous la retrouverez dans la bibliothèque. Vos annotations sur cette copie restent sur la tablette tant que vous ne la supprimez pas.",
                )
            }
            EtatsImportNas.ECARTE -> if (distant.doublonParties.isNotEmpty()) {
                base.copy(
                    etat = EtatsEnvoi.A_REVOIR,
                    message = "Déjà dans la bibliothèque : le NAS avait déjà cette partition. Vos annotations sur cette copie restent sur la tablette tant que vous ne la supprimez pas.",
                )
            } else {
                base.copy(
                    etat = EtatsEnvoi.A_REVOIR,
                    message = "Écartée sur le NAS : elle n'a pas été rangée dans la bibliothèque. Vous pouvez la garder ici pour la lire, ou la supprimer.",
                )
            }
            EtatsImportNas.ERREUR -> base.copy(
                etat = EtatsEnvoi.A_REVOIR,
                message = "Le NAS n'a pas pu lire ce fichier. Il est gardé sur le NAS ; regardez la page Import du NAS pour en savoir plus.",
            )
            else -> base.copy(etat = EtatsEnvoi.ENVOYEE, message = null)
        }
    }

    private fun texteListe(valeurs: List<String>): String = JsonArray(valeurs.map { JsonPrimitive(it) }).toString()

    // ------------------------------------------------------------------------------------------
    // 3. Rangement (sans réseau)
    // ------------------------------------------------------------------------------------------

    /**
     * Une reçue validée dont la partie rangée (même uuid que `uuid_partie`) et son PDF sont sur la
     * tablette quitte « Reçues » : elle passe « rangée ». Ses annotations, déjà sur cette partie,
     * partent alors au NAS. Ses copies restent jusqu'à « Libérer de la place ». Renvoie le nombre rangées.
     */
    fun verifierRangees(): Int {
        var rangees = 0
        for (envoi in envois.parEtat(EtatsEnvoi.ENVOYEE)) {
            if (envoi.etatNas != EtatsImportNas.VALIDE || envoi.uuidPartie == null) continue
            if (envoi.uuidPartie !in lireListe(envoi.parties)) continue
            if (!partieSurLaTablette(envoi.uuidPartie)) continue
            envois.ecrire(envoi.copy(etat = EtatsEnvoi.RANGEE, message = null))
            rangees++
            conteneur.journal(NiveauxJournal.INFO, "Partition reçue rangée dans la bibliothèque : ${envoi.nom}")
        }
        return rangees
    }

    /** La partie existe sur la tablette et son PDF y est (vérifié). */
    private fun partieSurLaTablette(uuidPartie: String): Boolean {
        val partie = conteneur.base.parties().parUuid(uuidPartie) ?: return false
        if (partie.sync.supprime || partie.sha256.isEmpty()) return false
        return conteneur.base.fichiers().parSha(partie.sha256)?.etat == EtatsFichier.PRESENT
    }

    // ------------------------------------------------------------------------------------------
    // Pour le moteur de synchro et le périmètre
    // ------------------------------------------------------------------------------------------

    /**
     * Pour `MoteurSynchro(enSuspens = …)` : vrai pour une annotation (non supprimée) posée sur une
     * reçue dont la partie n'existe pas encore sur la tablette. Elle reste dans la file et partira
     * quand la partie aura été tirée. Une annotation supprimée part toujours (le NAS l'oublie).
     */
    fun enSuspens(ligne: LigneLocale): Boolean {
        if (ligne.type != "annotation" || ligne.supprime) return false
        val partie = runCatching { ligne.donnees["partie"]?.jsonPrimitive?.contentOrNull }.getOrNull() ?: return false
        if (partie !in partiesRecues()) return false
        return conteneur.base.parties().parUuid(partie) == null
    }

    /** Les parties des reçues encore dans « Reçues » (pour `Perimetre.Contexte.partiesRecues`). */
    fun partiesRecues(): Set<String> = partiesRecues(envois.tous())
}

/** Lit une liste JSON d'uuid gardée en texte dans [EnvoiImport] (`oeuvres`, `parties`, `doublon_parties`). */
internal fun lireListe(texte: String?): List<String> = runCatching {
    JsonApi.parseToJsonElement(texte ?: "[]").let { it as? JsonArray }?.mapNotNull { it.jsonPrimitive.contentOrNull }
}.getOrNull().orEmpty()
