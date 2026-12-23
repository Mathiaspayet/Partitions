package fr.partitions.lecteur.annotations

import android.app.Activity
import android.graphics.Color
import android.graphics.RectF
import android.os.Looper
import android.view.InputDevice
import android.view.MotionEvent
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.core.graphics.Insets
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.SaisieEncre
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * Écrire au doigt sur un téléphone, sans stylet : aucun trait ne se perd (§12.8). De vrais MotionEvent,
 * envoyés à la vue qui contient la couche de saisie (comme le fait Android), avec de vraies tailles de
 * contact : un bout de doigt fait 6 à 10 mm, un pouce jusqu'à 15 mm.
 */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w360dp-h780dp-port-hdpi")
class SaisieAuDoigtTest {
    private lateinit var activite: Activity
    private lateinit var hote: FrameLayout
    private lateinit var saisie: SaisieJetpackInk
    private val traits = ArrayList<List<PointEcran>>()

    /** Traits repris par le geste « retour » d'Android (leur hauteur). */
    private val repris = ArrayList<Float>()

    /** Un doigt (ou un stylet) posé, à un instant. */
    private class Contact(val id: Int, val x: Float, val y: Float, val mm: Float = 8f, val outil: Int = MotionEvent.TOOL_TYPE_FINGER)

    @Before
    fun preparer() {
        activite = Robolectric.buildActivity(Activity::class.java).setup().get()
        hote = FrameLayout(activite)
        activite.setContentView(hote)
        shadowOf(Looper.getMainLooper()).idle()
        saisie = SaisieJetpackInk({ false }, { StyleEncre(Color.BLACK, 3f, 1f) }, utiliserInk = false)
        saisie.attacher(
            hote,
            object : SaisieEncre.Rappel {
                override fun traitTermine(points: List<PointEcran>, outil: OutilEncre) {
                    traits.add(points)
                }

                override fun traitReprisParAndroid(y: Float) {
                    repris.add(y)
                }
            },
        )
        // Navigation par gestes : 24 dp de chaque côté pour le « retour » d'Android.
        saisie.bordsSysteme = { Insets.of(36, 0, 36, 0) }
        shadowOf(Looper.getMainLooper()).idle() // la couche prend sa taille : Android peut lui donner les touchers
        saisie.activer(RectF(0f, 200f, 540f, 960f), emptyList(), OutilEncre.STYLO)
    }

    private fun contenu(): ViewGroup = activite.findViewById(android.R.id.content)

    /** Millimètres → pixels de cet écran (un pouce : 160 dp). */
    private fun pixels(mm: Float) = mm * 160f / 25.4f * activite.resources.displayMetrics.density

    private fun envoyer(action: Int, temps: Long, vararg contacts: Contact, index: Int = 0, drapeaux: Int = 0) {
        val proprietes = contacts.map { c -> MotionEvent.PointerProperties().apply { id = c.id; toolType = c.outil } }
        val coordonnees = contacts.map { c ->
            MotionEvent.PointerCoords().apply { x = c.x; y = c.y; pressure = 0.6f; touchMajor = if (c.mm < 0) c.mm else pixels(c.mm); touchMinor = touchMajor }
        }
        val complete = action or (index shl MotionEvent.ACTION_POINTER_INDEX_SHIFT)
        val ev = MotionEvent.obtain(
            0, temps, complete, contacts.size, proprietes.toTypedArray(), coordonnees.toTypedArray(), 0, 0, 1f, 1f, 0, 0,
            InputDevice.SOURCE_TOUCHSCREEN, drapeaux,
        )
        contenu().dispatchTouchEvent(ev)
        ev.recycle()
    }

    /** Un trait d'un seul doigt, de gauche à droite. */
    private fun trait(depart: Long, mm: Float, y: Float = 500f) {
        envoyer(MotionEvent.ACTION_DOWN, depart, Contact(0, 100f, y, mm))
        for (i in 1..5) envoyer(MotionEvent.ACTION_MOVE, depart + 10 * i, Contact(0, 100f + 30 * i, y, mm))
        envoyer(MotionEvent.ACTION_UP, depart + 60, Contact(0, 250f, y, mm))
    }

