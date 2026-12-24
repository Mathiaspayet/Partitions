package fr.partitions.lecteur.ui.theme

import kotlin.math.atan2
import kotlin.math.cbrt
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/**
 * La couleur calmée d'une formation : la couleur choisie reste telle quelle en base, l'écran n'en montre que trois teintes
 * calculées, en ARGB opaque. Sobres et lisibles quel que soit le choix, un jaune vif compris : la teinte est gardée, la
 * saturation plafonnée, la clarté imposée.
 *
 * Le même calcul est fait par le site (`serveur/web/couleurs.py`) : règles et cas dans `contrats/couleurs.json`. Dans un
 * écran : `remember(couleur) { CouleursFormation.de(couleur) }`, puis `Color(teintes.clair)`. Jamais sur liseuse (§12.9).
 */
data class CouleursFormation(
    /** L'accent, et le fond du sigle (lettres blanches). */
    val clair: Int,
    /** L'accent la nuit. */
    val sombre: Int,
    /** Le fond du sigle la nuit (lettres blanches). */
    val sigleSombre: Int,
) {
    companion object {
        /** L'accent de l'appli, hors d'une formation et pour une couleur illisible. */
        const val ACCENT_APPLI = "#1F4E79"

        /** Les trois teintes d'une couleur « #RRGGBB » ; vide, absente ou illisible : celles de l'accent de l'appli. */
        fun de(couleur: String?): CouleursFormation {
            val rvb = (couleur?.takeIf(::estLisible) ?: ACCENT_APPLI).drop(1).toInt(16)
            val (saturation, teinte) = saturationEtTeinte(rvb)
            val k = if (saturation < SATURATION_D_UN_GRIS) 0.0 else min(SATURATION_MAXIMALE, saturation)
            return CouleursFormation(
                clair = affichable(0.42, k, teinte),
                sombre = affichable(0.80, 0.85 * k, teinte),
                sigleSombre = affichable(0.50, 1.1 * k, teinte),
            )
        }
    }
}

private const val SATURATION_D_UN_GRIS = 0.02
private const val SATURATION_MAXIMALE = 0.095

/** « #RRGGBB » exactement. Chaque chiffre est vérifié : `toInt(16)` accepte un signe et les chiffres d'autres écritures. */
private fun estLisible(couleur: String): Boolean =
    couleur.length == 7 && couleur[0] == '#' && couleur.drop(1).all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }

/** C et h (en radians) d'OKLCH ; la clarté d'origine ne sert pas. */
private fun saturationEtTeinte(rvb: Int): Pair<Double, Double> {
    fun lineaire(decalage: Int): Double {
        val c = (rvb shr decalage and 0xFF) / 255.0
        return if (c <= 0.04045) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
    }
    val r = lineaire(16)
    val v = lineaire(8)
    val b = lineaire(0)
    val grand = cbrt(0.4122214708 * r + 0.5363325363 * v + 0.0514459929 * b)
    val moyen = cbrt(0.2119034982 * r + 0.6806995451 * v + 0.1073969566 * b)
    val court = cbrt(0.0883024619 * r + 0.2817188376 * v + 0.6299787005 * b)
    val axeA = 1.9779984951 * grand - 2.428592205 * moyen + 0.4505937099 * court
    val axeB = 0.0259040371 * grand + 0.7827717662 * moyen - 0.808675766 * court
    return hypot(axeA, axeB) to atan2(axeB, axeA)
}

/** OKLCH → rouge, vert, bleu linéaires, hors de [0, 1] si l'écran ne sait pas montrer cette couleur. */
private fun versRvb(clarte: Double, saturation: Double, teinte: Double): DoubleArray {
    val a = saturation * cos(teinte)
    val b = saturation * sin(teinte)
    fun cube(x: Double) = x * x * x
    val grand = cube(clarte + 0.3963377774 * a + 0.2158037573 * b)
    val moyen = cube(clarte - 0.1055613458 * a - 0.0638541728 * b)
    val court = cube(clarte - 0.0894841775 * a - 1.291485548 * b)
    return doubleArrayOf(
        4.0767416621 * grand - 3.3077115913 * moyen + 0.2309699292 * court,
        -1.2684380046 * grand + 2.6097574011 * moyen - 0.3413193965 * court,
        -0.0041960863 * grand - 0.7034186147 * moyen + 1.707614701 * court,
    )
}

/** OKLCH → ARGB. Hors de l'écran, on perd de la saturation, jamais de la clarté : les contrastes tiennent. */
private fun affichable(clarte: Double, saturationVoulue: Double, teinte: Double): Int {
    var saturation = saturationVoulue
    var rvb = versRvb(clarte, saturation, teinte)
    while (saturation > 0 && rvb.any { it < -0.0005 || it > 1.0005 }) {
        saturation = max(saturation - 0.002, 0.0)
        rvb = versRvb(clarte, saturation, teinte)
    }
    return rvb.fold(0xFF) { argb, composante ->
        val c = composante.coerceIn(0.0, 1.0)
        val corrigee = if (c <= 0.0031308) 12.92 * c else 1.055 * c.pow(1 / 2.4) - 0.055
        // La partie entière de x + 0,5 : la même règle d'arrondi qu'en Python.
        (argb shl 8) or (corrigee * 255 + 0.5).toInt()
    }
}
