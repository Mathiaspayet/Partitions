package fr.partitions.lecteur.pdf

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import fr.partitions.noyau.geometrie.Taille
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.util.concurrent.Executor
import java.util.concurrent.Executors

/**
 * Rendu par le PdfRenderer d'Android (PDFium). Tout passe par UN SEUL fil (§12.5) : PdfRenderer
 * n'accepte qu'une page ouverte à la fois et n'est pas sûr entre plusieurs fils.
 *
 * Ne fonctionne pas sous Robolectric (le rendu natif n'y existe pas) : les tests d'interface
 * utilisent `MoteurPdfImages`, et le vrai rendu est testé sur l'émulateur (androidTest).
 */
class MoteurPdfAndroid(
    private val executeur: Executor = Executors.newSingleThreadExecutor { r -> Thread(r, "rendu-pdf") },
) : MoteurPdf {
    private val filRendu: CoroutineDispatcher = executeur.asCoroutineDispatcher()

    override suspend fun ouvrir(fichier: File): DocumentPdf = withContext(filRendu) {
        var descripteur: ParcelFileDescriptor? = null
        try {
            descripteur = ParcelFileDescriptor.open(fichier, ParcelFileDescriptor.MODE_READ_ONLY)
            DocumentAndroid(PdfRenderer(descripteur), descripteur, filRendu, executeur)
        } catch (e: IOException) {
            descripteur?.close()
            throw PdfIllisible(PdfIllisible.TEXTE, e)
        } catch (e: SecurityException) {
            // PDF protégé par mot de passe.
            descripteur?.close()
            throw PdfIllisible(PdfIllisible.TEXTE, e)
        }
    }

    private class DocumentAndroid(
        private val rendu: PdfRenderer,
        private val descripteur: ParcelFileDescriptor,
        private val fil: CoroutineDispatcher,
        private val executeur: Executor,
    ) : DocumentPdf {
        private val tailles = HashMap<Int, Taille>()

        @Volatile
        private var ferme = false

        override val nombrePages: Int = rendu.pageCount

        private fun verifier(page: Int) {
            if (ferme) throw PdfIllisible("Le document est fermé.")
            if (page !in 0 until nombrePages) throw PdfIllisible("Page $page absente (le document en a $nombrePages).")
        }

        override suspend fun taille(page: Int): Taille = withContext(fil) {
            verifier(page)
            tailles.getOrPut(page) {
                // PdfRenderer donne déjà la boîte visible tournée du /Rotate : le repère des annotations.
                rendu.openPage(page).use { Taille(it.width.toDouble(), it.height.toDouble()) }
            }
        }

        override suspend fun rendre(page: Int, cible: Bitmap, matrice: Matrix) = withContext(fil) {
            verifier(page)
            cible.eraseColor(Color.WHITE)
            try {
                rendu.openPage(page).use { it.render(cible, null, matrice, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY) }
            } catch (e: IllegalStateException) {
                throw PdfIllisible(PdfIllisible.TEXTE, e)
            }
        }

        override fun close() {
            if (ferme) return
            ferme = true
            // Fermé sur le fil de rendu, après un rendu éventuellement en cours (jamais en même temps).
            executeur.execute {
                try {
                    rendu.close()
                } finally {
                    descripteur.close()
                }
            }
        }
    }
}
