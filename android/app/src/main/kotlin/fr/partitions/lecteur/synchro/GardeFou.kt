package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur
import fr.partitions.noyau.synchro.ApiSynchro
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext

/**
 * Le garde-fou des 50 % côté appli (architecture §6.3 étape 5). Quand le NAS a beaucoup moins de
 * partitions que la tablette, le moteur ne retire rien et lève l'indicateur `gardeFou` ; l'écran d'état
 * de la synchro montre alors [MoteurSynchro.TEXTE_GARDE_FOU] et un bouton. Après confirmation dans
 * l'écran, [confirmer] appelle [MoteurSynchro.confirmerRetrait] : la file part d'abord au NAS, puis un
 * tirage complet retire ce qui n'y est plus (jamais une ligne en attente) et l'indicateur retombe.
 *
 * Le moteur prend le verrou de synchro de tout le processus ([MoteurSynchro.VERROU_GLOBAL]) : si une
 * synchro tourne déjà, rien n'est fait (« déjà en cours »). En scène, rien n'est fait non plus.
 */
class GardeFou(
    private val conteneur: Conteneur,
    private val api: () -> ApiSynchro = { conteneur.clientApi },
) {
    /** Vrai tant que le garde-fou est levé (lu dans la base de la tablette). */
    fun leve(): Flow<Boolean> = conteneur.bibliotheque.etatSynchro().map { it.gardeFou }.distinctUntilChanged()

    /** La personne a confirmé le retrait : appelle [MoteurSynchro.confirmerRetrait], hors du fil principal. */
    suspend fun confirmer(): BilanSynchro = withContext(conteneur.io) {
        MoteurSynchro(
            conteneur.depot,
            api(),
            conteneur.horloges,
            modeScene = { conteneur.etatScene.enScene },
            versionCode = conteneur.versionCode,
        ).confirmerRetrait()
    }

    companion object {
        const val TEXTE_FAIT =
            "C'est fait : ce qui n'est plus sur le NAS a été retiré de la tablette. Les changements pas encore envoyés sont partis au NAS d'abord."
        const val TEXTE_PAS_ENCORE = "Rien n'a été retiré pour l'instant : réessayez plus tard."

        /** Ce qu'on dit à la personne après la confirmation : ce qui s'est passé, puis ce qu'elle peut faire. */
        fun message(bilan: BilanSynchro): String = when (bilan.issue) {
            IssueSynchro.TERMINEE -> bilan.message ?: TEXTE_FAIT
            IssueSynchro.DEJA_EN_COURS -> "Une synchronisation est déjà en cours. Rien n'a été retiré pour l'instant : réessayez dans un instant."
            IssueSynchro.SCENE -> "Mode scène : rien n'a été retiré. Réessayez après le concert."
            else -> listOfNotNull(bilan.message, TEXTE_PAS_ENCORE).joinToString(" ")
        }
    }
}
