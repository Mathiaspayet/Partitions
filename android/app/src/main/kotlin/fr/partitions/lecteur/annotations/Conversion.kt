package fr.partitions.lecteur.annotations

import android.content.res.AssetManager
import android.graphics.Typeface
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.noyau.annotations.Encre
import fr.partitions.noyau.annotations.PointEncre
import fr.partitions.noyau.geometrie.Point
import kotlinx.serialization.json.JsonObject

/**
 * Passage des pixels de l'écran au repère des annotations (§5.5) et retour. Le repère ne dépend ni de
 * l'écran, ni du rognage, ni de la rotation choisie : une annotation reste au même endroit de la musique.
 * Tous les calculs de géométrie sont ceux du noyau (PageAffichee → Geometrie, Encre).
 */
object Conversion {
    /** Rapport hauteur / largeur de la page (pour mesurer des distances « vraies » dans le repère). */
    fun rapport(page: PageAffichee): Double = page.tailleRepere.hauteur / page.tailleRepere.largeur

    /** Un point de l'écran (pixels de la vue de lecture) → repère de la page (0 à 1, peut en sortir). */
    fun versRepere(page: PageAffichee, x: Float, y: Float): Point = page.versRepere(x, y)

    /** Les points d'un trait saisi → points du repère, pression gardée (1 si l'appareil n'en donne pas). */
    fun pointsRepere(page: PageAffichee, points: List<PointEcran>): List<PointEncre> = points.map { p ->
        val r = page.versRepere(p.x, p.y)
        val pression = if (p.pression.isNaN() || p.pression <= 0f) 1.0 else p.pression.toDouble()
        PointEncre(r.x, r.y, pression)
    }

    /** Pixels de l'écran par largeur de page (pour exprimer un rayon de gomme en fraction de page). */
    fun pixelsParLargeur(page: PageAffichee): Double = page.tailleRepere.largeur * page.echelle

    /**
     * Un trait saisi → données d'une annotation « trait » ou « surligneur » (§5.5) : points lissés,
     * simplifiés et normalisés par le noyau (Encre.lisser). Null si le trait est vide.
     */
    fun donneesTrait(page: PageAffichee, points: List<PointEcran>, couleur: String, epaisseur: Double, opacite: Double): JsonObject? {
        val lisses = Encre.lisser(pointsRepere(page, points), rapport(page))
        if (lisses.isEmpty()) return null
        return Encre.donneesTrait(lisses, couleur, epaisseur, opacite)
    }
}

/** La police unique des annotations de texte (contrats/polices/NotoSans-Regular.ttf, copiée dans les assets). */
object PoliceAnnotations {
    const val FICHIER = "contrats/polices/NotoSans-Regular.ttf"

    @Volatile
    private var chargee: Typeface? = null

    fun charger(assets: AssetManager): Typeface = chargee ?: synchronized(this) {
        chargee ?: (runCatching { Typeface.createFromAsset(assets, FICHIER) }.getOrNull() ?: Typeface.SANS_SERIF).also { chargee = it }
    }
}

/**
 * Exécute `bloc` en ignorant ses erreurs : un dessin abîmé ou une saisie au stylet en panne ne doit
 * jamais interrompre la lecture (la partition reste lisible, l'annotation fautive est sautée).
 */
internal inline fun sansErreur(bloc: () -> Unit) {
    try {
        bloc()
    } catch (ignoree: Exception) {
        // Rien : voir ci-dessus.
    }
}
