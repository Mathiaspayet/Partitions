package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.reglages.ThemeLecture
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Thèmes de lecture (L5, §12.5) : une matrice de couleurs (comme `ColorMatrix` d'Android) appliquée
 * à l'image de la page au moment de la dessiner. Mêmes valeurs que le lecteur web
 * (`serveur/lecteur/static/lecteur/themes.mjs`, §8.4) :
 * - sépia, gris clair, anthracite, noir : le blanc du papier devient la couleur « papier » du thème,
 *   le noir de l'encre la couleur « encre », les gris entre les deux (luminance 0,299 R + 0,587 G +
 *   0,114 B) ;
 * - contraste élevé : un seuil t par page (méthode d'Otsu sur l'histogramme de luminance d'une copie
 *   de 256 px de large), puis gain 16 et décalage −16·t, même valeur sur R, V et B : ce qui est plus
 *   sombre que t devient noir, ce qui dépasse t + 16 devient blanc (scans gris, liseuses) ;
 * - original : aucune matrice.
 *
 * Les matrices sont des tableaux de 20 nombres (4 lignes R, V, B, A × 5 colonnes R, V, B, A,
 * décalage en 0..255), l'ordre de `android.graphics.ColorMatrix` et de
 * `androidx.compose.ui.graphics.ColorMatrix`. Fonctions pures, testées sans écran.
 */
object ThemesLecture {
    const val GAIN_CONTRASTE = 16
    const val LARGEUR_ANALYSE = 256

    /** Seuil d'une page uniforme (aucune séparation possible), comme le web. */
    const val SEUIL_PAR_DEFAUT = 127

    /** Couleurs (r, v, b) du papier et de l'encre ; `inverse` : fond sombre (anthracite, noir). */
    data class Couleurs(val papier: IntArray, val encre: IntArray, val inverse: Boolean)

    private val COULEURS = mapOf(
        ThemeLecture.SEPIA to Couleurs(intArrayOf(244, 236, 216), intArrayOf(59, 47, 37), false),
        ThemeLecture.GRIS_CLAIR to Couleurs(intArrayOf(218, 218, 218), intArrayOf(20, 20, 20), false),
        ThemeLecture.ANTHRACITE to Couleurs(intArrayOf(43, 45, 48), intArrayOf(226, 226, 226), true),
        ThemeLecture.NOIR to Couleurs(intArrayOf(0, 0, 0), intArrayOf(255, 255, 255), true),
    )

    fun luminance(r: Int, v: Int, b: Int): Double = 0.299 * r + 0.587 * v + 0.114 * b

    /** Couleur ARGB du fond autour des pages : le « papier » du thème (blanc pour original et contraste). */
    fun fond(theme: ThemeLecture): Int {
        val p = COULEURS[theme]?.papier ?: intArrayOf(255, 255, 255)
        return (0xFF shl 24) or (p[0] shl 16) or (p[1] shl 8) or p[2]
    }

    /** Couleur ARGB de l'« encre » du thème (texte des pages spéciales, repères) : noir pour original et contraste. */
    fun encre(theme: ThemeLecture): Int {
        val e = COULEURS[theme]?.encre ?: intArrayOf(0, 0, 0)
        return (0xFF shl 24) or (e[0] shl 16) or (e[1] shl 8) or e[2]
    }

    /** Vrai pour anthracite et noir : le calque des annotations est alors inversé (encre claire). */
    fun estInverse(theme: ThemeLecture): Boolean = COULEURS[theme]?.inverse ?: false

    /** Le thème a besoin du seuil d'Otsu de chaque page. */
    fun demandeSeuil(theme: ThemeLecture): Boolean = theme == ThemeLecture.CONTRASTE

    /** Histogramme de luminance (256 cases) de pixels ARGB (`Bitmap.getPixels`). */
    fun histogramme(pixels: IntArray): IntArray {
        val cases = IntArray(256)
        for (p in pixels) {
            val l = luminance((p shr 16) and 0xFF, (p shr 8) and 0xFF, p and 0xFF).roundToInt()
            cases[min(255, max(0, l))]++
        }
        return cases
    }

