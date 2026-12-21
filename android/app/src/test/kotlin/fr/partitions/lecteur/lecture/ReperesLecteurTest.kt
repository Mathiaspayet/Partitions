package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.double
import fr.partitions.noyau.int
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.ReglagePage
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.obj
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.math.abs

/**
 * contrats/reperes.json par le chemin du lecteur (sous Robolectric, avec les rendus de référence) :
 * MiseEnPage découpe la page en images, la file les rend, et le carré noir de chaque page de
 * reperes.pdf tombe à l'écran là où PageAffichee (le contrat du calque d'annotations) l'attend,
 * pour chaque rotation choisie dans l'appli. Le même contrôle tourne sur un vrai Android
 * (androidTest RenduLecteurReelTest).
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ReperesLecteurTest {
    @Test
    fun `le carre de chaque page tombe ou l'attend le calque, pour chaque rotation`() = runBlocking {
        val contrat = Contrats.lire("reperes.json")
        val tolerancePixels = contrat["tolerance_pixels"].double!!
        val fichier = File(Contrats.dossier, "pdf/reperes.pdf")
        val portee = CoroutineScope(SupervisorJob())
        val rendu = RenduPages(MoteurPdfImages(), portee, RenduPages.limite(1280, 800))
        val tailles = rendu.tailles(fichier)
        val ecran = Taille(1280.0, 800.0)
        val ecarts = mutableListOf<String>()
        var verifies = 0
        for (p in contrat["pages"].arr) {
            val page = p.obj["index"].int!!
            val carre = p.obj["carre_repere"].arr.map { it.double!! }
            for (rotation in listOf(0, 90, 180, 270)) {
                val partie = PartieLue(
                    uuid = "reperes", oeuvre = null, titre = "Repères", libelle = "", fichier = fichier,
                    reglages = List(tailles.size) { ReglagePage(rotation = rotation) },
                    ordreLecture = listOf(page),
                )
                val mise = MiseEnPage(partie, tailles, ecran, "une_page")
                val morceau = mise.dessin(Navigation.ecran(ContextePartie(mise.positions, ModePage(), null), EtatLecture(0))).morceaux.single()
                val image = Bitmap.createBitmap(1280, 800, Bitmap.Config.ARGB_8888)
                val toile = Canvas(image)
                toile.drawColor(Color.WHITE)
                val d = morceau.decoupe
                toile.clipRect(d.x0.toFloat(), d.y0.toFloat(), d.x1.toFloat(), d.y1.toFloat())
                for (t in mise.tuiles(morceau)) {
                    val img = rendu.planifier(listOf(t.tuile to Priorite.VISIBLE)).getValue(t.tuile).await()
                    toile.drawBitmap(img, t.gauche.toFloat(), t.haut.toFloat(), null)
                }
                val trouve = boiteSombre(image)
                val affichee = mise.pageAffichee(morceau)
                val coins = listOf(
                    affichee.versEcran(Point(carre[0], carre[1])),
                    affichee.versEcran(Point(carre[2], carre[1])),
                    affichee.versEcran(Point(carre[0], carre[3])),
                    affichee.versEcran(Point(carre[2], carre[3])),
                )
                val voulu = listOf(coins.minOf { it.x }, coins.minOf { it.y }, coins.maxOf { it.x }, coins.maxOf { it.y })
                // La tolérance du contrat (pixels à 100 ppp) ramenée à l'écran, plus l'arrondi au pixel.
                val tolerance = tolerancePixels * affichee.echelle * 72 / 100 + 1.0
                if (voulu.zip(trouve).any { (a, b) -> abs(a - b) > tolerance }) {
                    ecarts += "page $page, rotation $rotation : attendu $voulu, trouvé $trouve"
                }
                if (page == 1 && rotation == 90) println("Repères, page 1 tournée de 90° : attendu $voulu, trouvé $trouve")
                verifies++
            }
        }
        portee.cancel()
        assertTrue(ecarts.joinToString("\n"), ecarts.isEmpty())
        assertTrue("6 pages × 4 rotations", verifies == 24)
    }

    /** Boîte [x0, y0, x1, y1[ des pixels plus sombres que 50 % de gris. */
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
                val c = pixels[y * l + x]
                if ((Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000 < 128) {
                    if (x < x0) x0 = x
                    if (x > x1) x1 = x
                    if (y < y0) y0 = y
                    if (y > y1) y1 = y
                }
            }
        }
        assertTrue("aucun pixel sombre", x1 >= 0)
        return listOf(x0.toDouble(), y0.toDouble(), (x1 + 1).toDouble(), (y1 + 1).toDouble())
    }
}
