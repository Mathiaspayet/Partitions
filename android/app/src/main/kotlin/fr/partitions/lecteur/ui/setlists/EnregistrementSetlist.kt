package fr.partitions.lecteur.ui.setlists

import fr.partitions.lecteur.Conteneur
import fr.partitions.noyau.modeles.DonneesSetlist
import kotlinx.coroutines.flow.first

/**
 * Les écritures des setlists faites sur la tablette (création, modification, duplication), hors
 * ligne. Tout passe par l'API d'écriture locale du socle (`conteneur.ecritures`) : chaque écriture
 * donne à la setlist une nouvelle version locale, et la synchro l'enverra au NAS plus tard.
 */
class EnregistrementSetlist(private val conteneur: Conteneur) {

    /** Crée une setlist (la personne de la tablette en est la propriétaire). Rend son uuid. */
    suspend fun creer(brouillon: DonneesSetlist): String {
        val moi = conteneur.bibliotheque.moi().first()
        val propre = brouillon.copy(titre = brouillon.titre.trim(), lieu = brouillon.lieu.trim(), notes = brouillon.notes.trim())
        return conteneur.ecritures.creerSetlist(propre.copy(proprietaire = brouillon.proprietaire ?: moi)).uuid
    }

    /**
     * Enregistre les changements faits dans l'éditeur. `origine` est la setlist telle qu'elle était à
     * l'ouverture de l'éditeur : seuls les champs changés depuis sont écrits, par-dessus la version
     * actuelle (qu'une synchro a pu modifier pendant l'édition) ; rien de ce qui est arrivé entre-temps
     * n'est écrasé sans raison. Si la setlist a été supprimée entre-temps, le travail n'est pas perdu :
     * il est enregistré comme une nouvelle setlist. Rend l'uuid de la setlist enregistrée.
     */
    suspend fun modifier(uuid: String, origine: DonneesSetlist, brouillon: DonneesSetlist): String {
        val actuelle = conteneur.bibliotheque.setlist(uuid).first()?.donnees ?: return creer(brouillon)
        val fusion = EditionSetlist.fusionner(actuelle, origine, brouillon)
        if (fusion == actuelle) return uuid
        conteneur.ecritures.modifierSetlist(uuid, fusion)
        return uuid
    }

    /** Duplique une setlist (titre « … (copie) », même contenu). Rend l'uuid de la copie, null si introuvable. */
    suspend fun dupliquer(uuid: String): String? {
        val actuelle = conteneur.bibliotheque.setlist(uuid).first()?.donnees ?: return null
        val moi = conteneur.bibliotheque.moi().first()
        return conteneur.ecritures.creerSetlist(EditionSetlist.dupliquer(actuelle, moi)).uuid
    }
}
