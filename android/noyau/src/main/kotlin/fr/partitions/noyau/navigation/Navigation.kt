package fr.partitions.noyau.navigation

import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.regles.OrdreLecture
import kotlin.math.max
import kotlin.math.min

/**
 * Navigation dans le lecteur (architecture §12.6). Mêmes règles que `bibliotheque/navigation.py` ;
 * cas dans contrats/modes_de_page.json et contrats/setlist.json.
 *
 * Vocabulaire : une **position** est un index dans l'ordre de lecture (§5.3) ; un **état** de lecture
 * dit quelle position est affichée (et, en demi-page, si l'écran est partagé ; en défilement, de
 * combien de pixels on a défilé ; s'il y a un « ← retour » de lien en attente). Le **bord** vaut
 * « fin » quand « suivante » ne peut plus avancer, « debut » quand « précédente » ne peut plus reculer.
 */

/** Mode de page : une_page, deux_pages (avance 1 ou 2), demi_page ou defilement. */
data class ModePage(val type: String = UNE_PAGE, val avance: Int = 1) {
    companion object {
        const val UNE_PAGE = "une_page"
        const val DEUX_PAGES = "deux_pages"
        const val DEMI_PAGE = "demi_page"
        const val DEFILEMENT = "defilement"
        val MODES = listOf(UNE_PAGE, DEUX_PAGES, DEMI_PAGE, DEFILEMENT)
    }
}

/** En défilement : hauteur de l'écran et, par numéro de page, sa hauteur affichée et ses bornes. */
data class Defilement(val hauteurEcran: Double?, val pages: List<PageDefilement>?)

/** État de lecture d'une partie. `retour` : l'état d'où l'on a suivi un lien (un seul niveau). */
data class EtatLecture(
    val position: Int,
    val demi: Boolean = false,
    val decalage: Double? = null,
    val retour: EtatLecture? = null,
) {
    fun sansRetour() = copy(retour = null)
}

/** Commandes du lecteur (pédale, toucher, balayage, boutons). */
sealed interface Commande {
    data object Suivante : Commande
    data object Precedente : Commande
    data object Retour : Commande
    data class Lien(val depuis: Int, val ciblePage: Int, val cibleY: Double? = null) : Commande
    data class AllerA(val position: Int, val y: Double? = null) : Commande
    /** Setlist seulement. */
    data object MorceauSuivant : Commande
    data object MorceauPrecedent : Commande
    data class AllerAElement(val element: String?, val position: Int? = null) : Commande
}

object Bords {
    const val DEBUT = "debut"
    const val FIN = "fin"
}

/** Résultat d'une commande : le nouvel état et, si l'on est bloqué, le bord atteint. */
data class Resultat<E>(val etat: E, val bord: String? = null)

/** Partie ou mode inutilisable ; code : mode_inconnu, partie_vide, defilement_incomplet. */
class ErreurNavigation(val code: String, message: String) : IllegalArgumentException(message)

/** Ce que la navigation doit savoir d'une partie : ses positions, le mode, et le défilement. */
class ContextePartie(positions: List<Int>, mode: ModePage, defilement: Defilement? = null) {
    val positions: List<Int> = positions.toList()
    val mode: ModePage
    val hauteurEcran: Double
    val pages: List<PageDefilement>
    val hauteurs: List<Double>
    val hauts: List<Double>
    val decalageMax: Double

    init {
        if (mode.type !in ModePage.MODES) throw ErreurNavigation("mode_inconnu", "Mode de page inconnu : ${mode.type}")
        this.mode = if (mode.type == ModePage.DEUX_PAGES) mode.copy(avance = if (mode.avance == 2) 2 else 1) else mode
        if (positions.isEmpty()) throw ErreurNavigation("partie_vide", "Une partie a au moins une page.")
        if (this.mode.type == ModePage.DEFILEMENT) {
            if (defilement?.hauteurEcran == null || defilement.pages == null) {
                throw ErreurNavigation("defilement_incomplet", "Le défilement demande la hauteur de l'écran et celle des pages.")
            }
            hauteurEcran = defilement.hauteurEcran
            pages = defilement.pages
            hauteurs = positions.map { defilement.pages[it].hauteur }
            val h = ArrayList<Double>()
            h.add(0.0)
            for (hauteur in hauteurs.dropLast(1)) h.add(h.last() + hauteur)
            hauts = h
            decalageMax = max(0.0, hauts.last() + hauteurs.last() - hauteurEcran)
        } else {
            hauteurEcran = 0.0
            pages = emptyList()
            hauteurs = emptyList()
            hauts = emptyList()
            decalageMax = 0.0
        }
    }

