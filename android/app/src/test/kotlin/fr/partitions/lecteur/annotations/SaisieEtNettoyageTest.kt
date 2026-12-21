package fr.partitions.lecteur.annotations

import android.app.Activity
import android.graphics.Color
import android.graphics.RectF
import android.graphics.drawable.ColorDrawable
import android.os.Looper
import android.view.InputDevice
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.Shadows.shadowOf

/**
 * La saisie au stylet par couche (tablette classique, sans Jetpack Ink sous Robolectric) avec de vrais
 * MotionEvent (stylet, doigt, bout gomme, paume), et le nettoyage de l'écran e-ink (Onyx simulé,
 * éclair noir puis blanc, rien sur écran classique). Le SDK Onyx n'est jamais instancié ici.
 */
@RunWith(AndroidJUnit4::class)
class SaisieEtNettoyageTest {
    private lateinit var activite: Activity
    private lateinit var hote: FrameLayout
    private val traits = ArrayList<Pair<List<PointEcran>, OutilEncre>>()
    private var styletSeulement = false

    @Before
    fun preparer() {
        activite = Robolectric.buildActivity(Activity::class.java).setup().get()
        hote = FrameLayout(activite)
        activite.setContentView(hote)
        shadowOf(Looper.getMainLooper()).idle()
    }

    private fun contenu(): ViewGroup = activite.findViewById(android.R.id.content)

    private fun couche(): CoucheSaisie? = (0 until contenu().childCount).map { contenu().getChildAt(it) }.filterIsInstance<CoucheSaisie>().singleOrNull()

    private fun nouvelleSaisie(): SaisieJetpackInk {
        val s = SaisieJetpackInk({ styletSeulement }, { StyleEncre(Color.BLACK, 3f, 1f) }, utiliserInk = false)
        s.attacher(hote) { points, outil -> traits.add(points to outil) }
        return s
    }

    private fun evenement(action: Int, x: Float, y: Float, outil: Int, temps: Long, pression: Float = 0.6f, contact: Float = 8f): MotionEvent {
        val p = MotionEvent.PointerProperties().apply {
            id = 0
            toolType = outil
        }
        val c = MotionEvent.PointerCoords().apply {
            this.x = x
            this.y = y
            pressure = pression
            touchMajor = contact
            touchMinor = contact
        }
        val source = if (outil == MotionEvent.TOOL_TYPE_FINGER) InputDevice.SOURCE_TOUCHSCREEN else InputDevice.SOURCE_STYLUS
        return MotionEvent.obtain(0, temps, action, 1, arrayOf(p), arrayOf(c), 0, 0, 1f, 1f, 0, 0, source, 0)
    }

    /** Un geste complet ; renvoie ce que la couche a répondu au premier toucher (vrai = pris par l'encre). */
    private fun geste(outil: Int, depart: Long = 1_000, vararg points: Pair<Float, Float>): Boolean {
        val c = couche()!!
        val (x0, y0) = points.first()
        val pris = c.dispatchTouchEvent(evenement(MotionEvent.ACTION_DOWN, x0, y0, outil, depart))
        points.drop(1).forEachIndexed { i, (x, y) -> c.dispatchTouchEvent(evenement(MotionEvent.ACTION_MOVE, x, y, outil, depart + 10L * (i + 1), 0.4f + 0.1f * i)) }
        val (xn, yn) = points.last()
        c.dispatchTouchEvent(evenement(MotionEvent.ACTION_UP, xn, yn, outil, depart + 10L * points.size))
        return pris
    }

    @Test
    fun `stylet - le trait est pris et rendu au calque, pression comprise, en pixels de la vue hote`() {
        val s = nouvelleSaisie()
        assertNotNull("la couche est posée par-dessus l'écran", couche())
        assertFalse(s.inkActif)
        s.activer(RectF(0f, 60f, 400f, 600f), listOf(RectF(0f, 0f, 400f, 60f)), OutilEncre.STYLO)
        assertTrue(s.estActive)

        assertTrue(geste(MotionEvent.TOOL_TYPE_STYLUS, 1_000, 100f to 200f, 150f to 210f, 200f to 220f))
        val (points, outil) = traits.single()
        assertEquals(OutilEncre.STYLO, outil)
        assertEquals(4, points.size)
        assertEquals(PointEcran(100f, 200f, 0.6f, 1_000), points.first())
        assertEquals(0.5f, points[2].pression, 1e-6f)

        // Sur la barre d'outils (zone d'exclusion) ou hors de la page : rien n'est pris.
        assertFalse(geste(MotionEvent.TOOL_TYPE_STYLUS, 2_000, 100f to 30f, 120f to 30f))
        assertFalse(geste(MotionEvent.TOOL_TYPE_STYLUS, 3_000, 500f to 300f, 520f to 300f))
        assertEquals(1, traits.size)
    }

