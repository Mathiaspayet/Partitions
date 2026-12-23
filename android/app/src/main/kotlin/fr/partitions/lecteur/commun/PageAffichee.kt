package fr.partitions.lecteur.commun

import android.graphics.Matrix
import android.graphics.RectF
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.Morceau
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille

/**
 * Le contrat entre le lecteur et le calque d'annotations : où est dessinée une page à l'écran
 * (§5.3, §5.5, contrats/geometrie_page.json). Le lecteur le calcule avec le noyau
 * (`Geometrie.mettreEnPage` puis `Geometrie.dessin`) ; le calque s'en sert pour dessiner les
 * annotations et pour convertir les points saisis. Toutes les positions sont en pixels de la vue de
 * lecture (coin haut gauche = 0, 0).
 *
 * Le repère des annotations est normalisé : (0, 0) en haut à gauche de la page, (1, 1) en bas à droite,
 * avant la rotation choisie par la personne (§5.5). Il ne change jamais avec le rognage, la rotation ou
 * la taille de l'écran : une annotation reste au même endroit de la musique.
 */
data class PageAffichee(
    /** uuid de la partie. */
    val partie: String,
    /** Numéro de la page dans le PDF (0 = première). */
    val page: Int,
    /** Position dans l'ordre de lecture (une page peut être lue deux fois : reprises). */
    val position: Int,
    /** Taille du repère des annotations, en points PDF (boîte visible tournée du /Rotate du PDF). */
    val tailleRepere: Taille,
    /** Rotation choisie par la personne (0, 90, 180, 270), dans le sens des aiguilles d'une montre. */
    val rotation: Int,
    /** Placement donné par le noyau (page entière, échelle, matrice, partie visible), agrandissement compris. */
    val morceau: Morceau,
    /** Le même, page entière : ce qui s'arrange autour de la page ne bouge pas quand on l'agrandit. */
    val entiere: Morceau = morceau,
) {
    /** La partie visible de la page à l'écran (rognage et demi-page compris), à utiliser comme clip. */
    val rectangleEcran: RectF
        get() = morceau.decoupe.let { RectF(it.x0.toFloat(), it.y0.toFloat(), it.x1.toFloat(), it.y1.toFloat()) }

    /** Pixels par point PDF (pour les épaisseurs : Geometrie.largeurTrait(..., echelle)). */
    val echelle: Double get() = morceau.echelle

    /** Point de l'écran → repère des annotations (peut sortir de [0, 1] si l'on touche hors de la page). */
    fun versRepere(x: Float, y: Float): Point = Geometrie.ecranVersRepere(Point(x.toDouble(), y.toDouble()), morceau, rotation)

    /** Repère des annotations → point de l'écran. */
    fun versEcran(point: Point): Point {
        val m = morceau.matrice
        val px = point.x * tailleRepere.largeur
        val py = point.y * tailleRepere.hauteur
        return Point(m[0] * px + m[2] * py + m[4], m[1] * px + m[3] * py + m[5])
    }

    /**
     * Matrice Android repère normalisé (u, v) → écran : à poser sur le Canvas (`canvas.concat`) pour
     * dessiner les annotations directement avec leurs coordonnées de 0 à 1.
     */
    fun matricePageVersEcran(): Matrix {
        val m = morceau.matrice
        return Matrix().apply {
            setValues(floatArrayOf(m[0].toFloat(), m[2].toFloat(), m[4].toFloat(), m[1].toFloat(), m[3].toFloat(), m[5].toFloat(), 0f, 0f, 1f))
            preScale(tailleRepere.largeur.toFloat(), tailleRepere.hauteur.toFloat())
        }
    }

    /** L'inverse : écran → repère normalisé (pour convertir un trait saisi d'un seul coup). */
    fun matriceEcranVersPage(): Matrix = Matrix().also { matricePageVersEcran().invert(it) }
}
