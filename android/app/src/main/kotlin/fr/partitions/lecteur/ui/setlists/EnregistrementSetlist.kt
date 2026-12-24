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
        val presente = conteneur.ecritures.changerSetlist(uuid) { actuelle -> EditionSetlist.fusionner(actuelle, origine, brouillon) }
        return if (presente) uuid else creer(brouillon)
    }

    /** Ajoute un morceau à la fin, par-dessus la version actuelle, sauf s'il y est déjà. */
    suspend fun ajouterMorceau(uuid: String, oeuvre: String): AjoutMorceau {
        var resultat: AjoutMorceau = AjoutMorceau.Absente
        conteneur.ecritures.changerSetlist(uuid) { actuelle ->
            val ajoutee = EditionSetlist.ajouterOeuvre(actuelle, oeuvre)
            resultat = when {
                actuelle.elements.any { it.oeuvre == oeuvre } -> AjoutMorceau.Deja
                ajoutee == actuelle -> AjoutMorceau.Pleine
                else -> AjoutMorceau.Fait(ajoutee.elements.last().cle)
            }
            ajoutee.takeIf { resultat is AjoutMorceau.Fait }
        }
        return resultat
    }

    /** Retire ce que [ajouterMorceau] vient d'ajouter ; rien si, entre-temps, cet élément a disparu ou n'est plus ce morceau. */
    suspend fun retirerMorceau(uuid: String, cle: String, oeuvre: String) {
        conteneur.ecritures.changerSetlist(uuid) { actuelle ->
            if (actuelle.elements.any { it.cle == cle && it.oeuvre == oeuvre }) EditionSetlist.retirer(actuelle, cle) else null
        }
    }

    /** Duplique une setlist (titre « … (copie) », même contenu). Rend l'uuid de la copie, null si introuvable. */
    suspend fun dupliquer(uuid: String): String? {
        val actuelle = conteneur.bibliotheque.setlist(uuid).first()?.donnees ?: return null
        val moi = conteneur.bibliotheque.moi().first()
        return conteneur.ecritures.creerSetlist(EditionSetlist.dupliquer(actuelle, moi)).uuid
    }
}

/** Ce qu'a donné l'ajout d'un morceau à une setlist. */
sealed interface AjoutMorceau {
    /** `cle` : l'élément ajouté, pour « Annuler ». */
    data class Fait(val cle: String) : AjoutMorceau
    data object Deja : AjoutMorceau
    data object Pleine : AjoutMorceau
    data object Absente : AjoutMorceau
}