    @Test
    fun `bout gomme, doigt, paume, stylet seulement`() {
        val s = nouvelleSaisie()
        s.activer(RectF(0f, 0f, 400f, 600f), emptyList(), OutilEncre.SURLIGNEUR)

        // Le bout « gomme » du stylet gomme, quel que soit l'outil choisi.
        assertTrue(geste(MotionEvent.TOOL_TYPE_ERASER, 1_000, 50f to 50f, 80f to 60f))
        assertEquals(OutilEncre.GOMME, traits.last().second)

        // Le doigt écrit (pression ignorée : 1)…
        assertTrue(geste(MotionEvent.TOOL_TYPE_FINGER, 5_000, 50f to 100f, 90f to 100f))
        assertEquals(OutilEncre.SURLIGNEUR, traits.last().second)
        assertTrue(traits.last().first.all { it.pression == 1f })

        // …sauf juste après un passage du stylet : c'est la paume, ni encre ni page tournée.
        couche()!!.dispatchGenericMotionEvent(evenement(MotionEvent.ACTION_HOVER_MOVE, 200f, 200f, MotionEvent.TOOL_TYPE_STYLUS, 9_000))
        val avant = traits.size
        assertTrue("paume avalée", geste(MotionEvent.TOOL_TYPE_FINGER, 9_200, 60f to 300f, 70f to 310f))
        assertEquals(avant, traits.size)
        // Une très grande surface de contact aussi.
        assertTrue(geste(MotionEvent.TOOL_TYPE_FINGER, 20_000, 60f to 300f, 70f to 310f).also { assertEquals(avant + 1, traits.size) })
        val c = couche()!!
        assertTrue(c.dispatchTouchEvent(evenement(MotionEvent.ACTION_DOWN, 60f, 300f, MotionEvent.TOOL_TYPE_FINGER, 30_000, contact = 400f)))
        c.dispatchTouchEvent(evenement(MotionEvent.ACTION_UP, 60f, 300f, MotionEvent.TOOL_TYPE_FINGER, 30_050, contact = 400f))
        assertEquals(avant + 1, traits.size)

        // « Stylet seulement » (A2) : le doigt passe au lecteur, le stylet écrit.
        styletSeulement = true
        s.activer(RectF(0f, 0f, 400f, 600f), emptyList(), OutilEncre.STYLO)
        assertFalse(geste(MotionEvent.TOOL_TYPE_FINGER, 40_000, 50f to 100f, 90f to 100f))
        assertTrue(geste(MotionEvent.TOOL_TYPE_STYLUS, 50_000, 50f to 100f, 90f to 100f))
        assertEquals(OutilEncre.STYLO, traits.last().second)
    }

    @Test
    fun `desactivee ou annulee - rien n'est trace, et detacher retire la couche`() {
        val s = nouvelleSaisie()
        s.activer(RectF(0f, 0f, 400f, 600f), emptyList(), OutilEncre.STYLO)
        // Un trait commencé puis coupé (page tournée) n'est jamais rendu.
        val c = couche()!!
        assertTrue(c.dispatchTouchEvent(evenement(MotionEvent.ACTION_DOWN, 10f, 10f, MotionEvent.TOOL_TYPE_STYLUS, 1_000)))
        s.desactiver()
        assertFalse(s.estActive)
        c.dispatchTouchEvent(evenement(MotionEvent.ACTION_UP, 20f, 20f, MotionEvent.TOOL_TYPE_STYLUS, 1_050))
        assertTrue(traits.isEmpty())
        assertFalse("désactivée, la couche laisse tout passer", geste(MotionEvent.TOOL_TYPE_STYLUS, 2_000, 10f to 10f, 30f to 30f))

        // ACTION_CANCEL (Android a vu une paume) : trait abandonné.
        s.activer(RectF(0f, 0f, 400f, 600f), emptyList(), OutilEncre.STYLO)
        assertTrue(c.dispatchTouchEvent(evenement(MotionEvent.ACTION_DOWN, 10f, 10f, MotionEvent.TOOL_TYPE_STYLUS, 3_000)))
        c.dispatchTouchEvent(evenement(MotionEvent.ACTION_CANCEL, 20f, 20f, MotionEvent.TOOL_TYPE_STYLUS, 3_050))
        assertTrue(traits.isEmpty())

        s.detacher()
        assertNull(couche())
        assertFalse(s.estActive)
    }

    // --- Nettoyage de l'écran e-ink (§12.9) ---