    /**
     * Seuil d'Otsu : t qui sépare au mieux l'encre (≤ t) du papier (> t), en maximisant la variance
     * entre les deux classes. Page vide ou uniforme : [SEUIL_PAR_DEFAUT].
     */
    fun seuilOtsu(cases: IntArray): Int {
        val total = cases.fold(0L) { s, n -> s + n }
        if (total == 0L) return SEUIL_PAR_DEFAUT
        var sommeTotale = 0.0
        for (i in 0 until 256) sommeTotale += i.toDouble() * cases[i]
        var poidsSombre = 0L
        var sommeSombre = 0.0
        var meilleur = -1.0
        var seuil = SEUIL_PAR_DEFAUT
        for (t in 0 until 256) {
            poidsSombre += cases[t]
            if (poidsSombre == 0L) continue
            val poidsClair = total - poidsSombre
            if (poidsClair == 0L) break
            sommeSombre += t.toDouble() * cases[t]
            val moyenneSombre = sommeSombre / poidsSombre
            val moyenneClair = (sommeTotale - sommeSombre) / poidsClair
            val ecart = moyenneSombre - moyenneClair
            val variance = poidsSombre.toDouble() * poidsClair.toDouble() * ecart * ecart
            if (variance > meilleur) {
                meilleur = variance
                seuil = t
            }
        }
        return seuil
    }

    /** Matrice 4 × 5 du thème (20 nombres) ; `seuil` ne sert qu'au contraste élevé ; null pour original. */
    fun matrice(theme: ThemeLecture, seuil: Int = SEUIL_PAR_DEFAUT): FloatArray? {
        if (theme == ThemeLecture.ORIGINAL) return null
        if (theme != ThemeLecture.CONTRASTE) return COULEURS.getValue(theme).let { teinter(it.papier, it.encre) }
        val m = FloatArray(20)
        for (canal in 0 until 3) {
            val i = canal * 5
            m[i] = (0.299 * GAIN_CONTRASTE).toFloat()
            m[i + 1] = (0.587 * GAIN_CONTRASTE).toFloat()
            m[i + 2] = (0.114 * GAIN_CONTRASTE).toFloat()
            m[i + 4] = (-GAIN_CONTRASTE * seuil).toFloat()
        }
        m[18] = 1f // l'alpha ne change jamais
        return m
    }

    /** Le blanc devient `papier` et le noir `encre` (r, v, b). Sert aussi aux images de page de l'appli en sombre (ui/theme). */
    fun teinter(papier: IntArray, encre: IntArray): FloatArray {
        val m = FloatArray(20)
        for (canal in 0 until 3) {
            val k = (papier[canal] - encre[canal]) / 255.0
            val i = canal * 5
            m[i] = (0.299 * k).toFloat()
            m[i + 1] = (0.587 * k).toFloat()
            m[i + 2] = (0.114 * k).toFloat()
            m[i + 4] = encre[canal].toFloat()
        }
        m[18] = 1f
        return m
    }

    /**
     * Inversion du calque d'annotations sur fond sombre : l'équivalent de `invert(1) hue-rotate(180deg)`
     * du web (§8.4) ; le noir devient blanc, les teintes restent reconnaissables.
     */
    fun matriceInversionAnnotations(): FloatArray {
        // hue-rotate(180°) H (filtre CSS), puis 255 − H·c : la somme de chaque ligne de H vaut 1.
        val h = arrayOf(
            floatArrayOf(-0.574f, 1.430f, 0.144f),
            floatArrayOf(0.426f, 0.430f, 0.144f),
            floatArrayOf(0.426f, 1.430f, -0.856f),
        )
        val m = FloatArray(20)
        for (ligne in 0 until 3) {
            for (col in 0 until 3) m[ligne * 5 + col] = -h[ligne][col]
            m[ligne * 5 + 4] = 255f
        }
        m[18] = 1f
        return m
    }

    /** Applique une matrice à un pixel ARGB (bornes 0..255), comme le filtre d'Android. Pour les tests. */
    fun appliquer(matrice: FloatArray?, pixel: Int): Int {
        if (matrice == null) return pixel
        val a = (pixel ushr 24) and 0xFF
        val r = (pixel shr 16) and 0xFF
        val v = (pixel shr 8) and 0xFF
        val b = pixel and 0xFF
        fun canal(i: Int): Int {
            val x = matrice[i] * r + matrice[i + 1] * v + matrice[i + 2] * b + matrice[i + 3] * a + matrice[i + 4]
            return min(255, max(0, x.roundToInt()))
        }
        return (canal(15) shl 24) or (canal(0) shl 16) or (canal(5) shl 8) or canal(10)
    }
}
