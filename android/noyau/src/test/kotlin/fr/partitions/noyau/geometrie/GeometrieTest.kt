package fr.partitions.noyau.geometrie

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.assertProche
import fr.partitions.noyau.bool
import fr.partitions.noyau.double
import fr.partitions.noyau.estNul
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import fr.partitions.noyau.versJson
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** Rejoue contrats/geometrie_page.json et la partie « calcul » de contrats/reperes.json. */
class GeometrieTest {
    private val contrat = Contrats.lire("geometrie_page.json")
    private val tolerance = contrat["tolerance"].double!!

    companion object {
        fun boite(e: JsonElement?): Boite? = if (e.estNul) null else Boite.de(e.arr.map { it.double!! })
        fun point(e: JsonElement?): Point = e.arr.let { Point(it[0].double!!, it[1].double!!) }
        fun taille(e: JsonElement?): Taille = e.arr.let { Taille(it[0].double!!, it[1].double!!) }
        fun doubles(e: JsonElement?): List<Double>? = if (e.estNul) null else e.arr.map { it.double!! }

        fun page(o: JsonObject) = PageAPlacer(taille(o["taille"]), o["rotation"].int ?: 0, doubles(o["rognage"]), doubles(o["rognage_auto"]))

        fun json(p: Placement) = versJson(
            mapOf(
                "boite" to p.boite.liste(), "boite_lecture" to p.boiteLecture.liste(), "echelle" to p.echelle,
                "x" to p.x, "y" to p.y, "largeur" to p.largeur, "hauteur" to p.hauteur,
                "page_x" to p.pageX, "page_y" to p.pageY, "page_largeur" to p.pageLargeur, "page_hauteur" to p.pageHauteur,
                "matrice" to p.matrice,
            ),
        )

        fun json(d: Dessin) = versJson(
            mapOf(
                "separation" to d.separation,
                "morceaux" to d.morceaux.map {
                    mapOf(
                        "position" to it.position, "page" to it.page, "place" to it.place, "page_x" to it.pageX, "page_y" to it.pageY,
                        "page_largeur" to it.pageLargeur, "page_hauteur" to it.pageHauteur, "echelle" to it.echelle,
                        "matrice" to it.matrice, "decoupe" to it.decoupe.liste(),
                    )
                },
            ),
        )

        fun mettreEnPage(entree: JsonObject) = Geometrie.mettreEnPage(
            entree["pages"].arr.map { page(it.obj) },
            taille(entree["ecran"]),
            entree["disposition"].str ?: "une_page",
            entree["rognage_independant"].bool ?: false,
        )
    }

    @Test
    fun rotationPdf() {
        for (c in contrat["rotation_pdf"].arr) {
            assertEquals(c.toString(), c.obj["attendu"].int, Geometrie.rotationPdf(c.obj["entree"].int))
        }
    }

