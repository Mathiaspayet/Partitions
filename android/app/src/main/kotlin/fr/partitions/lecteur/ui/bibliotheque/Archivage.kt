package fr.partitions.lecteur.ui.bibliotheque

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionSignalement
import fr.partitions.lecteur.commun.Signalement
import kotlinx.coroutines.launch

/** Un morceau dans une formation, avec les noms à écrire dans les messages. */
data class MorceauDeFormation(val oeuvre: String, val titre: String, val ensemble: String, val nomFormation: String)

/**
 * Archive un morceau pour la personne de la tablette, ou le remet en cours, sans réseau (la synchro l'enverra),
 * puis le dit avec un bouton « Annuler ». Le travail survit à l'écran : on peut quitter la liste aussitôt.
 */
fun changerArchive(conteneur: Conteneur, morceau: MorceauDeFormation, archive: Boolean, avecMessage: Boolean = true) {
    val textes = conteneur.contexte
    conteneur.portee.launch {
        try {
            conteneur.ecritures.definirArchive(morceau.ensemble, morceau.oeuvre, archive)
            if (avecMessage) {
                conteneur.gardien.signaler(
                    Signalement(
                        textes.getString(if (archive) R.string.bibliotheque_archive_fait else R.string.bibliotheque_remis_fait, morceau.titre, morceau.nomFormation),
                        action = ActionSignalement(textes.getString(R.string.bibliotheque_annuler)) {
                            changerArchive(conteneur, morceau, !archive, avecMessage = false)
                        },
                    ),
                )
            }
        } catch (e: Exception) {
            val raison = e.message ?: textes.getString(R.string.bibliotheque_erreur_inconnue)
            conteneur.gardien.signaler(Signalement(textes.getString(R.string.bibliotheque_archive_echec, morceau.titre, raison)))
        }
    }
}
