package fr.partitions.lecteur.pdf

import android.graphics.Bitmap
import android.graphics.Matrix
import fr.partitions.noyau.geometrie.Taille
import java.io.Closeable
import java.io.File

/**
 * Le moteur de rendu des PDF (§12.5). Implémentations : [MoteurPdfAndroid] (PdfRenderer, sur la
 * tablette) et, dans les tests, `MoteurPdfImages` (les PNG de référence de contrats/pdf/rendus).
 *
 * Le module `lecture` ajoute au-dessus la file à priorités, le cache de bitmaps et la limite de deux
 * documents ouverts ; ce socle ne fait que le rendu, sur UN seul fil.
 */
interface MoteurPdf {
    /** Ouvre un PDF ; lève [PdfIllisible] s'il ne peut pas être lu (jamais de plantage). */
    suspend fun ouvrir(fichier: File): DocumentPdf
}

/** Un PDF ouvert. À fermer après usage (`use { }`). */
interface DocumentPdf : Closeable {
    val nombrePages: Int

    /**
     * Taille de la page `page` (0 = première) dans le repère des annotations, en points : la boîte
     * visible tournée du /Rotate du PDF (§5.5), c'est-à-dire ce que rend PDFium.
     */
    suspend fun taille(page: Int): Taille

    /**
     * Dessine la page dans `cible` : fond blanc d'abord, puis la page transformée par `matrice`
     * (points du repère des annotations → pixels de `cible` ; rognage, rotation et échelle compris).
     */
    suspend fun rendre(page: Int, cible: Bitmap, matrice: Matrix)
}

/**
 * Le PDF ne peut pas être lu (fichier abîmé, protégé, illisible par Android). L'écran affiche
 * « Partie illisible » avec ce message, et l'appli continue.
 */
class PdfIllisible(message: String, cause: Throwable? = null) : Exception(message, cause) {
    companion object {
        const val TEXTE = "Cette partition ne peut pas être ouverte : le fichier est abîmé ou protégé. " +
            "Synchronisez la tablette pour le télécharger de nouveau, ou ouvrez-la depuis le site du NAS."
    }
}
