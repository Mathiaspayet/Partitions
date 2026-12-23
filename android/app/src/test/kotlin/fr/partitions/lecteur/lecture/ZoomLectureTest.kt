package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.commun.DroitEcrire
import fr.partitions.lecteur.commun.SuiviPince
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.PageAPlacer
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** Les règles de l'agrandissement (§12.5), sans écran : bornes, page tournée, crans, pince. */
class ZoomLectureTest {
    // Un téléphone tenu droit : la page prend la largeur, avec du blanc au-dessus et au-dessous.
    private val ecran = Boite(0.0, 0.0, 540.0, 1170.0)
    private val page = Boite(0.0, 200.0, 540.0, 964.0)

    private fun Zoom.bord(contenu: Boite = page) =
        Boite(contenu.x0 * facteur + tx, contenu.y0 * facteur + ty, contenu.x1 * facteur + tx, contenu.y1 * facteur + ty)

    @Test
    fun `le point de la page qui est sous les doigts y reste`() {
        val z = Zoom.ENTIER.deplacer(2.0, 300.0, 500.0)
        assertEquals(300.0, 300.0 * z.facteur + z.tx, 1e-9)
        assertEquals(500.0, 500.0 * z.facteur + z.ty, 1e-9)
        // Les doigts se déplacent en même temps : le point les suit.
        val suite = z.deplacer(1.5, 260.0, 520.0, dx = -40.0, dy = 20.0)
        assertEquals(3.0, suite.facteur, 1e-9)
        assertEquals(260.0, 300.0 * suite.facteur + suite.tx, 1e-9)
        assertEquals(520.0, 500.0 * suite.facteur + suite.ty, 1e-9)
    }

    @Test
    fun `de 1 a 4 fois, jamais sous la page entiere`() {
        assertEquals(4.0, Zoom.ENTIER.deplacer(9.0, 100.0, 300.0).facteur, 0.0)
        assertSame(Zoom.ENTIER, Zoom.ENTIER.deplacer(0.3, 100.0, 300.0))
        assertSame("tout petit agrandissement : exactement la page entière", Zoom.ENTIER, Zoom(1.049, -3.0, -7.0).fini())
        assertEquals(1.06, Zoom(1.06, -3.0, -7.0).fini().facteur, 0.0)
    }

    @Test
    fun `on ne sort jamais du papier`() {
        val grand = Zoom.ENTIER.deplacer(3.0, 270.0, 580.0)
        for ((dx, dy) in listOf(9_000.0 to 9_000.0, -9_000.0 to -9_000.0, 9_000.0 to -9_000.0)) {
            val b = grand.deplacer(1.0, 0.0, 0.0, dx, dy).borner(page, ecran).bord()
            assertTrue("$b", b.x0 <= 1e-9 && b.x1 >= 540 - 1e-9 && b.y0 <= 1e-9 && b.y1 >= 1170 - 1e-9)
        }
        // Peu agrandie, elle ne remplit pas encore la hauteur : elle reste entière à l'écran, autour de sa place.
        val petit = Zoom.ENTIER.deplacer(1.2, 270.0, 200.0).deplacer(1.0, 0.0, 0.0, 0.0, 9_000.0).borner(page, ecran).bord()
        assertEquals(page.y0, petit.y0, 1e-9)
        assertTrue(petit.y1 <= 1170)
    }

    @Test
    fun `la page agrandie peut etre amenee hors des barres`() {
        // 96 px de commandes en haut, 150 px d'outils en bas.
        val entreBarres = ecran.copy(y0 = 96.0, y1 = 1020.0)
        val z = Zoom.ENTIER.deplacer(2.0, 270.0, 580.0)
        assertEquals(96.0, z.deplacer(1.0, 0.0, 0.0, 0.0, 9_000.0).borner(page, entreBarres).bord().y0, 1e-9)
        assertEquals(1020.0, z.deplacer(1.0, 0.0, 0.0, 0.0, -9_000.0).borner(page, entreBarres).bord().y1, 1e-9)
    }

    @Test
    fun `page tournee - meme agrandissement, meme place en largeur, en haut`() {
        val z = Zoom.ENTIER.deplacer(2.5, 400.0, 900.0).borner(page, ecran)
        val apres = z.enHaut(page, ecran)
        assertEquals(z.facteur, apres.facteur, 0.0)
        assertEquals(z.tx, apres.tx, 0.0)
        assertEquals(0.0, apres.bord().y0, 1e-9)
        assertEquals("sous la barre d'annotation", 96.0, z.enHaut(page, ecran.copy(y0 = 96.0)).bord().y0, 1e-9)
        // Une page qui tient en hauteur ne saute pas ; page entière, rien ne change.
        val petit = Zoom.ENTIER.deplacer(1.2, 270.0, 500.0).borner(page, ecran)
        assertEquals(petit, petit.enHaut(page, ecran))
        assertSame(Zoom.ENTIER, Zoom.ENTIER.enHaut(page, ecran))
        // Un lien : sa cible vient en haut (ou aussi haut que le papier le permet).
        assertEquals(0.0, 400.0 * z.facteur + z.enHaut(page, ecran, 400.0).ty, 1e-9)
        assertEquals(1170.0, z.enHaut(page, ecran, 960.0).bord().y1, 1e-9)
    }

