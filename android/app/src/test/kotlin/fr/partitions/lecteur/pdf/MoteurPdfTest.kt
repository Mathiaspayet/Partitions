package fr.partitions.lecteur.pdf

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.noyau.Contrats
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.math.abs
import kotlin.math.ceil

/**
 * Le contrat MoteurPdf, vérifié sur le moteur des tests (MoteurPdfImages). Le vrai rendu PDFium
 * (MoteurPdfAndroid) est comparé aux mêmes PNG sur l'émulateur : androidTest/RenduPdfReelTest.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MoteurPdfTest {
    @get:Rule
    val temporaire = TemporaryFolder()

    private val moteur = MoteurPdfImages()

    @Test
    fun `pages et tailles du repere des PDF d'essai`() = runBlocking {
        moteur.ouvrir(Contrats.fichier("pdf/partie-essai.pdf")).use { doc ->
            assertEquals(3, doc.nombrePages)
            val t = doc.taille(0)
            assertEquals(595.0, t.largeur, 1.0)
            assertEquals(842.0, t.hauteur, 1.0)
        }
        moteur.ouvrir(Contrats.fichier("pdf/tailles-mixtes.pdf")).use { doc -> assertEquals(4, doc.nombrePages) }
        moteur.ouvrir(Contrats.fichier("pdf/reperes.pdf")).use { doc -> assertEquals(6, doc.nombrePages) }
    }

    @Test
    fun `le rendu a 100 ppp correspond au PNG de reference`() = runBlocking {
        moteur.ouvrir(Contrats.fichier("pdf/partie-essai.pdf")).use { doc ->
            val t = doc.taille(0)
            val reference = BitmapFactory.decodeFile(Contrats.fichier("pdf/rendus/partie-essai-p0.png").absolutePath)
            assertEquals(ceil(t.largeur * 100 / 72).toInt(), reference.width)
            val cible = Bitmap.createBitmap(reference.width, reference.height, Bitmap.Config.ARGB_8888)
            doc.rendre(0, cible, Matrix().apply { setScale(100f / 72f, 100f / 72f) })
            assertTrue("rendu trop différent de la référence", proportionDifferente(cible, reference) < 0.02)
        }
    }

    @Test
    fun `un fichier absent ou abime donne une erreur claire`() = runBlocking {
        val abime = temporaire.newFile("abime.pdf").apply { writeText("ceci n'est pas un PDF") }
        for (fichier in listOf(File(temporaire.root, "absent.pdf"), abime)) {
            for (m in listOf<MoteurPdf>(moteur, MoteurPdfAndroid())) {
                try {
                    m.ouvrir(fichier).close()
                    fail("$fichier aurait dû être refusé par $m")
                } catch (e: PdfIllisible) {
                    assertEquals(PdfIllisible.TEXTE, e.message)
                } catch (e: Throwable) {
                    // Sous Robolectric, PdfRenderer n'a pas de rendu natif : seul le fichier absent compte.
                    if (m is MoteurPdfAndroid && fichier == abime) continue
                    throw e
                }
            }
        }
    }

    companion object {
        /** Proportion de pixels qui diffèrent de plus de 32 niveaux (§12.12). */
        fun proportionDifferente(a: Bitmap, b: Bitmap): Double {
            require(a.width == b.width && a.height == b.height)
            val pa = IntArray(a.width * a.height).also { a.getPixels(it, 0, a.width, 0, 0, a.width, a.height) }
            val pb = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
            var differents = 0
            for (i in pa.indices) {
                val x = pa[i]
                val y = pb[i]
                val ecart = maxOf(
                    abs(Color.red(x) - Color.red(y)),
                    abs(Color.green(x) - Color.green(y)),
                    abs(Color.blue(x) - Color.blue(y)),
                )
                if (ecart > 32) differents++
            }
            return differents.toDouble() / pa.size
        }
    }
}
