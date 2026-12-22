package fr.partitions.lecteur.pdf

import android.graphics.Bitmap
import android.graphics.Color
import kotlin.math.abs

/**
 * Le critère de l'architecture (§12.12) pour comparer un rendu réel d'Android aux PNG de référence de
 * pypdfium2, partagé par tous les tests sur appareil qui comparent des pages (RenduPdfReelTest pour le
 * moteur seul, RenduLecteurReelTest pour le chemin complet du lecteur).
 *
 * Le PDFium d'Android et celui de pypdfium2 ne lissent pas les bords (traits de portée, lettres,
 * crochets) exactement pareil : comparer pixel à pixel compterait ces nuances (jusqu'à 6 % de pixels
 * « différents » sur partie-essai.pdf, alors que les deux images sont justes). On compare donc des
 * carrés de [COTE] × [COTE] pixels (luminance moyenne) : une zone est différente si sa luminance moyenne
 * s'écarte de plus de [ECART] niveaux. Calibrage (ci/ et §12.12) : deux moteurs de rendu différents
 * s'écartent de 0,1 à 3,5 % ; une échelle fausse de 1 % donne 17 %, une rotation de 1° 16 %, un
 * décalage de 3 pixels 6 %. Seuil retenu : [SEUIL] (3 % des carrés).
 */
object ComparaisonRendu {
    const val COTE = 4
    const val ECART = 40.0
    const val SEUIL = 0.03

    /** Part des carrés vraiment différents entre deux images de même taille (1.0 si les tailles diffèrent). */
    fun proportionDifferente(a: Bitmap, b: Bitmap): Double {
        if (a.width != b.width || a.height != b.height) return 1.0
        val la = luminancesReduites(a)
        val lb = luminancesReduites(b)
        var n = 0
        for (i in la.indices) if (abs(la[i] - lb[i]) > ECART) n++
        return n.toDouble() / la.size
    }

    /** Vrai si [a] ressemble à [b] selon le critère de §12.12. */
    fun ressemble(a: Bitmap, b: Bitmap): Boolean = proportionDifferente(a, b) <= SEUIL

    /** L'écart en clair, pour le message d'un test (« partie-essai-p0.png : 1,2 % de zones différentes »). */
    fun decrire(nom: String, part: Double): String = "$nom : ${"%.1f".format(part * 100)} % de zones de $COTE × $COTE pixels différentes"

    /** Luminance moyenne de chaque carré de [COTE] × [COTE] pixels (les bords incomplets sont ignorés). */
    private fun luminancesReduites(image: Bitmap): DoubleArray {
        val largeur = image.width / COTE
        val hauteur = image.height / COTE
        val pixels = IntArray(image.width * image.height).also { image.getPixels(it, 0, image.width, 0, 0, image.width, image.height) }
        val sortie = DoubleArray(largeur * hauteur)
        for (y in 0 until hauteur * COTE) {
            for (x in 0 until largeur * COTE) {
                val p = pixels[y * image.width + x]
                sortie[(y / COTE) * largeur + x / COTE] += 0.299 * Color.red(p) + 0.587 * Color.green(p) + 0.114 * Color.blue(p)
            }
        }
        for (i in sortie.indices) sortie[i] /= (COTE * COTE).toDouble()
        return sortie
    }
}