    @Test
    fun `les boutons passent de cran en cran`() {
        val vus = ArrayList<Double>()
        var z = Zoom.ENTIER
        while (true) {
            val c = z.cran(plus = true) ?: break
            vus.add(c)
            z = Zoom(c, 0.0, 0.0)
        }
        assertEquals(listOf(1.25, 1.5, 2.0, 2.5, 3.0, 4.0), vus)
        assertEquals("entre deux crans, on rejoint le plus proche de ce côté", 1.5, Zoom(1.7, 0.0, 0.0).cran(plus = false)!!, 0.0)
        assertNull(Zoom.ENTIER.cran(plus = false))
        assertEquals(170, Zoom(1.7, 0.0, 0.0).pourcent)
        assertEquals("de 5 en 5", 150, Zoom(1.512, 0.0, 0.0).pourcent)
    }

    @Test
    fun `le clavier s'ouvre puis se ferme - le milieu de l'ecran y reste`() {
        val z = Zoom.ENTIER.deplacer(2.0, 300.0, 700.0)
        // Moins de hauteur : la page entière est plus petite et ailleurs.
        val court = Boite(0.0, 0.0, 540.0, 700.0)
        val petite = Boite(40.0, 60.0, 500.0, 700.0)
        val apres = z.recadrer(page, ecran, petite, court)
        val milieu = Point((270.0 - z.tx) / 2.0, (585.0 - z.ty) / 2.0)
        val u = (milieu.x - page.x0) / page.largeur
        val v = (milieu.y - page.y0) / page.hauteur
        assertEquals(270.0, (petite.x0 + u * petite.largeur) * 2 + apres.tx, 1e-9)
        assertEquals(350.0, (petite.y0 + v * petite.hauteur) * 2 + apres.ty, 1e-9)
    }

    @Test
    fun `le rectangle de page agrandi reste juste - points, epaisseurs et partie visible`() {
        for (rotation in Geometrie.ROTATIONS) {
            val taille = Taille(595.0, 842.0)
            val e = Taille(540.0, 1170.0)
            val placements = Geometrie.mettreEnPage(listOf(PageAPlacer(taille, rotation)), e)
            val m = Geometrie.dessin(listOf(ElementEcran(0, 0, "entiere")), placements, e).morceaux.single()
            val z = Zoom.ENTIER.deplacer(2.3, 400.0, 300.0)
            val g = m.agrandi(z, ecran)
            assertEquals(m.echelle * 2.3, g.echelle, 1e-9)
            for ((x, y) in listOf(120.0 to 240.0, 500.0 to 700.0)) {
                val repere = Geometrie.ecranVersRepere(Point(x, y), m, rotation)
                val agrandi = Geometrie.ecranVersRepere(Point(x * z.facteur + z.tx, y * z.facteur + z.ty), g, rotation)
                assertEquals("rotation $rotation", repere.x, agrandi.x, 1e-9)
                assertEquals("rotation $rotation", repere.y, agrandi.y, 1e-9)
            }
            assertTrue("rien au-delà de l'écran", g.decoupe.x0 >= 0 && g.decoupe.y0 >= 0 && g.decoupe.x1 <= 540 && g.decoupe.y1 <= 1170)
        }
        val sortie = page.agrandie(Zoom(4.0, 3_000.0, 0.0), ecran)
        assertEquals("sortie de l'écran : vide", 0.0, sortie.largeur, 0.0)
    }

    // --- Reconnaître une pince (densité 1,5 : 32 dp de bord = 48 px, 10 dp = 15 px) ---

    private val suivi = SuiviPince(1.5f)

    private fun poser(id: Long, x: Float, y: Float, temps: Long): Boolean {
        suivi.poser(id, x, y, temps, 540f)
        return suivi.reconnaitre()
    }

    @Test
    fun `deux doigts poses sur la page sont une pince, tout de suite`() {
        assertFalse(poser(0, 200f, 500f, 1_000))
        assertTrue(poser(1, 300f, 600f, 1_060))
        assertNull("le départ", suivi.mouvement())
        suivi.suivre(0, 150f, 450f, 1_080)
        suivi.suivre(1, 350f, 650f, 1_080)
        val m = suivi.mouvement()!!
        assertEquals(2f, m.facteur, 1e-4f)
        assertEquals(250f, m.x, 1e-4f)
        assertEquals(0f, m.dx, 1e-4f)
        assertNull("rien de neuf", suivi.mouvement())
        // Un doigt se lève : l'autre déplace encore la page, sans à-coup.
        assertFalse(suivi.lever(0))
        assertNull(suivi.mouvement())
        suivi.suivre(1, 340f, 620f, 1_100)
        assertEquals(-30f, suivi.mouvement()!!.dy, 1e-4f)
        assertTrue("le dernier doigt de la pince", suivi.lever(1))
        assertFalse(suivi.enCours)
    }

