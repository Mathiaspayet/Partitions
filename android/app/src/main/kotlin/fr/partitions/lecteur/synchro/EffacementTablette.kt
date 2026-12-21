package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EtatsEnvoi
import kotlinx.coroutines.withContext
import java.io.File

/**
 * « Effacer les données de la tablette » (§12.3 règle 9) : la SEULE façon de vider la base locale.
 * Toujours une action humaine, après une confirmation qui dit combien de changements n'ont pas encore
 * été envoyés au NAS. Ni un 401, ni une révocation, ni un ré-appairage n'effacent quoi que ce soit.
 *
 * Effacé : la base (fiches, annotations, setlists, file d'envoi, rejets, journal), les PDF, les
 * partitions reçues, les vignettes, l'APK téléchargé, le jeton. Gardé : les réglages de l'appareil
 * (profil d'écran, pédale, thème…), qui ne concernent que cette tablette.
 */
class EffacementTablette(private val conteneur: Conteneur, private val orchestrateur: OrchestrateurSynchro) {
    /** Changements faits sur la tablette et pas encore arrivés au NAS (modifications et partitions reçues). */
    suspend fun nonEnvoyes(): Int = withContext(conteneur.io) {
        conteneur.depot.lignesEnAttente().size + conteneur.base.envois().parEtat(EtatsEnvoi.A_ENVOYER).size
    }

    /** Efface tout (après confirmation). Attend la fin d'une synchro en cours. */
    suspend fun effacer() = orchestrateur.horsSynchro {
        withContext(conteneur.io) {
            // Room refuse de vider la base sur le fil principal : tout se fait en arrière-plan.
            conteneur.base.clearAllTables()
            val d = conteneur.dossiers
            listOf(d.fichiers, d.envois, d.miniatures, d.maj).forEach { viderDossier(it) }
            conteneur.coffre.effacer()
        }
        conteneur.reglages.ecrireModule(OrchestrateurSynchro.CLE_PLACE_MANQUANTE, null)
        conteneur.reglages.modifier { it.copy(appareilUuid = null, appareilNom = "", premierLancementTermine = false) }
        conteneur.journal("info", "Données de la tablette effacées à la demande de la personne.")
    }

    private fun viderDossier(dossier: File) {
        dossier.listFiles()?.forEach { it.deleteRecursively() }
        dossier.mkdirs()
    }
}
