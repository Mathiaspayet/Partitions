package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.donnees.AnnotationLocale
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull

/**
 * Un lien de saut (annotation de type « lien », §5.5) : un rectangle de la page, dans le repère des
 * annotations ((x, y) = coin haut gauche, largeur et hauteur en fraction de la page), et sa cible.
 */
data class LienSaut(
    val page: Int,
    val x: Double,
    val y: Double,
    val largeur: Double,
    val hauteur: Double,
    val ciblePage: Int,
    /** Ordonnée du repère de lecture de la page cible (utilisée en défilement). */
    val cibleY: Double?,
) {
    fun contient(u: Double, v: Double): Boolean = u >= x && u <= x + largeur && v >= y && v <= y + hauteur

    companion object {
        private fun nombre(o: JsonObject, cle: String): Double? = (o[cle] as? JsonPrimitive)?.doubleOrNull

        /** Le lien d'une annotation, ou null si ce n'en est pas un (ou s'il est incomplet). */
        fun depuis(a: AnnotationLocale): LienSaut? {
            if (a.type != "lien") return null
            val d = a.dessin
            val x = nombre(d, "x") ?: return null
            val y = nombre(d, "y") ?: return null
            val largeur = nombre(d, "largeur") ?: return null
            val hauteur = nombre(d, "hauteur") ?: return null
            val cible = (d["cible_page"] as? JsonPrimitive)?.intOrNull ?: return null
            if (largeur <= 0 || hauteur <= 0 || cible < 0) return null
            return LienSaut(a.page, x, y, largeur, hauteur, cible, nombre(d, "cible_y"))
        }

        /**
         * Les liens que la personne peut suivre : les siens et, si elle les affiche, ceux de l'autre
         * compte (ceux qu'elle voit sur la page).
         */
        fun visibles(annotations: List<AnnotationLocale>, moi: String?, autreCompte: Boolean): List<LienSaut> =
            annotations.filter { it.utilisateur == null || it.utilisateur == moi || autreCompte }.mapNotNull { depuis(it) }

        /**
         * Le lien touché au point (x, y) de l'écran (pixels de la vue de lecture), avec la page où il est
         * dessiné ; seulement dans la partie visible de cette page (demi-page, rognage).
         */
        fun touche(pages: List<PageAffichee>, liens: List<LienSaut>, x: Float, y: Float): Pair<PageAffichee, LienSaut>? {
            for (page in pages) {
                val visible = page.morceau.decoupe
                if (x < visible.x0 || x > visible.x1 || y < visible.y0 || y > visible.y1) continue
                val point = page.versRepere(x, y)
                val lien = liens.lastOrNull { it.page == page.page && it.contient(point.x, point.y) }
                if (lien != null) return page to lien
            }
            return null
        }
    }
}