    @Test
    fun `un pouce au bord, ou une main posee depuis longtemps, ne font pas une pince`() {
        assertFalse(poser(0, 12f, 700f, 1_000))
        assertFalse("pouce au bord, avant", poser(1, 300f, 500f, 1_050))
        suivi.oublier()
        assertFalse(poser(0, 300f, 500f, 1_000))
        assertFalse("pouce au bord, après", poser(1, 530f, 700f, 1_050))
        suivi.oublier()
        assertFalse(poser(0, 250f, 800f, 1_000))
        assertFalse("main posée", poser(1, 300f, 500f, 2_000))
        // Il s'écrase et roule de 5 dp avant, puis de 9 dp après que l'autre s'est posé : il tient l'appareil.
        suivi.oublier()
        poser(0, 12f, 700f, 1_000)
        suivi.suivre(0, 18f, 705f, 1_400)
        poser(1, 300f, 500f, 1_450)
        suivi.suivre(0, 27f, 714f, 1_500)
        assertFalse(suivi.reconnaitre())
        // Mais dès qu'il s'en va pour de bon, c'en est une ; et deux autres doigts en font toujours une.
        suivi.suivre(0, 33f, 714f, 1_520)
        assertTrue(suivi.reconnaitre())
        suivi.oublier()
        poser(0, 12f, 700f, 1_000)
        poser(1, 300f, 500f, 3_000)
        assertTrue(poser(2, 400f, 600f, 3_040))
        assertFalse(suivi.dansPince(0))
    }

    @Test
    fun `pendant un trait, les autres doigts ne font que tenir l'appareil`() {
        poser(0, 200f, 500f, 1_000)
        suivi.suivre(0, 260f, 500f, 1_050)
        assertTrue(suivi.trace())
        suivi.tiennent()
        suivi.poser(1, 300f, 700f, 1_100, 540f)
        suivi.suivre(1, 330f, 730f, 1_150)
        assertFalse(suivi.reconnaitre())
    }

    @Test
    fun `une pince posee ne bouge la page qu'apres 6 dp, sans rien perdre du mouvement`() {
        poser(0, 200f, 500f, 1_000)
        assertTrue(poser(1, 300f, 500f, 1_040))
        assertNull(suivi.mouvement())
        suivi.suivre(1, 306f, 500f, 1_060)
        assertNull("une main qui s'écrase", suivi.mouvement())
        assertFalse(suivi.enMarche)
        suivi.suivre(1, 320f, 500f, 1_080)
        assertEquals(1.2f, suivi.mouvement()!!.facteur, 1e-4f)
        assertTrue(suivi.enMarche)
        assertEquals("un troisième doigt n'écrit plus", DroitEcrire.RIEN, suivi.poser(2, 400f, 700f, 5_000, 540f))
        suivi.suivre(1, 340f, 500f, 5_020)
        assertEquals("et ne change rien à la pince", 140f / 120f, suivi.mouvement()!!.facteur, 1e-4f)
    }

    @Test
    fun `deux contacts immobiles, puis un doigt - une main posee, on ecrit`() {
        poser(0, 200f, 800f, 1_000)
        poser(1, 300f, 850f, 1_010)
        assertEquals("tout de suite : un trait le dira", DroitEcrire.TRAIT, suivi.poser(2, 250f, 500f, 1_300, 540f))
        assertFalse(suivi.reconnaitre())
        suivi.suivre(2, 270f, 500f, 1_350)
        assertTrue(suivi.peutTracer(2))
        suivi.lever(2)
        assertEquals("le bord, c'est l'autre main", DroitEcrire.TRAIT, suivi.poser(2, 530f, 500f, 3_000, 540f))
        suivi.lever(2)
        assertEquals(DroitEcrire.TOUT, suivi.poser(2, 250f, 500f, 3_000, 540f))
        assertFalse(suivi.enCours)
    }

    @Test
    fun `qui trace - pas le pouce qui roule, et on attend de voir quand deux doigts partent ensemble`() {
        poser(0, 12f, 700f, 1_000)
        poser(1, 530f, 500f, 1_040)
        suivi.suivre(1, 512f, 500f, 1_080)
        suivi.suivre(0, 20f, 700f, 1_080)
        assertFalse(suivi.reconnaitre())
        assertFalse("le pouce", suivi.peutTracer(0))
        assertFalse("l'autre doigt, pas encore", suivi.peutTracer(1))
        suivi.suivre(1, 490f, 500f, 1_100)
        assertTrue("il est parti loin, le pouce non", suivi.peutTracer(1))
        suivi.suivre(0, 30f, 700f, 1_120)
        assertTrue("partis tous les deux : une pince", suivi.reconnaitre())
    }
}
