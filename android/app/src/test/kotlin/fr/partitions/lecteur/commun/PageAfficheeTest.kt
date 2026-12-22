package fr.partitions.lecteur.commun

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.double
import fr.partitions.noyau.estNul
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.PageAPlacer
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import kotlinx.serialization.json.JsonElement
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode

/**
 * PageAffichee, le contrat lecteur ↔ calque d'annotations, contre contrats/geometrie_page.json
 * (« point_touche ») : point touché → repère, repère → écran, et la matrice Android équivalente.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PageAfficheeTest {
    private val contrat = Contrats.lire("geometrie_page.json")

    private fun doubles(e: JsonElement?): List<Double>? = if (e.estNul) null else e.arr.map { it.double!! }
    private fun boite(e: JsonElement?): Boite? = doubles(e)?.let { Boite.de(it) }

    @Test
    fun `point touche, repere et matrice suivent le contrat`() {
        val cas = contrat["point_touche"].arr
        assertEquals(5, cas.size)
        for (c in cas) {
            val nom = c.obj["nom"].str!!
            val e = c.obj["entree"].obj
            val a = c.obj["attendu"].obj
            val pdf = e["pdf"].obj
            val reglages = e["reglages"].obj
            val visible = Geometrie.boiteVisible(boite(pdf["mediabox"])!!, boite(pdf["cropbox"]))
            val taille = Geometrie.tailleRepere(visible, pdf["rotate"].int)
            val rotation = reglages["rotation"].int ?: 0
            val ecran = e["ecran"].arr.let { Taille(it[0].double!!, it[1].double!!) }
            val placements = Geometrie.mettreEnPage(listOf(PageAPlacer(taille, rotation, doubles(reglages["rognage"]), doubles(reglages["rognage_auto"]))), ecran)
            val morceau = Geometrie.dessin(listOf(ElementEcran(0, 0, "entiere")), placements, ecran).morceaux.single()
            val page = PageAffichee("partie", 0, 0, taille, rotation, morceau)

            val toucher = e["toucher"].arr.map { it.double!! }
            val repere = page.versRepere(toucher[0].toFloat(), toucher[1].toFloat())
            val attendu = a["repere"].arr.map { it.double!! }
            assertEquals("$nom (u)", attendu[0], repere.x, 1e-5)
            assertEquals("$nom (v)", attendu[1], repere.y, 1e-5)

            // Retour à l'écran, par le calcul et par la matrice Android.
            val retour = page.versEcran(Point(attendu[0], attendu[1]))
            assertEquals("$nom (x)", toucher[0], retour.x, 1e-3)
            assertEquals("$nom (y)", toucher[1], retour.y, 1e-3)
            val pts = floatArrayOf(attendu[0].toFloat(), attendu[1].toFloat())
            page.matricePageVersEcran().mapPoints(pts)
            assertEquals("$nom (matrice x)", toucher[0], pts[0].toDouble(), 1e-2)
            assertEquals("$nom (matrice y)", toucher[1], pts[1].toDouble(), 1e-2)
            val inverse = floatArrayOf(toucher[0].toFloat(), toucher[1].toFloat())
            page.matriceEcranVersPage().mapPoints(inverse)
            assertEquals("$nom (inverse u)", attendu[0], inverse[0].toDouble(), 1e-4)
            assertEquals("$nom (inverse v)", attendu[1], inverse[1].toDouble(), 1e-4)

            // Le rectangle visible est la découpe du noyau.
            val r = page.rectangleEcran
            assertEquals(morceau.decoupe.x0.toFloat(), r.left, 1e-3f)
            assertEquals(morceau.decoupe.y1.toFloat(), r.bottom, 1e-3f)
        }
    }
}
