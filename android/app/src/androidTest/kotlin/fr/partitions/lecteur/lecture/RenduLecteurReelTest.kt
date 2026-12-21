package fr.partitions.lecteur.lecture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.partitions.lecteur.pdf.MoteurPdfAndroid
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.ReglagePage
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs
import kotlin.math.ceil

/**
 * Le rendu du LECTEUR sur un vrai Android (PdfRenderer), par son propre chemin : la file de rendu à
 * un seul fil, le cache, les images découpées par [MiseEnPage] et le contrat [PageAffichee].
 * - chaque page de contrats/pdf ressemble à son rendu de référence (moins de 2 % de pixels
 *   différents, §12.12) ;
 * - sur reperes.pdf (rotations et CropBox du PDF), le carré noir tombe à l'écran exactement là où le
 *   repère des annotations l'attend, pour chaque rotation choisie dans l'appli (0, 90, 180, 270°).
 *
 * La vérité attendue est la boîte du carré dans le PNG de référence (pypdfium2) : c'est la définition
 * de `carre_repere` dans contrats/reperes.json (pixels plus sombres que 50 % de gris).
 */
@RunWith(AndroidJUnit4::class)
class RenduLecteurReelTest {
    private val assets = InstrumentationRegistry.getInstrumentation().context.assets
    private val cible: Context = InstrumentationRegistry.getInstrumentation().targetContext

    private fun copier(nom: String): File =
        File(cible.cacheDir, nom).also { f -> assets.open(nom).use { e -> f.outputStream().use { e.copyTo(it) } } }

    private fun reference(png: String): Bitmap = assets.open("rendus/$png").use { BitmapFactory.decodeStream(it) }

    private fun avecRendu(bloc: suspend (RenduPages) -> Unit) = runBlocking {
        val portee = CoroutineScope(SupervisorJob())
        try {
            bloc(RenduPages(MoteurPdfAndroid(), portee, RenduPages.limite(2000, 2000)))
        } finally {
            portee.cancel()
        }
    }

    /** Une image par la file du lecteur (priorité « visible »), comme à l'écran. */
    private suspend fun RenduPages.image(tuile: Tuile): Bitmap = planifier(listOf(tuile to Priorite.VISIBLE)).getValue(tuile).await()

    @Test
    fun chaque_page_rendue_par_le_lecteur_ressemble_a_sa_reference() = avecRendu { rendu ->
        val index = JSONObject(assets.open("rendus/index.json").bufferedReader().readText())
        val ppp = index.getDouble("ppp")
        val rendus = index.getJSONArray("rendus")
        val ecarts = mutableListOf<String>()
        for (i in 0 until rendus.length()) {
            val r = rendus.getJSONObject(i)
            val ref = reference(r.getString("png"))
            val fichier = copier(r.getString("pdf"))
            val t = rendu.tailles(fichier)[r.getInt("page")]
            assertEquals(r.getInt("largeur"), ceil(t.largeur * ppp / 72 - 1e-6).toInt())
            val s = ppp / 72
            val tuile = Tuile.de(fichier, r.getInt("page"), listOf(s, 0.0, 0.0, s, 0.0, 0.0), ref.width, ref.height)
            val part = proportionDifferente(rendu.image(tuile), ref)
            if (part > 0.02) ecarts += "${r.getString("png")} : ${"%.1f".format(part * 100)} % de pixels différents"
            assertTrue("au plus deux PDF ouverts", rendu.documentsOuverts.size <= 2)
        }
        assertTrue(ecarts.joinToString("\n"), ecarts.isEmpty())
    }

