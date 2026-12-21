package fr.partitions.lecteur.pdf

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs
import kotlin.math.ceil

/**
 * Le vrai rendu PDFium (MoteurPdfAndroid) des PDF de contrats/pdf, comparé aux PNG de référence de
 * pypdfium2 (§12.12) : moins de 2 % de pixels vraiment différents (voir proportionDifferente).
 * Les fichiers de contrats/pdf sont dans les assets de l'APK de test (build.gradle.kts).
 */
@RunWith(AndroidJUnit4::class)
class RenduPdfReelTest {
    private val assets = InstrumentationRegistry.getInstrumentation().context.assets
    private val cible: Context = InstrumentationRegistry.getInstrumentation().targetContext

    private fun copier(nom: String): File =
        File(cible.cacheDir, nom).also { f -> assets.open(nom).use { e -> f.outputStream().use { e.copyTo(it) } } }

    @Test
    fun chaque_page_ressemble_a_sa_reference() = runBlocking {
        val index = JSONObject(assets.open("rendus/index.json").bufferedReader().readText())
        val ppp = index.getDouble("ppp")
        val rendus = index.getJSONArray("rendus")
        val moteur = MoteurPdfAndroid()
        val ecarts = mutableListOf<String>()
        for (i in 0 until rendus.length()) {
            val r = rendus.getJSONObject(i)
            val reference = assets.open("rendus/" + r.getString("png")).use { BitmapFactory.decodeStream(it) }
            moteur.ouvrir(copier(r.getString("pdf"))).use { doc ->
                val t = doc.taille(r.getInt("page"))
                assertEquals("largeur de ${r.getString("png")}", r.getInt("largeur"), ceil(t.largeur * ppp / 72 - 1e-6).toInt())
                assertEquals("hauteur de ${r.getString("png")}", r.getInt("hauteur"), ceil(t.hauteur * ppp / 72 - 1e-6).toInt())
                val image = Bitmap.createBitmap(reference.width, reference.height, Bitmap.Config.ARGB_8888)
                val echelle = (ppp / 72).toFloat()
                doc.rendre(r.getInt("page"), image, Matrix().apply { setScale(echelle, echelle) })
                val part = proportionDifferente(image, reference)
                if (part > 0.02) ecarts += "${r.getString("png")} : ${"%.1f".format(part * 100)} % de pixels différents"
            }
        }
        assertTrue(ecarts.joinToString("\n"), ecarts.isEmpty())
    }

    @Test
    fun un_fichier_abime_donne_une_erreur_claire() = runBlocking {
        val abime = File(cible.cacheDir, "abime.pdf").apply { writeText("ceci n'est pas un PDF") }
        try {
            MoteurPdfAndroid().ouvrir(abime).close()
            fail("un PDF abîmé doit être refusé")
        } catch (e: PdfIllisible) {
            assertEquals(PdfIllisible.TEXTE, e.message)
        }
    }

    /**
     * Part des pixels vraiment différents. Le PDFium d'Android et celui de pypdfium2 ne lissent pas les
     * bords (traits de portée, lettres) exactement pareil : un pixel n'est compté que si AUCUN pixel de
     * l'autre image, dans un carré de 3 × 3 autour de lui, n'en est proche (écart de plus de 48 niveaux
     * sur un canal), et cela dans les deux sens. Un décalage d'un pixel ou un lissage différent passe ;
     * une page mal tournée, mal rognée ou à la mauvaise échelle donne des dizaines de pour cent.
     */
    private fun proportionDifferente(a: Bitmap, b: Bitmap): Double {
        val pa = IntArray(a.width * a.height).also { a.getPixels(it, 0, a.width, 0, 0, a.width, a.height) }
        val pb = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
        val n = sansVoisinProche(pa, pb, a.width, a.height) + sansVoisinProche(pb, pa, a.width, a.height)
        return n.toDouble() / (2 * pa.size)
    }

    private fun sansVoisinProche(source: IntArray, autre: IntArray, largeur: Int, hauteur: Int): Int {
        var n = 0
        for (y in 0 until hauteur) {
            for (x in 0 until largeur) {
                val p = source[y * largeur + x]
                var proche = false
                for (dy in -1..1) {
                    val yy = y + dy
                    if (yy < 0 || yy >= hauteur) continue
                    for (dx in -1..1) {
                        val xx = x + dx
                        if (xx < 0 || xx >= largeur) continue
                        if (ecart(p, autre[yy * largeur + xx]) <= 48) { proche = true; break }
                    }
                    if (proche) break
                }
                if (!proche) n++
            }
        }
        return n
    }

    private fun ecart(x: Int, y: Int): Int =
        maxOf(abs(Color.red(x) - Color.red(y)), abs(Color.green(x) - Color.green(y)), abs(Color.blue(x) - Color.blue(y)))
}
