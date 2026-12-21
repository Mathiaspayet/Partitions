package fr.partitions.noyau.annotations

import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.modeles.DessinTrait
import fr.partitions.noyau.modeles.JsonApi
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

class EncreTest {
    private val rapport = 297.0 / 210.0 // A4 en portrait

    @Test
    fun `normalisation`() {
        val n = Encre.normaliser(
            listOf(
                PointEncre(-0.1, 0.5, 2.0), PointEncre(0.123456789, 1.2, Double.NaN),
                PointEncre(0.123456789, 1.2, 0.4), PointEncre(Double.NaN, 0.3, 1.0),
            ),
        )
        assertEquals(listOf(PointEncre(0.0, 0.5, 1.0), PointEncre(0.12346, 1.0, 0.4)), n)
    }

    @Test
    fun `un trait droit se reduit a ses extremites`() {
        val points = (0..200).map { PointEncre(0.1 + it * 0.003, 0.2, 0.8) }
        val l = Encre.lisser(points, rapport)
        assertEquals(listOf(PointEncre(0.1, 0.2, 0.8), PointEncre(0.7, 0.2, 0.8)), l)
    }

    @Test
    fun `le lissage garde les extremites et reste pres du trace`() {
        val alea = Random(42)
        val cercle = (0..400).map {
            val a = 2 * PI * it / 400
            PointEncre(0.5 + 0.2 * cos(a) + alea.nextDouble(-0.0002, 0.0002), 0.5 + 0.14 * sin(a), 0.6)
        }
        val l = Encre.lisser(cercle, rapport)
        val propres = Encre.normaliser(cercle)
        assertEquals(propres.first(), l.first())
        assertEquals(propres.last(), l.last())
        assertTrue("moins de points (${l.size})", l.size < cercle.size / 2)
        // Chaque point d'origine reste à moins de 2 millièmes de page du trait lissé.
        for (p in cercle) {
            val d = l.zipWithNext().minOf { (a, b) -> Encre.distanceSegment(Point(p.x, p.y), Point(a.x, a.y), Point(b.x, b.y), rapport) }
            assertTrue("écart $d", d < 0.002)
        }
    }

    @Test
    fun `un point pose reste un point`() {
        assertEquals(listOf(PointEncre(0.3, 0.3, 1.0)), Encre.lisser(listOf(PointEncre(0.3, 0.3)), rapport))
        // Un petit gribouillis sur place garde son début et sa fin.
        val court = Encre.lisser(listOf(PointEncre(0.3, 0.3), PointEncre(0.30001, 0.3), PointEncre(0.30002, 0.3)), rapport)
        assertEquals(listOf(PointEncre(0.3, 0.3), PointEncre(0.30002, 0.3)), court)
    }

    @Test
    fun `donnees d'un trait completes`() {
        val d = Encre.donneesTrait(listOf(PointEncre(0.1, 0.2, 1.0)), "#000000", 0.003)
        assertEquals(JsonPrimitive("#000000"), d["couleur"])
        assertEquals(JsonPrimitive(1.0), d["opacite"])
        assertEquals(listOf(listOf(0.1, 0.2, 1.0)), JsonApi.decodeFromJsonElement(DessinTrait.serializer(), d).points)
    }

    private fun trait(uuid: String, vararg points: Pair<Double, Double>) = AnnotationPlacee(
        uuid, "trait", Encre.donneesTrait(points.map { PointEncre(it.first, it.second) }, "#000000", 0.004),
    )

    private val selection = Selection(rapport)
    private val annotations = listOf(
        trait("t1", 0.1 to 0.1, 0.3 to 0.1),
        trait("t2", 0.6 to 0.6, 0.6 to 0.8),
        AnnotationPlacee("x1", "texte", buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "rit."); put("taille", 0.025) }),
        AnnotationPlacee("s1", "symbole", buildJsonObject { put("x", 0.8); put("y", 0.9); put("symbole", "f"); put("taille", 0.04) }),
        AnnotationPlacee(
            "l1", "lien",
            buildJsonObject { put("x", 0.05); put("y", 0.5); put("largeur", 0.1); put("hauteur", 0.05); put("cible_page", 2) },
        ),
        AnnotationPlacee("?", "video", JsonObject(emptyMap())),
    )

    @Test
    fun `gomme`() {
        // Un passage qui croise le premier trait seulement.
        assertEquals(listOf("t1"), selection.gommer(annotations, listOf(Point(0.2, 0.05), Point(0.2, 0.15)), 0.005))
        // Un trajet long et rapide (deux points éloignés) touche quand même ce qu'il traverse.
        assertEquals(listOf("t2"), selection.gommer(annotations, listOf(Point(0.4, 0.7), Point(0.75, 0.7)), 0.005))
        // Texte, symbole et lien se gomment par leur emprise.
        assertEquals(listOf("x1"), selection.gommer(annotations, listOf(Point(0.52, 0.205)), 0.003))
        assertEquals(listOf("s1"), selection.gommer(annotations, listOf(Point(0.81, 0.9)), 0.003))
        assertEquals(listOf("l1"), selection.gommer(annotations, listOf(Point(0.1, 0.52)), 0.003))
        assertEquals(emptyList<String>(), selection.gommer(annotations, listOf(Point(0.95, 0.05)), 0.01))
        // L'épaisseur du trait compte : 0,004 de large, donc 0,002 de chaque côté.
        assertEquals(listOf("t1"), selection.gommer(annotations, listOf(Point(0.2, 0.1 + 0.0035 / rapport)), 0.002))
    }

    @Test
    fun `selection au lasso et deplacement`() {
        val lasso = listOf(Point(0.0, 0.0), Point(0.7, 0.0), Point(0.7, 0.4), Point(0.0, 0.4))
        assertEquals(listOf("t1", "x1"), selection.selectionner(annotations, lasso))
        assertEquals(emptyList<String>(), selection.selectionner(annotations, lasso.take(2)))
        val choisies = annotations.filter { it.uuid in setOf("t1", "x1") }
        val deplacees = selection.deplacer(choisies, 0.1, 0.05)
        assertEquals(listOf(listOf(0.2, 0.15, 1.0), listOf(0.4, 0.15, 1.0)), JsonApi.decodeFromJsonElement(DessinTrait.serializer(), deplacees.getValue("t1")).points)
        assertEquals(JsonPrimitive(0.6), deplacees.getValue("x1")["x"])
        // On ne sort jamais de la page : le déplacement est réduit.
        val bord = selection.deplacer(choisies, -1.0, 0.0)
        val p = JsonApi.decodeFromJsonElement(DessinTrait.serializer(), bord.getValue("t1")).points
        assertTrue(abs(p[0][0] - 0.002) < 1e-9)
    }

    @Test
    fun `les champs inconnus survivent au deplacement`() {
        val a = AnnotationPlacee("t", "trait", JsonObject(trait("t", 0.1 to 0.1).donnees + ("futur" to JsonPrimitive(3))))
        assertEquals(JsonPrimitive(3), selection.deplacer(listOf(a), 0.01, 0.0).getValue("t")["futur"])
    }
}