    @Test
    fun reperes_le_carre_tombe_ou_l_attend_le_calque_pour_chaque_rotation() = avecRendu { rendu ->
        val fichier = copier("reperes.pdf")
        val tailles = rendu.tailles(fichier)
        val ecran = Taille(1280.0, 800.0)
        val ecarts = mutableListOf<String>()
        for (page in tailles.indices) {
            // Le carré attendu, dans le repère des annotations (0..1), d'après la référence.
            val ref = reference("reperes-p$page.png")
            val (rx0, ry0, rx1, ry1) = boiteSombre(ref)
            val attendu = listOf(rx0 / ref.width, ry0 / ref.height, (rx1 + 1) / ref.width, (ry1 + 1) / ref.height)
            for (rotation in listOf(0, 90, 180, 270)) {
                val partie = PartieLue(
                    uuid = "reperes", oeuvre = null, titre = "Repères", libelle = "", fichier = fichier,
                    reglages = List(tailles.size) { ReglagePage(rotation = rotation) },
                    ordreLecture = listOf(page),
                )
                val mise = MiseEnPage(partie, tailles, ecran, "une_page")
                val elements = Navigation.ecran(ContextePartie(mise.positions, ModePage(), null), EtatLecture(0))
                val morceau = mise.dessin(elements).morceaux.single()
                // L'écran tel que le lecteur le dessine : fond blanc, images à leur place, coupées à la découpe.
                val image = Bitmap.createBitmap(ecran.largeur.toInt(), ecran.hauteur.toInt(), Bitmap.Config.ARGB_8888)
                val toile = Canvas(image)
                toile.drawColor(Color.WHITE)
                val d = morceau.decoupe
                toile.clipRect(d.x0.toFloat(), d.y0.toFloat(), d.x1.toFloat(), d.y1.toFloat())
                for (t in mise.tuiles(morceau)) toile.drawBitmap(rendu.image(t.tuile), t.gauche.toFloat(), t.haut.toFloat(), null)
                val (x0, y0, x1, y1) = boiteSombre(image)
                // Le carré attendu, ramené à l'écran par le contrat du calque d'annotations.
                val affichee = mise.pageAffichee(morceau)
                val coins = listOf(
                    affichee.versEcran(Point(attendu[0], attendu[1])),
                    affichee.versEcran(Point(attendu[2], attendu[1])),
                    affichee.versEcran(Point(attendu[0], attendu[3])),
                    affichee.versEcran(Point(attendu[2], attendu[3])),
                )
                val voulu = listOf(coins.minOf { it.x }, coins.minOf { it.y }, coins.maxOf { it.x }, coins.maxOf { it.y })
                val trouve = listOf(x0, y0, x1 + 1, y1 + 1)
                // 1,5 px de la référence (à 100 ppp), ramenés à l'échelle de l'écran, plus 1 px d'arrondi.
                val tolerance = 1.5 * affichee.echelle * 72 / 100 + 1.0
                if (voulu.zip(trouve).any { (a, b) -> abs(a - b) > tolerance }) {
                    ecarts += "page $page, rotation $rotation : attendu $voulu, trouvé $trouve (tolérance ${"%.1f".format(tolerance)} px)"
                }
                // Et dans l'autre sens : un point touché au centre du carré tombe au centre attendu.
                val centre = affichee.versRepere(((x0 + x1 + 1) / 2).toFloat(), ((y0 + y1 + 1) / 2).toFloat())
                val toleranceRepere = tolerance / (affichee.echelle * minOf(tailles[page].largeur, tailles[page].hauteur))
                if (abs(centre.x - (attendu[0] + attendu[2]) / 2) > toleranceRepere || abs(centre.y - (attendu[1] + attendu[3]) / 2) > toleranceRepere) {
                    ecarts += "page $page, rotation $rotation : centre touché $centre"
                }
            }
        }
        assertTrue(ecarts.joinToString("\n"), ecarts.isEmpty())
    }

    /** Boîte (x0, y0, x1, y1) des pixels plus sombres que 50 % de gris (bornes incluses). */
    private fun boiteSombre(image: Bitmap): List<Double> {
        val l = image.width
        val h = image.height
        val pixels = IntArray(l * h).also { image.getPixels(it, 0, l, 0, 0, l, h) }
        var x0 = l
        var y0 = h
        var x1 = -1
        var y1 = -1
        for (y in 0 until h) {
            for (x in 0 until l) {
                val p = pixels[y * l + x]
                val gris = (Color.red(p) * 299 + Color.green(p) * 587 + Color.blue(p) * 114) / 1000
                if (gris < 128) {
                    if (x < x0) x0 = x
                    if (x > x1) x1 = x
                    if (y < y0) y0 = y
                    if (y > y1) y1 = y
                }
            }
        }
        assertTrue("aucun pixel sombre", x1 >= 0)
        return listOf(x0.toDouble(), y0.toDouble(), x1.toDouble(), y1.toDouble())
    }

    private fun proportionDifferente(a: Bitmap, b: Bitmap): Double {
        val pa = IntArray(a.width * a.height).also { a.getPixels(it, 0, a.width, 0, 0, a.width, a.height) }
        val pb = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
        var n = 0
        for (i in pa.indices) {
            val x = pa[i]
            val y = pb[i]
            if (maxOf(abs(Color.red(x) - Color.red(y)), abs(Color.green(x) - Color.green(y)), abs(Color.blue(x) - Color.blue(y))) > 32) n++
        }
        return n.toDouble() / pa.size
    }
}