    val n: Int get() = positions.size
}

object Navigation {
    const val PAS_DEFILEMENT = 0.9 // une pression fait défiler de 90 % de la hauteur visible
    const val MARGE_BORD_PX = 0.5 // en défilement, à moins d'un demi-pixel du bout, on est au bout

    /** Les pages à lire : l'ordre de lecture de la partie, ou toutes ses pages dans l'ordre. */
    fun positionsDe(nbPages: Int, ordre: List<Int>?): List<Int> = OrdreLecture.positions(ordre, nbPages)

    // --- Défilement ---

    private fun positionAuDecalage(c: ContextePartie, decalage: Double): Int {
        var position = 0
        for ((index, haut) in c.hauts.withIndex()) if (haut <= decalage + 1e-9) position = index
        return position
    }

    private fun decalageVers(c: ContextePartie, position: Int, y: Double?): Double {
        var decalage = c.hauts[position]
        if (y != null) {
            val page = c.pages[c.positions[position]]
            if (page.y1 > page.y0) decalage += (min(max(y, page.y0), page.y1) - page.y0) / (page.y1 - page.y0) * c.hauteurs[position]
        }
        return min(max(decalage, 0.0), c.decalageMax)
    }

    private fun etatDefilement(c: ContextePartie, decalage: Double, retour: EtatLecture? = null) =
        EtatLecture(positionAuDecalage(c, decalage), false, decalage, retour)

    // --- Une partie ---

    /** État qui montre la position (en entier) ; « y » (repère de lecture) ne sert qu'au défilement. */
    fun allerA(c: ContextePartie, position: Int, y: Double? = null): EtatLecture {
        var p = min(max(position, 0), c.n - 1)
        if (c.mode.type == ModePage.DEFILEMENT) return etatDefilement(c, decalageVers(c, p, y))
        // En avançant d'une page, le dernier écran est (n − 2, n − 1) : jamais une page seule à gauche.
        if (c.mode.type == ModePage.DEUX_PAGES && c.mode.avance == 1 && p == c.n - 1 && c.n >= 2) p = c.n - 2
        return EtatLecture(p)
    }

    fun etatDebut(c: ContextePartie) = allerA(c, 0)

    /** Le dernier écran de la partie (celui où « suivante » arrive au bout). */
    fun etatFin(c: ContextePartie): EtatLecture = when (c.mode.type) {
        ModePage.DEFILEMENT -> etatDefilement(c, c.decalageMax)
        ModePage.DEUX_PAGES -> EtatLecture(if (c.mode.avance == 1) max(0, c.n - 2) else 2 * ((c.n - 1) / 2))
        else -> EtatLecture(c.n - 1)
    }

    /** Ce qui est affiché : liste de (position, page, place[, y en défilement]). */
    fun ecran(c: ContextePartie, etat: EtatLecture): List<ElementEcran> {
        val p = etat.position
        return when {
            c.mode.type == ModePage.DEUX_PAGES -> buildList {
                add(ElementEcran(p, c.positions[p], "gauche"))
                if (p + 1 < c.n) add(ElementEcran(p + 1, c.positions[p + 1], "droite"))
            }
            c.mode.type == ModePage.DEMI_PAGE && etat.demi -> listOf(
                ElementEcran(p + 1, c.positions[p + 1], "haut"),
                ElementEcran(p, c.positions[p], "bas"),
            )
            c.mode.type == ModePage.DEFILEMENT -> {
                val decalage = etat.decalage ?: 0.0
                val basEcran = decalage + c.hauteurEcran
                c.hauts.indices.filter { c.hauts[it] < basEcran && c.hauts[it] + c.hauteurs[it] > decalage }
                    .map { ElementEcran(it, c.positions[it], "defilement", c.hauts[it] - decalage) }
            }
            else -> listOf(ElementEcran(p, c.positions[p], "entiere"))
        }
    }

