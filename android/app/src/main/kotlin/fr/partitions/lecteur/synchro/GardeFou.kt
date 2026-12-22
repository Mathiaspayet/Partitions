package fr.partitions.lecteur.synchro

import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro

/**
 * Les textes du garde-fou des 50 % côté appli (architecture §6.3 étape 5). Quand le NAS a beaucoup moins
 * de partitions que la tablette, le moteur ne retire rien et lève l'indicateur `gardeFou` ; l'écran d'état
 * de la synchro montre alors en tête [MoteurSynchro.TEXTE_GARDE_FOU] (le seul texte du garde-fou, repris
 * par `MessagesEtat` pour les autres écrans) et le bouton « Retirer quand même… ». Après la question posée
 * dans l'écran, [OrchestrateurSynchro.confirmerRetrait] fait le retrait sous le verrou des synchros, puis
 * recalcule le périmètre. Ici : ce qu'on dit à la personne ensuite.
 */
object GardeFou {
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
