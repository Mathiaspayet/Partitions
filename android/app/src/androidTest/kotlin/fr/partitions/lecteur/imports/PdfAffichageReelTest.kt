package fr.partitions.lecteur.imports

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.partitions.lecteur.pdf.MoteurPdfAndroid
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File

/**
 * Le PDF d'affichage d'une photo reçue (§12.11, §12.14), ouvert par le vrai PdfRenderer (PDFium) de la
 * tablette : une page, à la bonne taille, tournée comme le dit l'EXIF.
 */
@RunWith(AndroidJUnit4::class)
class PdfAffichageReelTest {
    private val cible = InstrumentationRegistry.getInstrumentation().targetContext

    /** Une photo 160 x 100 : fond blanc, carré rouge en haut à gauche. */
    private fun photo(): Bitmap = Bitmap.createBitmap(160, 100, Bitmap.Config.ARGB_8888).apply {
        val c = Canvas(this)
        c.drawColor(Color.WHITE)
        c.drawRect(0f, 0f, 40f, 25f, Paint().apply { color = Color.RED })
    }

    private fun rouge(p: Int) = Color.red(p) > 180 && Color.green(p) < 90 && Color.blue(p) < 90

    @Test
    fun une_photo_tournee_par_l_exif_s_affiche_debout() = runBlocking {
        val jpeg = ByteArrayOutputStream().also { photo().compress(Bitmap.CompressFormat.JPEG, 92, it) }.toByteArray()
        val sortie = File(cible.cacheDir, "photo-affichage.pdf").apply { delete() }
        // Orientation EXIF 6 : la photo doit être tournée de 90° dans le sens des aiguilles d'une montre.
        PdfAffichage.depuisJpeg(jpeg, sortie, rotation = 90)

        MoteurPdfAndroid().ouvrir(sortie).use { doc ->
            assertEquals(1, doc.nombrePages)
            val t = doc.taille(0)
            // 160 x 100 pixels à 96 ppp = 120 x 75 points, tournés : 75 de large, 120 de haut.
            assertEquals(75.0, t.largeur, 0.5)
            assertEquals(120.0, t.hauteur, 0.5)
            val image = Bitmap.createBitmap(150, 240, Bitmap.Config.ARGB_8888)
            doc.rendre(0, image, Matrix().apply { setScale(2f, 2f) })
            // Le carré rouge, en haut à gauche de la photo, est maintenant en haut à droite.
            assertTrue("rouge en haut à droite", rouge(image.getPixel(140, 10)))
            assertTrue("blanc en haut à gauche", !rouge(image.getPixel(10, 10)))
            assertTrue("blanc en bas", !rouge(image.getPixel(75, 220)))
        }
    }

    @Test
    fun le_decodeur_de_la_tablette_lit_un_png() {
        val png = File(cible.cacheDir, "dessin.png")
        png.outputStream().use { photo().compress(Bitmap.CompressFormat.PNG, 100, it) }
        val image = DecodeurImageAndroid.decoder(png, TypeRecu.PNG)
        assertNotNull(image)
        assertEquals(160, image!!.width)
        assertEquals(100, image.height)
    }
}