    @Test
    fun `compteur - toutes les N pages, jamais a 0, remis a zero par un nettoyage`() {
        var n = 3
        val c = CompteurNettoyage { n }
        assertEquals(listOf(false, false, true, false, false, true), List(6) { c.pageTournee() })
        c.pageTournee()
        c.remettreAZero()
        assertEquals(listOf(false, false, true), List(3) { c.pageTournee() })
        n = 0
        assertTrue(List(20) { c.pageTournee() }.none { it })
    }

    @Test
    fun `Onyx - invalidation GC toutes les N pages et a la fermeture d'un menu`() {
        val invalidees = ArrayList<View>()
        val r = RafraichisseurOnyx({ 5 }) { invalidees.add(it) }
        repeat(4) { r.pageTournee(hote) }
        assertTrue(invalidees.isEmpty())
        r.pageTournee(hote)
        assertEquals(1, invalidees.size)
        r.menuFerme(hote)
        assertEquals(2, invalidees.size)
        repeat(4) { r.pageTournee(hote) }
        assertEquals("le menu a remis le compte à zéro", 2, invalidees.size)
        // Une erreur du SDK n'arrête jamais la lecture.
        RafraichisseurOnyx({ 1 }) { error("SDK absent") }.pageTournee(hote)
    }

    @Test
    fun `liseuse generique - une trame noire, une blanche, puis la page revient`() {
        val trames = ArrayDeque<() -> Unit>()
        val r = RafraichisseurEinkGenerique({ 5 }) { trames.addLast(it) }
        val enfants = contenu().childCount
        r.nettoyer(hote)
        assertTrue(r.enCours)
        val voile = contenu().getChildAt(contenu().childCount - 1)
        assertEquals(enfants + 1, contenu().childCount)
        assertEquals(Color.BLACK, (voile.background as ColorDrawable).color)
        r.nettoyer(hote) // déjà en cours : pas de second voile
        assertEquals(enfants + 1, contenu().childCount)
        trames.removeFirst()()
        assertEquals(Color.WHITE, (voile.background as ColorDrawable).color)
        trames.removeFirst()()
        assertFalse(r.enCours)
        assertEquals(enfants, contenu().childCount)
        assertTrue(trames.isEmpty())

        repeat(4) { r.pageTournee(hote) }
        assertFalse(r.enCours)
        r.pageTournee(hote)
        assertTrue(r.enCours)
    }

    @Test
    fun `selon le profil - rien sur ecran classique, Onyx ou generique sur liseuse`() {
        val appels = ArrayList<String>()
        fun faux(nom: String) = object : Rafraichisseur {
            override fun pageTournee(vue: View) {
                appels.add("$nom:page")
            }

            override fun menuFerme(vue: View) {
                appels.add("$nom:menu")
            }

            override fun nettoyer(vue: View) {
                appels.add("$nom:nettoyer")
            }
        }
        var reglages = ReglagesAppareil(profilEcran = ProfilEcran.CLASSIQUE)
        val onyx = faux("onyx")
        val generique = faux("generique")
        val r = RafraichisseurSelonProfil({ reglages }, onyx, generique)
        assertNull(r.actuel())
        r.pageTournee(hote)
        r.menuFerme(hote)
        assertTrue(appels.isEmpty())

        reglages = reglages.copy(profilEcran = ProfilEcran.EINK)
        assertSame(onyx, r.actuel())
        r.menuFerme(hote)
        assertEquals(listOf("onyx:menu"), appels)
        assertSame(generique, RafraichisseurSelonProfil({ reglages }, null, generique).actuel())
    }

    @Test
    fun `fabriques - Jetpack Ink hors Onyx, nettoyage generique sur liseuse sans SDK`() {
        val essai = ConteneurEssai.creer(ProfilEcran.EINK)
        try {
            val saisie = Fabriques.saisie(essai.conteneur, TypeSaisie.JETPACK_INK)
            assertTrue(saisie is SaisieJetpackInk)
            val r = Fabriques.rafraichisseur(essai.conteneur, onyx = false) as RafraichisseurSelonProfil
            attendre { essai.conteneur.reglagesActuels.value.profilEcran == ProfilEcran.EINK }
            assertTrue(r.actuel() is RafraichisseurEinkGenerique)
            runBlocking { essai.conteneur.reglages.modifier { it.copy(profilEcran = ProfilEcran.CLASSIQUE) } }
            attendre { essai.conteneur.reglagesActuels.value.profilEcran == ProfilEcran.CLASSIQUE }
            assertNull(r.actuel())
        } finally {
            essai.fermer()
        }
    }
}
