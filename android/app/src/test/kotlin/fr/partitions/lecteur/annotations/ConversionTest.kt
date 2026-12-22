package fr.partitions.lecteur.annotations

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.double
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode

/**
 * Points d'écran ↔ repère des annotations (§5.5) sur les pages de contrats/reperes.json, dans les
 * quatre rotations d'affichage : l'aller-retour est exact, et le repère tombe bien sur le carré noir
 * du rendu réel de la page (images de référence de contrats/pdf/rendus).
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ConversionTest {
    private val reperes = Contrats.lire("reperes.json")
    private val ecran = Taille(900.0, 900.0)

    private fun gris(b: Bitmap, x: Double, y: Double): Int {
        val c = b.getPixel(x.toInt().coerceIn(0, b.width - 1), y.toInt().coerceIn(0, b.height - 1))
        return (Color.red(c) + Color.green(c) + Color.blue(c)) / 3
    }

    @Test
    fun `aller-retour ecran - repere exact, et le repere tombe sur le carre du rendu, dans les 4 rotations`() {
        for (p in reperes["pages"].arr) {
            val index = p.obj["index"].int!!
            val carre = p.obj["carre_repere"].arr.map { it.double!! }
            for (rotation in listOf(0, 90, 180, 270)) {
                val page = EssaiAnnotations.page("partie", "reperes.pdf", index, ecran, rotation)
                val nom = "page $index, rotation $rotation"
                // Aller-retour sur les quatre coins du carré.
                for (u in listOf(carre[0], carre[2])) for (v in listOf(carre[1], carre[3])) {
                    val e = page.versEcran(Point(u, v))
                    val r = Conversion.versRepere(page, e.x.toFloat(), e.y.toFloat())
                    assertEquals("$nom (u)", u, r.x, 1e-4)
                    assertEquals("$nom (v)", v, r.y, 1e-4)
                }
                // Le centre du carré est noir sur le rendu ; un point à côté du carré est blanc.
                val rendu = EssaiAnnotations.rendu("reperes.pdf", page, ecran.largeur.toInt(), ecran.hauteur.toInt())
                val centre = page.versEcran(Point((carre[0] + carre[2]) / 2, (carre[1] + carre[3]) / 2))
                assertTrue("$nom : carré noir au centre ($centre)", gris(rendu, centre.x, centre.y) < 80)
                val uDehors = if (carre[2] < 0.85) carre[2] + 0.08 else carre[0] - 0.08
                val dehors = page.versEcran(Point(uDehors, (carre[1] + carre[3]) / 2))
                assertTrue("$nom : blanc à côté du carré", gris(rendu, dehors.x, dehors.y) > 200)
                rendu.recycle()
            }
        }
    }

    @Test
    fun `un trait saisi est lisse, normalise et garde sa pression`() {
        val page = EssaiAnnotations.page("partie", "partie-essai.pdf", 0, Taille(1000.0, 1400.0))
        val r = page.rectangleEcran
        val points = EssaiAnnotations.trait(r.left + 100, r.top + 200, r.left + 400, r.top + 260) +
            // Un point hors de la page est ramené au bord ; une pression illisible vaut 1.
            listOf(PointEcran(r.right + 50, r.top + 260, Float.NaN))
        val dessin = assertNotNullEtRenvoyer(Conversion.donneesTrait(page, points, "#1F4E79", 0.003, 1.0))
        assertEquals("#1F4E79", dessin["couleur"]!!.jsonPrimitive.content)
        val pts = dessin["points"]!!.jsonArray.map { it.jsonArray.map { v -> v.jsonPrimitive.double } }
        assertTrue(pts.size >= 2)
        for (q in pts) {
            assertTrue("dans la page : $q", q[0] in 0.0..1.0 && q[1] in 0.0..1.0 && q[2] in 0.0..1.0)
            for (v in q) assertEquals("5 décimales au plus", v, Math.round(v * 100_000.0) / 100_000.0, 1e-12)
        }
        val premier = page.versRepere(points.first().x, points.first().y)
        assertEquals(premier.x, pts.first()[0], 2e-3)
        assertEquals(premier.y, pts.first()[1], 2e-3)
        assertEquals(1.0, pts.last()[0], 1e-9)
        assertEquals(1.0, pts.last()[2], 1e-9)
        assertTrue("la pression varie", pts.map { it[2] }.toSet().size > 1)
    }

    @Test
    fun `texte et symbole restent droits quand la page est tournee, le trait suit la page`() {
        val contexte = ApplicationProvider.getApplicationContext<android.content.Context>()
        val peintre = Peintre(contexte.assets, PoliceAnnotations.charger(contexte.assets))
        for (rotation in listOf(0, 90)) {
            val page = EssaiAnnotations.page("partie", "partie-essai.pdf", 0, Taille(1000.0, 1000.0), rotation)
            val image = Bitmap.createBitmap(1000, 1000, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }
            val texte = buildJsonObject { put("x", 0.2); put("y", 0.3); put("texte", "Plus léger encore"); put("taille", 0.04); put("couleur", "#000000") }
            peintre.dessiner(Canvas(image), "texte", texte, page)
            val boite = boiteSombre(image)
            assertNotNull("rotation $rotation : du texte dessiné", boite)
            val (largeur, hauteur) = boite!!
            assertTrue("rotation $rotation : le texte reste horizontal ($largeur × $hauteur)", largeur > 3 * hauteur)

            val image2 = Bitmap.createBitmap(1000, 1000, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }
            val trait = buildJsonObject {
                put("points", JsonArray(listOf(JsonArray(listOf(JsonPrimitive(0.1), JsonPrimitive(0.5), JsonPrimitive(1.0))), JsonArray(listOf(JsonPrimitive(0.9), JsonPrimitive(0.5), JsonPrimitive(1.0))))))
                put("couleur", "#000000"); put("epaisseur", 0.005); put("opacite", 1.0)
            }
            peintre.dessiner(Canvas(image2), "trait", trait, page)
            val (l2, h2) = boiteSombre(image2)!!
            if (rotation == 0) assertTrue("trait horizontal sur la page droite", l2 > 5 * h2) else assertTrue("trait vertical sur la page tournée", h2 > 5 * l2)
            image.recycle()
            image2.recycle()
        }
    }

    private fun boiteSombre(b: Bitmap): Pair<Int, Int>? {
        var x0 = Int.MAX_VALUE
        var y0 = Int.MAX_VALUE
        var x1 = -1
        var y1 = -1
        for (y in 0 until b.height) for (x in 0 until b.width) {
            val c = b.getPixel(x, y)
            if ((Color.red(c) + Color.green(c) + Color.blue(c)) / 3 < 128) {
                if (x < x0) x0 = x
                if (y < y0) y0 = y
                if (x > x1) x1 = x
                if (y > y1) y1 = y
            }
        }
        return if (x1 < 0) null else (x1 - x0 + 1) to (y1 - y0 + 1)
    }

    private fun <T> assertNotNullEtRenvoyer(v: T?): T {
        assertNotNull(v)
        return v!!
    }
}
