package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.lecteur.pdf.DocumentPdf
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ModePage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.math.abs

/** L'agrandissement dans la session de lecture (§12.5) : ce qui est publié, rendu, gardé et oublié. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class SessionZoomTest {
    private lateinit var essai: ConteneurEssai
    private lateinit var porteeRendu: CoroutineScope
    private lateinit var rendu: RenduPages
    private lateinit var chargement: ChargementLecture

    /** Le plus gros rendu demandé au moteur (octets), et ce qui doit échouer. */
    private var plusGros = 0L
    private var refuser: (Matrix) -> Boolean = { false }

    private val moteur = object : MoteurPdf {
        private val vrai = MoteurPdfImages()
        override suspend fun ouvrir(fichier: File): DocumentPdf {
            val doc = vrai.ouvrir(fichier)
            return object : DocumentPdf by doc {
                override suspend fun rendre(numero: Int, bitmap: Bitmap, matrice: Matrix) {
                    plusGros = maxOf(plusGros, bitmap.width * bitmap.height * 4L)
                    if (refuser(matrice)) throw OutOfMemoryError("essai")
                    doc.rendre(numero, bitmap, matrice)
                }
            }
        }
    }

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
        porteeRendu = CoroutineScope(SupervisorJob())
        rendu = RenduPages(moteur, porteeRendu, RenduPages.limite(LARGEUR, HAUTEUR), RenduPages.nouveauFil(porteeRendu))
        chargement = ChargementLecture(essai.conteneur)
    }

    @After
    fun fermer() {
        porteeRendu.cancel()
        essai.fermer()
    }

    private suspend fun SessionLecture.attendre(condition: (Affichage) -> Boolean): Affichage =
        withTimeout(20_000) { affichage.filterNotNull().first(condition) }

    private suspend fun attendreRendus() = withTimeout(20_000) {
        var avant = -1
        while (rendu.rendusFaits != avant) {
            avant = rendu.rendusFaits
            delay(120)
        }
    }

    private suspend fun ouvrir(portee: CoroutineScope, route: RouteLecture = RouteLecture(partie = RADETZKY_CLARINETTE)): Pair<SessionLecture, Affichage> {
        val session = SessionLecture(rendu, portee)
        session.dimensionner(LARGEUR, HAUTEUR)
        session.ouvrir(chargement.contenu(route).first()!!)
        return session to session.attendre { true }
    }

    private fun SessionLecture.agrandir(f: Double, x: Double = 300.0, y: Double = 500.0) {
        zoomer(f, x, y)
        finirZoom()
    }

    private val Affichage.page get() = pages.first().affichee

    /** Le haut du papier (rognage compris) à l'écran, même s'il en est sorti. */
    private val Affichage.haut get() = page.entiere.decoupe.y0 * zoom.facteur + zoom.ty

    /** Où est à l'écran un point de la page (repère des annotations). */
    private fun Affichage.ou(x: Double, y: Double): Point = page.versEcran(Point(x, y))

    @Test
    fun `sous les doigts, l'image deja prete s'etire - une image nette a la fin du geste`() = runBlocking {
        val (session, avant) = ouvrir(this)
        attendreRendus()
        val faits = rendu.rendusFaits
        val base = avant.pages[0].tuiles.single()
        val doigts = avant.page.versRepere(300f, 500f)
        session.zoomer(1.5, 300.0, 500.0)
        session.zoomer(1.4, 280.0, 520.0, dx = -20.0, dy = 20.0)
        val pendant = session.affichage.value!!
        assertEquals(2.1, pendant.zoom.facteur, 1e-9)
        assertEquals("même écran : ni page comptée, ni place réécrite", avant.numero, pendant.numero)
        assertEquals("aucun rendu pendant le geste", faits, rendu.rendusFaits)
        val etiree = pendant.pages[0].tuiles.single()
        assertSame(base.image, etiree.image)
        assertEquals(2.1f, etiree.echelle, 1e-5f)
        // Le point de la musique qui était sous les doigts y est toujours ; l'échelle des traits suit.
        assertEquals(280.0, pendant.ou(doigts.x, doigts.y).x, 1e-6)
        assertEquals(520.0, pendant.ou(doigts.x, doigts.y).y, 1e-6)
        assertEquals(avant.page.echelle * 2.1, pendant.page.echelle, 1e-9)
        assertEquals("la page entière, pour ce qui s'arrange autour", avant.page.morceau, pendant.page.entiere)

        session.finirZoom()
        val net = session.attendre { it.numero > avant.numero }
        assertEquals(pendant.page, net.page)
        assertTrue(net.redessinee)
        val image = net.pages[0].tuiles.single()
        assertEquals(1f, image.echelle, 0f)
        assertTrue("seulement ce qui se voit", image.image.width <= LARGEUR && image.image.height <= HAUTEUR)
        assertTrue("$plusGros octets", plusGros <= 4L * LARGEUR * HAUTEUR)
        // Pixel pour pixel, ce que donnerait la page rendue à cette taille.
        attendreRendus()
        assertTrue("cache borné", rendu.cache.octets <= rendu.cache.limiteOctets)
        comparer(net)
        session.fermer()
    }

    /** L'image nette = la page rendue d'un coup avec la matrice de l'écran. */
    private suspend fun comparer(a: Affichage) {
        val t = a.pages[0].tuiles.single()
        val m = a.page.morceau.matrice
        val attendue = Bitmap.createBitmap(t.image.width, t.image.height, Bitmap.Config.ARGB_8888)
        val matrice = Matrix().apply {
            setValues(floatArrayOf(m[0].toFloat(), m[2].toFloat(), m[4].toFloat() - t.gauche, m[1].toFloat(), m[3].toFloat(), m[5].toFloat() - t.haut, 0f, 0f, 1f))
        }
        MoteurPdfImages().ouvrir(a.partie!!.fichier!!).use { it.rendre(a.page.page, attendue, matrice) }
        var ecarts = 0
        for (y in 0 until attendue.height step 7) for (x in 0 until attendue.width step 7) {
            if (abs(Color.red(attendue.getPixel(x, y)) - Color.red(t.image.getPixel(x, y))) > 24) ecarts++
        }
        assertEquals("pixels différents", 0, ecarts)
    }

    @Test
    fun `presque rien - on revient exactement a la page entiere`() = runBlocking {
        val (session, avant) = ouvrir(this)
        session.agrandir(1.04)
        val apres = session.attendre { it.numero > avant.numero }
        assertSame(Zoom.ENTIER, apres.zoom)
        assertEquals("rien n'a bougé", avant.pages, apres.pages)
        // Rien fait du tout : pas même un nouvel écran.
        session.finirZoom()
        assertSame(apres, session.affichage.value)
        session.fermer()
    }

    @Test
    fun `page tournee - l'agrandissement et la largeur restent, on arrive en haut, sans attendre`() = runBlocking {
        val (session, _) = ouvrir(this)
        session.agrandir(2.0, 400.0, 900.0)
        val premiere = session.attendre { it.redessinee }
        assertTrue("au milieu de la page", premiere.haut < -10)
        attendreRendus()
        val faits = rendu.rendusFaits
        session.appliquer(Commande.Suivante)
        val seconde = session.affichage.value!!
        assertEquals("déjà prête, nette : publiée pendant l'appel", 1, seconde.position)
        assertEquals(faits, rendu.rendusFaits)
        assertEquals(1f, seconde.pages[0].tuiles.single().echelle, 0f)
        assertEquals(2.0, seconde.zoom.facteur, 0.0)
        assertEquals("même place en largeur", premiere.zoom.tx, seconde.zoom.tx, 1e-9)
        assertEquals("en haut", 0.0, seconde.haut, 1e-6)
        session.zoomer(1.0, 0.0, 0.0, 0.0, -400.0)
        session.finirZoom()
        session.attendre { it.numero > seconde.numero }
        session.appliquer(Commande.Precedente)
        val retour = session.attendre { it.position == 0 }
        assertEquals("en haut aussi en revenant", 0.0, retour.haut, 1e-6)
        assertEquals(2.0, retour.zoom.facteur, 0.0)
        session.fermer()
    }

    @Test
    fun `liseuse - rien ne change avant que les doigts se levent, puis un seul ecran`() = runBlocking {
        val (session, avant) = ouvrir(this)
        repeat(8) { session.zoomer(1.1, 300.0, 500.0, montrer = false) }
        assertSame(avant, session.affichage.value)
        session.finirZoom()
        val apres = session.attendre { it !== avant }
        assertEquals("directement la page nette", 1f, apres.pages[0].tuiles.single().echelle, 0f)
        assertEquals(2.14, apres.zoom.facteur, 0.01)
        session.fermer()
    }

    @Test
    fun `jamais garde - autre mode, appareil tourne, autre morceau, bouton page entiere`() = runBlocking {
        val (session, _) = ouvrir(this, RouteLecture(setlist = CONCERT_DU_JOUR, element = "e2"))
        suspend fun agrandir(): Affichage {
            val n = session.affichage.value!!.numero
            session.agrandir(2.0)
            return session.attendre { it.numero > n && !it.zoom.entier }
        }
        agrandir()
        session.appliquer(Commande.Suivante)
        assertEquals("la page suivante du morceau reste agrandie", 2.0, session.attendre { it.position == 1 }.zoom.facteur, 0.0)
        session.appliquer(Commande.MorceauSuivant)
        assertSame(Zoom.ENTIER, session.attendre { it.element != "e2" }.zoom)
        session.allerAElement("e2")
        session.attendre { it.element == "e2" }
        agrandir()
        session.definirMode(ModePage(ModePage.DEMI_PAGE))
        assertSame(Zoom.ENTIER, session.attendre { it.mode.type == ModePage.DEMI_PAGE }.zoom)
        val n = agrandir().numero
        session.dimensionner(HAUTEUR, LARGEUR, ecranBas = true)
        assertSame(Zoom.ENTIER, session.attendre { it.numero > n }.zoom)
        val m = agrandir().numero
        session.pageEntiere()
        val entiere = session.attendre { it.numero > m }
        assertSame(Zoom.ENTIER, entiere.zoom)
        assertEquals(entiere.page.entiere, entiere.page.morceau)
        session.fermer()
    }

    @Test
    fun `le clavier s'ouvre - la page reste agrandie, et revient a sa place quand il se ferme`() = runBlocking {
        val (session, _) = ouvrir(this)
        session.agrandir(2.0, 400.0, 900.0)
        val avant = session.attendre { it.redessinee }
        session.dimensionner(LARGEUR, 900)
        session.attendre { it.numero > avant.numero }
        session.dimensionner(LARGEUR, 640)
        val clavier = session.attendre { it.page.morceau != avant.page.morceau && !it.redessinee }
        assertEquals(2.0, clavier.zoom.facteur, 0.0)
        session.dimensionner(LARGEUR, HAUTEUR)
        val apres = session.attendre { it.numero > clavier.numero && it.page.morceau == avant.page.morceau }
        assertEquals(avant.zoom, apres.zoom)
        session.fermer()
    }

    @Test
    fun `memoire insuffisante pour la page agrandie - la page entiere reste lisible`() = runBlocking {
        val (session, avant) = ouvrir(this)
        attendreRendus()
        val valeurs = FloatArray(9)
        refuser = { it.getValues(valeurs); valeurs[Matrix.MSCALE_X] > avant.page.echelle * 1.5 }
        session.agrandir(3.0)
        val apres = session.attendre { it.numero > avant.numero }
        assertSame(Zoom.ENTIER, apres.zoom)
        assertEquals(EtatSession.Pret, session.etat.value)
        assertEquals(avant.pages, apres.pages)
        session.fermer()
    }

    @Test
    fun `demi-page, deux pages, defilement - tout l'ecran s'agrandit ensemble`() = runBlocking {
        val (session, _) = ouvrir(this)
        for ((mode, taille) in listOf(ModePage.DEMI_PAGE to (LARGEUR to HAUTEUR), ModePage.DEUX_PAGES to (1280 to 800), ModePage.DEFILEMENT to (1170 to 540))) {
            session.dimensionner(taille.first, taille.second)
            session.definirMode(ModePage(mode))
            session.attendre { it.mode.type == mode }
            attendreRendus()
            if (mode == ModePage.DEMI_PAGE) session.appliquer(Commande.Suivante)
            val entier = session.attendre { (it.ligneCoupure != null) == (mode == ModePage.DEMI_PAGE) }
            session.zoomer(2.0, taille.first / 2.0, taille.second / 2.0)
            val a = session.affichage.value!!
            assertNotSame(entier, a)
            for ((p, q) in entier.pages.zip(a.pages)) {
                val x = p.affichee.versEcran(Point(0.3, 0.4))
                val y = q.affichee.versEcran(Point(0.3, 0.4))
                assertEquals(mode, x.x * 2 + a.zoom.tx, y.x, 1e-6)
                assertEquals(mode, x.y * 2 + a.zoom.ty, y.y, 1e-6)
            }
            entier.ligneCoupure?.let { l ->
                val g = a.ligneCoupure!!
                assertEquals(l.y * 2 + a.zoom.ty, g.y, 1e-6)
                assertEquals("la même coupure sous le doigt", l.coupurePour(l.y - 30), g.coupurePour(g.y - 60), 1e-9)
            }
            session.finirZoom()
            val net = session.attendre { it.redessinee && it.zoom == a.zoom }
            assertTrue(net.pages.all { it.tuiles.all { t -> t.echelle == 1f } || it.affichee.morceau.decoupe.hauteur == 0.0 || it.affichee.morceau.decoupe.largeur == 0.0 })
            assertTrue("$mode : au plus un écran d'images nettes", net.pages.sumOf { p -> p.tuiles.filter { it.echelle == 1f }.sumOf { it.image.width * it.image.height } } <= taille.first * taille.second * 1.02)
            session.pageEntiere()
            session.attendre { it.zoom.entier }
        }
        session.fermer()
    }

    companion object {
        private const val LARGEUR = 540
        private const val HAUTEUR = 1170
    }
}