    @Test
    fun `sans stylet, le doigt ecrit quelle que soit la taille du contact`() {
        // Bout de doigt, doigt à plat, pouce, puis des appareils qui mesurent mal (zéro, valeur absurde).
        val tailles = listOf(4f, 6f, 7f, 8f, 10f, 13f, 18f, 25f, 0f, -1f, 900f)
        tailles.forEachIndexed { i, mm -> trait(1_000L * (i + 1), mm) }
        assertEquals("un trait gardé par trait écrit", tailles.size, traits.size)
        assertTrue(traits.all { it.size == 7 })
    }

    @Test
    fun `un pouce qui tient le telephone n'empeche pas d'ecrire`() {
        // Le pouce de l'autre main se pose sur le bord de la page et n'en bouge plus.
        val pouce = Contact(0, 8f, 600f, 13f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, pouce)
        envoyer(MotionEvent.ACTION_MOVE, 1_100, Contact(0, 10f, 601f, 13f))
        for (n in 0 until 3) {
            val t = 2_000L + 1_000 * n
            val y = 400f + 40 * n
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t, pouce, Contact(1, 200f, y), index = 1)
            for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, t + 10 * i, pouce, Contact(1, 200f + 20 * i, y))
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 50, pouce, Contact(1, 280f, y), index = 1)
        }
        envoyer(MotionEvent.ACTION_UP, 9_000, pouce)
        assertEquals("les trois traits du doigt, pas de tache sous le pouce", 3, traits.size)
        assertEquals(listOf(400f, 440f, 480f), traits.map { it.first().y })
        assertTrue(traits.all { t -> t.first().x == 200f && t.last().x == 280f })
    }

    @Test
    fun `un second doigt pose pendant un trait ne le coupe pas`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 100f, 500f))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 160f, 500f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_030, Contact(0, 170f, 500f), Contact(1, 400f, 800f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_040, Contact(0, 220f, 500f), Contact(1, 400f, 805f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_050, Contact(0, 230f, 500f), Contact(1, 400f, 805f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_060, Contact(0, 260f, 500f))
        envoyer(MotionEvent.ACTION_UP, 1_070, Contact(0, 280f, 500f))
        val trait = traits.single()
        assertEquals(100f, trait.first().x)
        assertEquals(280f, trait.last().x)
        assertTrue("jamais un point du second doigt", trait.all { it.y == 500f })
    }

    @Test
    fun `un simple point et un trait tres court sont gardes`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 100f, 500f))
        envoyer(MotionEvent.ACTION_UP, 1_030, Contact(0, 100f, 500f))
        envoyer(MotionEvent.ACTION_DOWN, 2_000, Contact(0, 200f, 500f))
        envoyer(MotionEvent.ACTION_UP, 2_020, Contact(0, 203f, 501f))
        assertEquals(2, traits.size)
    }

    @Test
    fun `page tournee pendant un trait - ce qui est ecrit est garde`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 100f, 500f))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 160f, 500f))
        envoyer(MotionEvent.ACTION_MOVE, 1_040, Contact(0, 220f, 500f))
        saisie.desactiver()
        assertEquals(listOf(100f, 160f, 220f), traits.single().map { it.x })
        // La suite du même geste ne fait plus rien.
        envoyer(MotionEvent.ACTION_MOVE, 1_060, Contact(0, 260f, 500f))
        envoyer(MotionEvent.ACTION_UP, 1_080, Contact(0, 280f, 500f))
        assertEquals(1, traits.size)
    }

    @Test
    fun `Android interrompt un trait au milieu de la page - sans stylet, ce qui est ecrit est garde`() {
        // Tout le geste est annulé (un pouce large pris pour une paume par l'écran)…
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 100f, 500f, 14f))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 200f, 500f, 14f))
        envoyer(MotionEvent.ACTION_CANCEL, 1_040, Contact(0, 200f, 500f, 14f))
        assertEquals(listOf(100f, 200f), traits.single().map { it.x })
        // … ou seulement ce doigt (FLAG_CANCELED).
        envoyer(MotionEvent.ACTION_DOWN, 2_000, Contact(0, 100f, 600f, 14f))
        envoyer(MotionEvent.ACTION_MOVE, 2_020, Contact(0, 200f, 600f, 14f))
        envoyer(MotionEvent.ACTION_UP, 2_040, Contact(0, 210f, 600f, 14f), drapeaux = MotionEvent.FLAG_CANCELED)
        assertEquals(2, traits.size)
        // Un geste du système à plusieurs doigts (capture d'écran) n'écrit rien, un doigt posé non plus.
        envoyer(MotionEvent.ACTION_DOWN, 3_000, Contact(0, 100f, 700f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 3_005, Contact(0, 100f, 700f), Contact(1, 250f, 700f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 3_020, Contact(0, 100f, 780f), Contact(1, 250f, 780f))
        envoyer(MotionEvent.ACTION_CANCEL, 3_040, Contact(0, 100f, 780f), Contact(1, 250f, 780f))
        envoyer(MotionEvent.ACTION_DOWN, 4_000, Contact(0, 100f, 700f))
        envoyer(MotionEvent.ACTION_CANCEL, 4_040, Contact(0, 100f, 700f))
        assertEquals(2, traits.size)
        assertTrue(repris.isEmpty())
    }

    @Test
    fun `trait repris au bord par le geste retour d'Android - rien d'ecrit, mais signale`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 6f, 420f))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 60f, 422f))
        envoyer(MotionEvent.ACTION_CANCEL, 1_030, Contact(0, 60f, 422f))
        assertTrue(traits.isEmpty())
        assertEquals(listOf(420f), repris)
    }

    @Test
    fun `avec un stylet, un geste annule est une paume - rien n'est ecrit`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 100f, 500f, 1f, MotionEvent.TOOL_TYPE_STYLUS))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 200f, 500f, 1f, MotionEvent.TOOL_TYPE_STYLUS))
        envoyer(MotionEvent.ACTION_UP, 1_040, Contact(0, 200f, 500f, 1f, MotionEvent.TOOL_TYPE_STYLUS))
        assertEquals(1, traits.size)
        envoyer(MotionEvent.ACTION_DOWN, 9_000, Contact(0, 100f, 600f))
        envoyer(MotionEvent.ACTION_MOVE, 9_020, Contact(0, 200f, 600f))
        envoyer(MotionEvent.ACTION_CANCEL, 9_040, Contact(0, 200f, 600f))
        assertEquals(1, traits.size)
        // La main posée (25 mm) est ignorée ; le stylet qui arrive ensuite dans le même geste écrit.
        val main = Contact(0, 300f, 900f, 25f)
        envoyer(MotionEvent.ACTION_DOWN, 20_000, main)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 20_100, main, Contact(1, 100f, 700f, 1f, MotionEvent.TOOL_TYPE_STYLUS), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 20_120, main, Contact(1, 180f, 700f, 1f, MotionEvent.TOOL_TYPE_STYLUS))
        envoyer(MotionEvent.ACTION_POINTER_UP, 20_140, main, Contact(1, 180f, 700f, 1f, MotionEvent.TOOL_TYPE_STYLUS), index = 1)
        envoyer(MotionEvent.ACTION_UP, 20_160, main)
        assertEquals(2, traits.size)
        assertEquals(700f, traits.last().first().y)
    }

    @Test
    fun `pouce pose dans le blanc ou sur la barre - Android donne l'autre doigt a la page`() {
        // Le premier doigt est hors de la page : il n'est pas pour l'encre. Le second écrit quand même.
        hote.setOnTouchListener { _, _ -> true } // comme l'écran Compose, qui prend les touchers hors de l'encre
        val pouce = Contact(0, 20f, 1_100f, 13f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, pouce)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_100, pouce, Contact(1, 100f, 500f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_120, pouce, Contact(1, 200f, 500f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_140, pouce, Contact(1, 220f, 500f), index = 1)
        envoyer(MotionEvent.ACTION_UP, 1_200, pouce)
        assertEquals(listOf(100f, 200f, 220f), traits.single().map { it.x })
    }
}
