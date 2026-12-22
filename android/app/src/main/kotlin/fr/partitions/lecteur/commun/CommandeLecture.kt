package fr.partitions.lecteur.commun

import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.tournepage.ActionPedale

/** Ce qu'on demande au lecteur (les cinq actions affectables du tourne-page, §12.7). */
enum class ActionLecture {
    SUIVANTE,
    PRECEDENTE,
    MORCEAU_SUIVANT,
    MORCEAU_PRECEDENT,

    /** Retour de lien (revient d'où l'on a sauté). */
    RETOUR,
}

/** D'où vient la commande (pour le journal, le minutage et la règle « en scène, pédale seulement »). */
enum class SourceCommande { PEDALE, TOUCHER, BALAYAGE, GESTE_TETE, MINUTAGE, INTERFACE }

/**
 * Une commande envoyée au lecteur par le tourne-page (pédale, zones tactiles, geste de tête,
 * minutage) ou par un bouton de l'interface. Elle passe par le [BusCommandes].
 */
data class CommandeLecture(val action: ActionLecture, val source: SourceCommande) {
    /** La commande de navigation du noyau correspondante (navigation, §12.6). */
    fun versNavigation(): Commande = when (action) {
        ActionLecture.SUIVANTE -> Commande.Suivante
        ActionLecture.PRECEDENTE -> Commande.Precedente
        ActionLecture.MORCEAU_SUIVANT -> Commande.MorceauSuivant
        ActionLecture.MORCEAU_PRECEDENT -> Commande.MorceauPrecedent
        ActionLecture.RETOUR -> Commande.Retour
    }

    companion object {
        /** La commande d'une touche de pédale apprise. */
        fun depuis(action: ActionPedale, source: SourceCommande = SourceCommande.PEDALE) = CommandeLecture(
            when (action) {
                ActionPedale.SUIVANTE -> ActionLecture.SUIVANTE
                ActionPedale.PRECEDENTE -> ActionLecture.PRECEDENTE
                ActionPedale.MORCEAU_SUIVANT -> ActionLecture.MORCEAU_SUIVANT
                ActionPedale.MORCEAU_PRECEDENT -> ActionLecture.MORCEAU_PRECEDENT
                ActionPedale.RETOUR -> ActionLecture.RETOUR
            },
            source,
        )
    }
}