    @Test
    fun boiteVisible() {
        for (c in contrat["boite_visible"].arr) {
            val e = c.obj["entree"].obj
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(Geometrie.boiteVisible(boite(e["mediabox"])!!, boite(e["cropbox"])).liste()), tolerance)
        }
    }

    @Test
    fun repereAllerEtRetour() {
        for (c in contrat["repere"].arr) {
            val e = c.obj["entree"].obj
            val a = c.obj["attendu"].obj
            val b = boite(e["boite"])!!
            val t = Geometrie.tailleRepere(b, e["rotate"].int)
            assertProche(c.obj["nom"].str!!, a["taille"], versJson(listOf(t.largeur, t.hauteur)), tolerance)
            val p = Geometrie.pdfVersRepere(point(e["point_pdf"]), b, e["rotate"].int)
            assertProche(c.obj["nom"].str!!, a["point"], versJson(listOf(p.x, p.y)), tolerance)
            val retour = Geometrie.repereVersPdf(point(a["point"]), b, e["rotate"].int)
            assertProche(c.obj["nom"].str!!, e["point_pdf"], versJson(listOf(retour.x, retour.y)), 1e-6)
        }
    }

    @Test
    fun repereDeLecture() {
        for (c in contrat["lecture"].arr) {
            val e = c.obj["entree"].obj
            val a = c.obj["attendu"].obj
            val rotation = e["rotation"].int!!
            if ("erreur" in a) {
                try {
                    Geometrie.versLecture(Point(0.2, 0.1), rotation)
                    fail("rotation interdite acceptée")
                } catch (_: IllegalArgumentException) {
                }
                continue
            }
            if ("point" in e) {
                val p = Geometrie.versLecture(point(e["point"]), rotation)
                assertProche(c.obj["nom"].str!!, a["point"], versJson(listOf(p.x, p.y)), tolerance)
                val retour = Geometrie.depuisLecture(point(a["point"]), rotation)
                assertProche(c.obj["nom"].str!!, e["point"], versJson(listOf(retour.x, retour.y)), tolerance)
            } else {
                assertProche(c.obj["nom"].str!!, a["boite"], versJson(Geometrie.boiteVersLecture(boite(e["boite"])!!, rotation).liste()), tolerance)
                assertProche(c.obj["nom"].str!!, e["boite"], versJson(Geometrie.boiteDepuisLecture(boite(a["boite"])!!, rotation).liste()), tolerance)
            }
        }
    }

    @Test
    fun reglagesDUnePage() {
        for (c in contrat["reglages"].arr) {
            val e = c.obj["entree"].obj
            val a = c.obj["attendu"].obj
            assertProche(c.obj["nom"].str!!, a["boite"], versJson(Geometrie.boitePage(doubles(e["rognage"]), doubles(e["rognage_auto"])).liste()), tolerance)
            assertProche(c.obj["nom"].str!!, a["coupure"], versJson(Geometrie.coupurePage(e["coupure"].double, e["coupure_auto"].double)), tolerance)
        }
    }

    @Test
    fun miseEnPage() {
        val cas = contrat["mise_en_page"].arr
        check(cas.size >= 10)
        for (c in cas) {
            val obtenu = mettreEnPage(c.obj["entree"].obj)
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(obtenu.map { json(it) }), tolerance)
        }
    }

    @Test
    fun dessin() {
        for (c in contrat["dessin"].arr) {
            val e = c.obj["entree"].obj
            val placements = mettreEnPage(e)
            val navigation = e["ecran_navigation"].arr.map {
                val o = it.obj
                ElementEcran(o["position"].int!!, o["page"].int!!, o["place"].str!!, o["y"].double)
            }
            val coupures = e["coupures"].arr.mapIndexed { i, v -> i to v.double!! }.toMap()
            val obtenu = Geometrie.dessin(navigation, placements, taille(e["ecran"]), coupures)
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], json(obtenu), tolerance)
        }
    }

    @Test
    fun pointTouche() {
        for (c in contrat["point_touche"].arr) {
            val e = c.obj["entree"].obj
            val a = c.obj["attendu"].obj
            val pdf = e["pdf"].obj
            val reglages = e["reglages"].obj
            val visible = Geometrie.boiteVisible(boite(pdf["mediabox"])!!, boite(pdf["cropbox"]))
            val t = Geometrie.tailleRepere(visible, pdf["rotate"].int)
            val rotation = reglages["rotation"].int ?: 0
            val placement = Geometrie.mettreEnPage(listOf(PageAPlacer(t, rotation, doubles(reglages["rognage"]), doubles(reglages["rognage_auto"]))), taille(e["ecran"])).single()
            val p = Geometrie.ecranVersRepere(point(e["toucher"]), placement, rotation)
            assertProche(c.obj["nom"].str!!, a["repere"], versJson(listOf(p.x, p.y)), tolerance)
            assertEquals(c.obj["nom"].str, a["dans_boite"].bool, Geometrie.dansBoite(p, placement.boite))
            val surPdf = Geometrie.repereVersPdf(p, visible, pdf["rotate"].int)
            assertProche(c.obj["nom"].str!!, a["pdf"], versJson(listOf(surPdf.x, surPdf.y)), tolerance)
            val retour = Geometrie.repereVersEcran(point(a["repere"]), placement, rotation)
            assertProche(c.obj["nom"].str!!, e["toucher"], versJson(listOf(retour.x, retour.y)), 1e-5)
        }
    }

    @Test
    fun taillesDesAnnotations() {
        for (c in contrat["tailles"].arr) {
            val e = c.obj["entree"].obj
            val t = taille(e["taille_page"])
            val echelle = e["echelle"].double!!
            val obtenu: Any = when (e["type"].str) {
                "trait" -> Geometrie.largeurTrait(e["epaisseur"].double!!, e["pression"].double, t.largeur, echelle)
                "lien" -> e["donnees"].obj.let { Geometrie.rectangleLien(it["x"].double!!, it["y"].double!!, it["largeur"].double!!, it["hauteur"].double!!, t, echelle) }
                else -> Geometrie.tailleAnnotation(e["taille"].double!!, t.largeur, echelle)
            }
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(obtenu), tolerance)
        }
    }

    @Test
    fun matriceEtPagePlaceeConcordent() {
        for (rotation in Geometrie.ROTATIONS) {
            val page = PageAPlacer(Taille(600.0, 800.0), rotation, null, listOf(0.1, 0.05, 0.9, 0.95))
            val p = Geometrie.mettreEnPage(listOf(page), Taille(1000.0, 700.0)).single()
            for ((u, v) in listOf(0.0 to 0.0, 0.3 to 0.7, 1.0 to 1.0, 0.25 to 0.5)) {
                val attendu = Geometrie.repereVersEcran(Point(u, v), p, rotation)
                val m = p.matrice
                val xPts = u * 600.0
                val yPts = v * 800.0
                val x = m[0] * xPts + m[2] * yPts + m[4]
                val y = m[1] * xPts + m[3] * yPts + m[5]
                assertTrue("rotation $rotation", kotlin.math.abs(x - attendu.x) < 1e-6 && kotlin.math.abs(y - attendu.y) < 1e-6)
            }
        }
    }

    @Test
    fun reperesDuVraiPdf() {
        val reperes = Contrats.lire("reperes.json")
        val pages = reperes["pages"].arr
        assertEquals(6, pages.size)
        for (p in pages) {
            val o = p.obj
            val effectif = o["effectif"].obj
            val visible = Geometrie.boiteVisible(boite(effectif["mediabox"])!!, boite(effectif["cropbox"]))
            assertProche(o["nom"].str!!, o["boite_visible"], versJson(visible.liste()), 1e-9)
            val t = Geometrie.tailleRepere(visible, effectif["rotate"].int)
            assertProche(o["nom"].str!!, o["taille_repere"], versJson(listOf(t.largeur, t.hauteur)), 1e-9)
            val carre = boite(o["carre_pdf"])!!
            val a = Geometrie.pdfVersRepere(Point(carre.x0, carre.y0), visible, effectif["rotate"].int)
            val b = Geometrie.pdfVersRepere(Point(carre.x1, carre.y1), visible, effectif["rotate"].int)
            val obtenu = listOf(minOf(a.x, b.x), minOf(a.y, b.y), maxOf(a.x, b.x), maxOf(a.y, b.y))
            assertProche(o["nom"].str!!, o["carre_repere"], versJson(obtenu), 1e-9)
        }
    }
}