    fun auBout(c: ContextePartie, etat: EtatLecture) = suivante(c, etat) == null

    fun auDebut(c: ContextePartie, etat: EtatLecture) = precedente(c, etat) == null

    private fun suivante(c: ContextePartie, etat: EtatLecture): EtatLecture? {
        val p = etat.position
        return when (c.mode.type) {
            ModePage.DEFILEMENT -> {
                val decalage = etat.decalage ?: 0.0
                if (decalage >= c.decalageMax - MARGE_BORD_PX) null
                else etatDefilement(c, min(decalage + PAS_DEFILEMENT * c.hauteurEcran, c.decalageMax))
            }
            ModePage.DEUX_PAGES -> if (p + 2 <= c.n - 1) EtatLecture(p + c.mode.avance) else null
            ModePage.DEMI_PAGE -> when {
                etat.demi -> EtatLecture(p + 1)
                p < c.n - 1 -> EtatLecture(p, true)
                else -> null
            }
            else -> if (p < c.n - 1) EtatLecture(p + 1) else null
        }
    }

    private fun precedente(c: ContextePartie, etat: EtatLecture): EtatLecture? {
        val p = etat.position
        return when (c.mode.type) {
            ModePage.DEFILEMENT -> {
                val decalage = etat.decalage ?: 0.0
                if (decalage <= MARGE_BORD_PX) null else etatDefilement(c, max(decalage - PAS_DEFILEMENT * c.hauteurEcran, 0.0))
            }
            ModePage.DEUX_PAGES -> if (p > 0) EtatLecture(max(0, p - c.mode.avance)) else null
            // « Précédente » défait exactement la dernière étape.
            ModePage.DEMI_PAGE -> when {
                etat.demi -> EtatLecture(p)
                p > 0 -> EtatLecture(p - 1, true)
                else -> null
            }
            else -> if (p > 0) EtatLecture(p - 1) else null
        }
    }

    private fun memePage(c: ContextePartie, avant: EtatLecture, apres: EtatLecture): Boolean =
        if (c.mode.type == ModePage.DEFILEMENT) avant.position == apres.position
        else avant.position == apres.position && avant.demi == apres.demi

    /**
     * Position visée par un lien posé sur la position « depuis » : la première après elle dont la page
     * est ciblePage, à défaut la première de cette page ; null si la page n'est pas dans l'ordre de lecture.
     */
    fun cibleLien(c: ContextePartie, depuis: Int, ciblePage: Int): Int? {
        val candidates = c.positions.indices.filter { c.positions[it] == ciblePage }
        if (candidates.isEmpty()) return null
        return candidates.firstOrNull { it > depuis } ?: candidates[0]
    }

    /** Applique une commande à l'état d'une partie. */
    fun appliquer(c: ContextePartie, etat: EtatLecture, commande: Commande): Resultat<EtatLecture> {
        val retour = etat.retour
        return when (commande) {
            Commande.Suivante -> {
                val suivant = suivante(c, etat) ?: return Resultat(etat, Bords.FIN)
                Resultat(suivant.copy(retour = if (memePage(c, etat, suivant)) retour else null))
            }
            Commande.Precedente -> {
                if (retour != null) return Resultat(retour.sansRetour())
                val precedent = precedente(c, etat) ?: return Resultat(etat, Bords.DEBUT)
                Resultat(precedent)
            }
            Commande.Retour -> Resultat(retour?.sansRetour() ?: etat)
            is Commande.Lien -> {
                val cible = cibleLien(c, commande.depuis, commande.ciblePage) ?: return Resultat(etat)
                Resultat(allerA(c, cible, commande.cibleY).copy(retour = etat.sansRetour()))
            }
            is Commande.AllerA -> Resultat(allerA(c, commande.position, commande.y))
            else -> throw IllegalArgumentException("Commande inconnue dans une partie : $commande")
        }
    }

    /** Nouveau contexte et état quand on change de mode : on garde la position, on perd le retour. */
    fun changerMode(c: ContextePartie, etat: EtatLecture, mode: ModePage, defilement: Defilement? = null): Pair<ContextePartie, EtatLecture> {
        val nouveau = ContextePartie(c.positions, mode, defilement)
        return nouveau to allerA(nouveau, etat.position)
    }
}
