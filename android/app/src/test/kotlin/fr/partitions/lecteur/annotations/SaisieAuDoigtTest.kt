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
import fr.partitions.lecteur.commun.MouvementPince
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

    /** Ce que deux doigts ont demandé au lecteur : agrandir, déplacer ; et combien de fois ils se sont levés. */
    private val pinces = ArrayList<MouvementPince>()
    private var pincesFinies = 0

    /** Gestes commencés, où que ce soit dans l'écran. */
    private var poses = 0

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

                override fun toucherPose() {
                    poses++
                }

                override fun pince(mouvement: MouvementPince) {
                    pinces.add(mouvement)
                }

                override fun pinceFinie() {
                    pincesFinies++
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
    fun `chaque geste qui commence est signale, meme a cote de la page`() {
        trait(1_000, 8f)
        trait(2_000, 8f, y = 100f) // au-dessus de la zone d'écriture : la barre d'outils
        assertEquals(2, poses)
        assertEquals(1, traits.size)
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
    fun `un pouce qui se pose juste apres le doigt ne vole pas le trait`() {
        // Le doigt se pose, l'autre main touche la page 30 ms plus tard (avant que le doigt ait bougé), puis le doigt trace.
        val pouce = Contact(1, 10f, 700f, 13f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 200f, 500f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_030, Contact(0, 200f, 500f), pouce, index = 1)
        for (i in 1..7) envoyer(MotionEvent.ACTION_MOVE, 1_030L + 10 * i, Contact(0, 200f + 30 * i, 500f), pouce)
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_110, Contact(0, 410f, 500f), pouce, index = 0)
        envoyer(MotionEvent.ACTION_UP, 1_400, pouce)
        val trait = traits.single()
        assertEquals("tous les points depuis la pose", 200f, trait.first().x)
        assertEquals(410f, trait.last().x)
        assertTrue("aucune tache sous le pouce", trait.all { it.y == 500f })
    }

    @Test
    fun `un point de staccato pendant que l'autre main touche la page reste ou le doigt l'a mis`() {
        val doigt = Contact(0, 300f, 500f)
        val main = Contact(1, 10f, 700f, 13f)
        // Le doigt se lève le premier…
        envoyer(MotionEvent.ACTION_DOWN, 1_000, doigt)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_030, doigt, main, index = 1)
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_120, doigt, main, index = 0)
        envoyer(MotionEvent.ACTION_UP, 1_200, main)
        assertEquals(listOf(300f to 500f), traits.map { it.first().x to it.first().y })
        // … ou le second.
        envoyer(MotionEvent.ACTION_DOWN, 3_000, doigt)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 3_030, doigt, main, index = 1)
        envoyer(MotionEvent.ACTION_POINTER_UP, 3_080, doigt, main, index = 1)
        envoyer(MotionEvent.ACTION_UP, 3_150, doigt)
        assertEquals(listOf(300f to 500f, 300f to 500f), traits.map { it.first().x to it.first().y })
    }

    @Test
    fun `la main posee avant le point - le point s'ecrit tout de suite, la main ne laisse rien`() {
        val main = Contact(0, 10f, 700f, 13f)
        val doigt = Contact(1, 300f, 500f)
        // La main est là depuis longtemps : chaque point s'écrit dès que le doigt se lève.
        envoyer(MotionEvent.ACTION_DOWN, 1_000, main)
        for (n in 0 until 3) {
            envoyer(MotionEvent.ACTION_POINTER_DOWN, 3_000L + 300 * n, main, doigt, index = 1)
            envoyer(MotionEvent.ACTION_POINTER_UP, 3_080L + 300 * n, main, doigt, index = 1)
            assertEquals(n + 1, traits.size)
        }
        envoyer(MotionEvent.ACTION_UP, 8_000, main)
        assertEquals("la main n'a rien écrit", 3, traits.size)
        assertTrue(traits.all { it.first().y == 500f })
        // La main vient de se poser : on attend de savoir si c'est elle, le point ne se perd pas.
        envoyer(MotionEvent.ACTION_DOWN, 10_000, main)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 10_100, main, doigt, index = 1)
        envoyer(MotionEvent.ACTION_POINTER_UP, 10_180, main, doigt, index = 1)
        shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(1))
        assertEquals("sans attendre que la main se lève", 4, traits.size)
        envoyer(MotionEvent.ACTION_UP, 15_000, main)
        assertEquals(4, traits.size)
        assertEquals(500f, traits.last().first().y)
        // Deux mains posées longtemps, sans bouger : rien.
        envoyer(MotionEvent.ACTION_DOWN, 20_000, main)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 20_100, main, doigt, index = 1)
        envoyer(MotionEvent.ACTION_POINTER_UP, 23_000, main, doigt, index = 1)
        envoyer(MotionEvent.ACTION_UP, 24_000, main)
        assertEquals(4, traits.size)
    }

    /** Un trait au stylet : l'appareil sait désormais qu'un stylet sert. */
    private fun unTraitAuStylet(depart: Long = 1_000) {
        fun pointe(x: Float) = Contact(0, x, 400f, 1f, MotionEvent.TOOL_TYPE_STYLUS)
        envoyer(MotionEvent.ACTION_DOWN, depart, pointe(100f))
        envoyer(MotionEvent.ACTION_MOVE, depart + 20, pointe(200f))
        envoyer(MotionEvent.ACTION_UP, depart + 40, pointe(200f))
        assertEquals(1, traits.size)
        traits.clear()
    }

    @Test
    fun `avec un stylet, la main posee longtemps apres ne laisse pas de trace`() {
        unTraitAuStylet()
        // Une main fait 11 mm ou plus ; elle glisse un peu en se posant.
        listOf(11.5f, 12f, 15f, 17f, 20f, 40f).forEachIndexed { i, mm -> trait(10_000L * (i + 1), mm) }
        assertTrue("main de 11,5 mm et plus : $traits", traits.isEmpty())
        // Une main qui s'écrase : 8 mm à la pose, 30 mm ensuite.
        envoyer(MotionEvent.ACTION_DOWN, 80_000, Contact(0, 100f, 500f, 8f))
        envoyer(MotionEvent.ACTION_MOVE, 80_020, Contact(0, 130f, 500f, 9f))
        envoyer(MotionEvent.ACTION_MOVE, 80_040, Contact(0, 160f, 500f, 30f))
        envoyer(MotionEvent.ACTION_MOVE, 80_060, Contact(0, 200f, 500f, 9f))
        envoyer(MotionEvent.ACTION_UP, 80_080, Contact(0, 200f, 500f, 9f))
        assertTrue("main qui s'écrase : $traits", traits.isEmpty())
        // Le côté de la main, étroit mais posé sans bouger.
        envoyer(MotionEvent.ACTION_DOWN, 90_000, Contact(0, 300f, 800f, 9f))
        envoyer(MotionEvent.ACTION_MOVE, 91_000, Contact(0, 303f, 801f, 9f))
        envoyer(MotionEvent.ACTION_UP, 93_000, Contact(0, 303f, 801f, 9f))
        assertTrue("main posée sans bouger : $traits", traits.isEmpty())
        // Un vrai doigt écrit toujours, et met un point.
        trait(100_000, 8f)
        envoyer(MotionEvent.ACTION_DOWN, 101_000, Contact(0, 300f, 800f, 8f))
        envoyer(MotionEvent.ACTION_UP, 101_080, Contact(0, 300f, 800f, 8f))
        assertEquals(2, traits.size)
    }

    @Test
    fun `le stylet prend la main sur un doigt deja en train d'ecrire, et sa trace s'efface`() {
        // Premier usage du stylet : la main s'est posée et a glissé avant lui.
        val main = Contact(0, 330f, 900f, 9f)
        fun pointe(x: Float) = Contact(1, x, 600f, 1f, MotionEvent.TOOL_TYPE_STYLUS)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 300f, 900f, 9f))
        envoyer(MotionEvent.ACTION_MOVE, 1_050, main)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_200, main, pointe(100f), index = 1)
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 1_200L + 10 * i, Contact(0, 330f + 10 * i, 900f, 9f), pointe(100f + 20 * i))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_260, Contact(0, 370f, 900f, 9f), pointe(180f), index = 1)
        envoyer(MotionEvent.ACTION_UP, 3_000, Contact(0, 370f, 900f, 9f))
        val trait = traits.single()
        assertEquals(100f to 600f, trait.first().x to trait.first().y)
        assertEquals(180f, trait.last().x)
        assertTrue("rien de la main", trait.all { it.y == 600f })
    }

    @Test
    fun `le stylet arrive au-dessus de l'ecran pendant qu'une main glisse - la main n'ecrit pas`() {
        unTraitAuStylet()
        envoyer(MotionEvent.ACTION_DOWN, 10_000, Contact(0, 300f, 900f, 9f))
        envoyer(MotionEvent.ACTION_MOVE, 10_050, Contact(0, 330f, 900f, 9f))
        saisie.routage.styletVu(10_100) // survol
        envoyer(MotionEvent.ACTION_MOVE, 10_150, Contact(0, 350f, 900f, 9f))
        envoyer(MotionEvent.ACTION_UP, 11_500, Contact(0, 350f, 900f, 9f))
        assertTrue("$traits", traits.isEmpty())
    }

    // --- Deux doigts : agrandir et déplacer la page (§12.5), sans jamais rien écrire ---

    /** Deux doigts qui s'écartent ; `ecart` : millisecondes entre les deux poses. */
    private fun pincer(depart: Long, a: Pair<Float, Float> = 220f to 500f, b: Pair<Float, Float> = 320f to 600f, ecart: Long = 40) {
        fun doigts(i: Int) = arrayOf(Contact(0, a.first - 8 * i, a.second - 8 * i), Contact(1, b.first + 8 * i, b.second + 8 * i))
        envoyer(MotionEvent.ACTION_DOWN, depart, Contact(0, a.first, a.second))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, depart + ecart, *doigts(0), index = 1)
        for (i in 1..5) envoyer(MotionEvent.ACTION_MOVE, depart + ecart + 16 * i, *doigts(i))
        envoyer(MotionEvent.ACTION_POINTER_UP, depart + ecart + 90, *doigts(5), index = 0)
        envoyer(MotionEvent.ACTION_UP, depart + ecart + 110, doigts(5)[1])
    }

    @Test
    fun `deux doigts agrandissent la page et ne laissent ni trait ni point`() {
        pincer(1_000)
        assertTrue("$traits", traits.isEmpty())
        val facteur = pinces.fold(1f) { f, m -> f * m.facteur }
        assertEquals("écart de 100 à 180 px sur chaque axe", 1.8f, facteur, 0.01f)
        assertEquals(270f to 550f, pinces.last().x to pinces.last().y)
        assertEquals("un seul redessin, au dernier doigt levé", 1, pincesFinies)
        // Le second posé un peu tard, ou deux doigts qui ne font que toucher : rien non plus.
        pincer(3_000, ecart = 300)
        envoyer(MotionEvent.ACTION_DOWN, 5_000, Contact(0, 200f, 500f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 5_010, Contact(0, 200f, 500f), Contact(1, 300f, 520f), index = 1)
        envoyer(MotionEvent.ACTION_POINTER_UP, 5_060, Contact(0, 200f, 500f), Contact(1, 300f, 520f), index = 1)
        envoyer(MotionEvent.ACTION_UP, 5_080, Contact(0, 200f, 500f))
        shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(1))
        assertTrue("$traits", traits.isEmpty())
        // Aussitôt après, on écrit de nouveau.
        trait(7_000, 8f)
        assertEquals(1, traits.size)
        assertEquals(3, pincesFinies)
    }

    @Test
    fun `le premier doigt a a peine bouge, un doigt reste apres l'autre - toujours rien d'ecrit`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 220f, 500f))
        envoyer(MotionEvent.ACTION_MOVE, 1_020, Contact(0, 226f, 508f)) // moins de 10 dp : il ne trace pas encore
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_040, Contact(0, 226f, 508f), Contact(1, 330f, 600f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_060, Contact(0, 200f, 480f), Contact(1, 360f, 640f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_080, Contact(0, 200f, 480f), Contact(1, 360f, 640f), index = 1)
        assertEquals(0, pincesFinies)
        for (i in 1..5) envoyer(MotionEvent.ACTION_MOVE, 1_100L + 10 * i, Contact(0, 200f + 20 * i, 480f))
        // Un doigt revient : la pince continue.
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_200, Contact(0, 300f, 480f), Contact(1, 400f, 600f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_220, Contact(0, 280f, 460f), Contact(1, 430f, 640f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_240, Contact(0, 280f, 460f), Contact(1, 430f, 640f), index = 0)
        envoyer(MotionEvent.ACTION_UP, 1_260, Contact(1, 430f, 640f))
        assertTrue("$traits", traits.isEmpty())
        assertEquals(1, pincesFinies)
        assertTrue("le doigt resté a déplacé la page", pinces.any { it.facteur == 1f && it.dx == 20f })
    }

    @Test
    fun `deux doigts pincent pendant que le pouce tient le telephone, puis on ecrit`() {
        val pouce = Contact(0, 10f, 700f, 13f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, pouce)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_100, pouce, Contact(1, 220f, 500f), index = 1)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_130, pouce, Contact(1, 220f, 500f), Contact(2, 320f, 600f), index = 2)
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 1_130L + 16 * i, pouce, Contact(1, 220f - 10 * i, 500f), Contact(2, 320f + 10 * i, 600f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_220, pouce, Contact(1, 180f, 500f), Contact(2, 360f, 600f), index = 2)
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_240, pouce, Contact(1, 180f, 500f), index = 1)
        assertTrue("$traits", traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        assertEquals("le pouce n'en est pas", 1, pincesFinies)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 3_000, pouce, Contact(1, 200f, 400f), index = 1)
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 3_000L + 10 * i, pouce, Contact(1, 200f + 20 * i, 400f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 3_050, pouce, Contact(1, 280f, 400f), index = 1)
        envoyer(MotionEvent.ACTION_UP, 3_300, pouce)
        assertEquals(200f to 280f, traits.single().let { it.first().x to it.last().x })
    }

    @Test
    fun `un doigt sur la page et l'autre dans le blanc - une pince quand meme`() {
        val recus = ArrayList<Int>()
        hote.setOnTouchListener { _, ev -> recus.add(ev.actionMasked) }
        // La zone d'écriture commence à 200 px : le premier doigt est au-dessus, puis c'est le second.
        pincer(1_000, a = 220f to 150f, b = 320f to 260f)
        assertEquals("l'écran du dessous a cru à un toucher, puis non", listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_CANCEL), recus)
        pincer(3_000, a = 320f to 260f, b = 330f to 150f)
        assertTrue("$traits", traits.isEmpty())
        assertEquals(2, pincesFinies)
        // Seul dans le blanc, un doigt est pour l'écran du dessous, du début à la fin (« ← retour », reprise…).
        recus.clear()
        trait(5_000, 8f, y = 150f)
        assertEquals(listOf(MotionEvent.ACTION_DOWN) + List(5) { MotionEvent.ACTION_MOVE } + MotionEvent.ACTION_UP, recus)
        assertTrue(traits.isEmpty())
    }

    @Test
    fun `le stylet passe avant une pince - la main posee devant lui n'agrandit rien`() {
        val a = Contact(0, 300f, 800f)
        val b = Contact(1, 380f, 820f)
        fun pointe(x: Float) = Contact(2, x, 500f, 1f, MotionEvent.TOOL_TYPE_STYLUS)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, a)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_020, a, b, index = 1)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_100, a, b, pointe(100f), index = 2)
        val avant = pinces.size
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 1_100L + 10 * i, Contact(0, 300f + 5 * i, 800f), b, pointe(100f + 20 * i))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_160, Contact(0, 320f, 800f), b, pointe(180f), index = 2)
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_200, Contact(0, 320f, 800f), b, index = 1)
        envoyer(MotionEvent.ACTION_UP, 1_220, Contact(0, 320f, 800f))
        assertEquals(avant, pinces.size)
        assertEquals(100f to 180f, traits.single().let { it.first().x to it.last().x })
    }

    @Test
    fun `page tournee pendant une pince - elle s'arrete, rien n'est ecrit`() {
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 220f, 500f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_020, Contact(0, 220f, 500f), Contact(1, 320f, 600f), index = 1)
        envoyer(MotionEvent.ACTION_MOVE, 1_040, Contact(0, 200f, 480f), Contact(1, 340f, 620f))
        saisie.desactiver()
        assertEquals(1, pincesFinies)
        envoyer(MotionEvent.ACTION_MOVE, 1_060, Contact(0, 180f, 460f), Contact(1, 360f, 640f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_080, Contact(0, 180f, 460f), Contact(1, 360f, 640f), index = 1)
        envoyer(MotionEvent.ACTION_UP, 1_100, Contact(0, 180f, 460f))
        assertTrue("$traits", traits.isEmpty())
        assertEquals(1, pincesFinies)
    }

    // --- Deux doigts, ou une main posée ? Ce que fait une vraie main (elle s'écrase, elle roule) ---

    /** Trois traits d'un doigt, pendant que `main` reste posée (déjà envoyée, identifiants 0 à n − 1). */
    private fun troisTraits(depart: Long, vararg main: Contact) {
        val doigt = main.size
        for (n in 0 until 3) {
            val t = depart + 1_000 * n
            val y = 400f + 40 * n
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t, *main, Contact(doigt, 200f, y), index = doigt)
            for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, t + 12 * i, *main, Contact(doigt, 200f + 20 * i, y))
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 60, *main, Contact(doigt, 280f, y), index = doigt)
        }
    }

    private fun assertTraits(message: String, vararg departs: Pair<Float, Float>) {
        assertEquals(message, departs.toList(), traits.map { it.first().x to it.first().y })
        assertTrue("$message : aucune pince", pinces.isEmpty())
        traits.clear()
    }

    @Test
    fun `une main posee qui roule un peu n'empeche pas d'ecrire`() {
        val attendus = arrayOf(200f to 400f, 200f to 440f, 200f to 480f)
        // Un pouce au bord, puis une main au milieu : posés, ils s'écrasent de 5 à 9 dp ; on écrit plus tard.
        listOf(10f to 16f, 10f to 22f, 300f to 306f, 300f to 312f).forEachIndexed { i, (x, roule) ->
            val t = 20_000L * (i + 1)
            envoyer(MotionEvent.ACTION_DOWN, t, Contact(0, x, 800f, 13f))
            envoyer(MotionEvent.ACTION_MOVE, t + 300, Contact(0, roule, 805f, 13f))
            troisTraits(t + 4_000, Contact(0, roule, 805f, 13f))
            envoyer(MotionEvent.ACTION_UP, t + 9_000, Contact(0, roule, 805f, 13f))
            assertTraits("de $x à $roule", *attendus)
        }
        // Posé juste avant le doigt, à la limite de la bande du bord (48 px) : c'est toujours le pouce.
        envoyer(MotionEvent.ACTION_DOWN, 200_000, Contact(0, 46f, 800f, 13f))
        envoyer(MotionEvent.ACTION_MOVE, 200_100, Contact(0, 51f, 803f, 13f))
        troisTraits(200_300, Contact(0, 51f, 803f, 13f))
        envoyer(MotionEvent.ACTION_UP, 209_000, Contact(0, 51f, 803f, 13f))
        assertTraits("à la limite du bord", *attendus)
    }

    @Test
    fun `le pouce se pose au bord et roule pendant que le doigt demarre - le trait est entier`() {
        fun doigt(x: Float) = Contact(0, x, 500f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, doigt(200f))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_050, doigt(200f), Contact(1, 10f, 700f, 13f), index = 1)
        // 5,2 dp en 40 ms : le pouce s'écrase plus vite que le doigt ne part.
        for (i in 1..3) envoyer(MotionEvent.ACTION_MOVE, 1_050L + 12 * i, doigt(200f + 4 * i), Contact(1, 10f + 2 * i, 700f + 5 * i / 3f, 13f))
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 1_130L + 12 * i, doigt(236f + 20 * i), Contact(1, 19f, 706f, 13f))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_200, doigt(316f), Contact(1, 19f, 706f, 13f), index = 0)
        envoyer(MotionEvent.ACTION_UP, 1_900, Contact(1, 19f, 706f, 13f))
        assertEquals(200f to 316f, traits.single().let { it.first().x to it.last().x })
        assertTrue(pinces.isEmpty())
    }

    @Test
    fun `une main large, ou posee en deux points, juste avant le doigt - on ecrit des le premier trait`() {
        val attendus = arrayOf(200f to 400f, 200f to 440f, 200f to 480f)
        // 22 mm : aucun doigt n'est si large.
        val large = Contact(0, 330f, 900f, 22f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, large)
        troisTraits(1_250, large)
        envoyer(MotionEvent.ACTION_UP, 6_000, large)
        assertTraits("main large", *attendus)
        // Le talon de la main et le petit doigt, ensemble : deux contacts qui ne s'écartent pas.
        val main = arrayOf(Contact(0, 330f, 900f, 13f), Contact(1, 420f, 860f, 9f))
        envoyer(MotionEvent.ACTION_DOWN, 20_000, main[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 20_010, *main, index = 1)
        troisTraits(20_300, *main)
        // Un point aussi, une fois la main posée depuis un moment.
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 25_000, *main, Contact(2, 300f, 500f), index = 2)
        envoyer(MotionEvent.ACTION_POINTER_UP, 25_080, *main, Contact(2, 300f, 500f), index = 2)
        envoyer(MotionEvent.ACTION_POINTER_UP, 26_000, *main, index = 1)
        envoyer(MotionEvent.ACTION_UP, 26_010, main[0])
        assertTraits("main en deux points", *attendus, 300f to 500f)
        // La paume (22 mm) et le petit doigt.
        val paume = arrayOf(Contact(0, 330f, 900f, 22f), Contact(1, 420f, 860f, 9f))
        envoyer(MotionEvent.ACTION_DOWN, 40_000, paume[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 40_030, *paume, index = 1)
        troisTraits(40_300, *paume)
        envoyer(MotionEvent.ACTION_POINTER_UP, 46_000, *paume, index = 1)
        envoyer(MotionEvent.ACTION_UP, 46_010, paume[0])
        assertTraits("paume et petit doigt", *attendus)
        // Une paume en deux points presque aussi larges l'un que l'autre.
        for ((n, mm) in listOf(25f to 26f, 18.4f to 13.6f).withIndex()) {
            val t = 60_000L + n * 20_000
            val points = arrayOf(Contact(0, 290f, 900f, mm.first), Contact(1, 350f, 850f, mm.second))
            envoyer(MotionEvent.ACTION_DOWN, t, points[0])
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 20, *points, index = 1)
            troisTraits(t + 380, *points)
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 8_000, *points, index = 1)
            envoyer(MotionEvent.ACTION_UP, t + 8_010, points[0])
            assertTraits("paume de $mm", *attendus)
        }
        // Une main à cheval sur la bande du bord (32 dp = 48 px) : un point dedans, un dehors.
        val bord = arrayOf(Contact(0, 462f, 900f, 10f), Contact(1, 515f, 850f, 12f))
        envoyer(MotionEvent.ACTION_DOWN, 100_000, bord[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 100_020, *bord, index = 1)
        troisTraits(100_300, *bord)
        envoyer(MotionEvent.ACTION_POINTER_UP, 108_000, *bord, index = 1)
        envoyer(MotionEvent.ACTION_UP, 108_010, bord[0])
        assertTraits("à cheval sur le bord", *attendus)
    }

    @Test
    fun `une main etroite posee juste avant le doigt - prise pour une pince une fois, jamais deux`() {
        // Rien ne la distingue d'un doigt (13 mm, 250 ms plus tôt) : le premier geste agrandit la page. Mais elle
        // n'a pas bougé et reste là : c'est la main, et les traits suivants s'écrivent.
        val main = Contact(0, 330f, 900f, 13f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, main)
        troisTraits(1_250, main)
        envoyer(MotionEvent.ACTION_UP, 6_000, main)
        assertEquals(listOf(440f, 480f), traits.map { it.first().y })
        assertEquals("la page est redessinée dès le trait suivant", 1, pincesFinies)
    }

    @Test
    fun `pincer en gardant un doigt immobile, puis reposer l'autre - toujours la pince, rien n'est ecrit`() {
        val fixe = Contact(0, 250f, 700f, 9f)
        envoyer(MotionEvent.ACTION_DOWN, 1_000, fixe)
        troisTraits(1_060, fixe)
        envoyer(MotionEvent.ACTION_UP, 6_000, fixe)
        assertTrue("${traits.size} traits", traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        assertEquals(1, pincesFinies)
    }

    @Test
    fun `pincer depuis les deux bords, un doigt plus vite que l'autre - rien d'ecrit`() {
        fun doigts(i: Int) = arrayOf(Contact(0, 20f + 6 * i, 700f), Contact(1, 520f - 10 * i, 500f))
        envoyer(MotionEvent.ACTION_DOWN, 1_000, doigts(0)[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_040, *doigts(0), index = 1)
        for (i in 1..12) envoyer(MotionEvent.ACTION_MOVE, 1_040L + 12 * i, *doigts(i))
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_220, *doigts(12), index = 0)
        envoyer(MotionEvent.ACTION_UP, 1_240, doigts(12)[1])
        assertTrue("$traits", traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        assertTrue("la page rétrécit", pinces.fold(1f) { f, m -> f * m.facteur } < 0.8f)
    }

    @Test
    fun `un stylet a servi - pincer avec un pouce large agrandit et n'ecrit rien`() {
        unTraitAuStylet()
        var t = 10_000L
        for (pouce in listOf(9f, 11.5f, 12f, 15f)) for (premier in listOf(true, false)) {
            fun doigts(i: Int) = arrayOf(Contact(0, 220f - 8 * i, 500f - 8 * i, if (premier) pouce else 8f), Contact(1, 320f + 8 * i, 600f + 8 * i, if (premier) 8f else pouce))
            envoyer(MotionEvent.ACTION_DOWN, t, doigts(0)[0])
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 60, *doigts(0), index = 1)
            for (i in 1..5) envoyer(MotionEvent.ACTION_MOVE, t + 60 + 16 * i, *doigts(i))
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 160, *doigts(5), index = 0)
            envoyer(MotionEvent.ACTION_UP, t + 180, doigts(5)[1])
            assertTrue("pouce de $pouce mm : $traits", traits.isEmpty())
            assertEquals("pouce de $pouce mm", 1.8f, pinces.fold(1f) { f, m -> f * m.facteur }, 0.01f)
            pinces.clear()
            t += 5_000
        }
        // Deux pouces : aussi. Mais une main posée en deux points, qui roule un peu, n'agrandit rien.
        fun pouces(i: Int) = arrayOf(Contact(0, 220f - 8 * i, 500f, 12f), Contact(1, 320f + 8 * i, 600f, 15f))
        envoyer(MotionEvent.ACTION_DOWN, t, pouces(0)[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 60, *pouces(0), index = 1)
        for (i in 1..6) envoyer(MotionEvent.ACTION_MOVE, t + 60 + 16 * i, *pouces(i))
        envoyer(MotionEvent.ACTION_POINTER_UP, t + 180, *pouces(6), index = 0)
        envoyer(MotionEvent.ACTION_UP, t + 200, pouces(6)[1])
        assertTrue(traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        pinces.clear()
        val main = arrayOf(Contact(0, 330f, 900f, 13f), Contact(1, 420f, 860f, 12f))
        envoyer(MotionEvent.ACTION_DOWN, t + 5_000, main[0])
        envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 5_020, *main, index = 1)
        envoyer(MotionEvent.ACTION_MOVE, t + 5_200, Contact(0, 338f, 904f, 13f), Contact(1, 414f, 862f, 12f))
        envoyer(MotionEvent.ACTION_POINTER_UP, t + 5_300, Contact(0, 338f, 904f, 13f), Contact(1, 414f, 862f, 12f), index = 1)
        envoyer(MotionEvent.ACTION_UP, t + 5_320, Contact(0, 338f, 904f, 13f))
        assertTrue(traits.isEmpty())
        assertTrue("$pinces", pinces.isEmpty())
    }

    @Test
    fun `pendant une pince, un troisieme doigt qui touche l'ecran ne laisse rien`() {
        fun doigts(i: Int) = arrayOf(Contact(0, 220f - 10 * i, 500f), Contact(1, 320f + 10 * i, 600f))
        for ((n, x) in listOf(12f, 300f).withIndex()) {
            val t = 10_000L * (n + 1)
            envoyer(MotionEvent.ACTION_DOWN, t, doigts(0)[0])
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 30, *doigts(0), index = 1)
            for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, t + 30 + 16 * i, *doigts(i))
            // Le pouce de la main qui tient le téléphone touche le bord (puis un troisième doigt, la page), 200 ms.
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 900, *doigts(4), Contact(2, x, 700f), index = 2)
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 1_100, *doigts(4), Contact(2, x, 700f), index = 2)
            for (i in 5..8) envoyer(MotionEvent.ACTION_MOVE, t + 1_100 + 16 * i, *doigts(i))
            // Il revient, et bouge cette fois ; les deux autres se lèvent avant lui.
            envoyer(MotionEvent.ACTION_POINTER_DOWN, t + 1_300, *doigts(8), Contact(2, x, 700f), index = 2)
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 1_320, *doigts(8), Contact(2, x, 700f), index = 1)
            envoyer(MotionEvent.ACTION_POINTER_UP, t + 1_340, doigts(8)[0], Contact(2, x, 700f), index = 0)
            envoyer(MotionEvent.ACTION_MOVE, t + 1_360, Contact(2, x + 60, 700f))
            envoyer(MotionEvent.ACTION_UP, t + 1_380, Contact(2, x + 60, 700f))
            shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(1))
            assertTrue("troisième doigt en $x : $traits", traits.isEmpty())
            assertEquals(n + 1, pincesFinies)
        }
    }

    @Test
    fun `premier doigt dans le blanc, deja en mouvement - la page ne saute pas quand le second se pose`() {
        hote.setOnTouchListener { _, _ -> true }
        envoyer(MotionEvent.ACTION_DOWN, 1_000, Contact(0, 270f, 100f))
        for (i in 1..8) envoyer(MotionEvent.ACTION_MOVE, 1_000L + 12 * i, Contact(0, 270f, 100f + 10 * i))
        fun doigts(i: Int) = arrayOf(Contact(0, 270f, 180f - 5 * i), Contact(1, 300f, 400f + 5 * i))
        envoyer(MotionEvent.ACTION_POINTER_DOWN, 1_110, *doigts(0), index = 1)
        for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 1_110L + 12 * i, *doigts(i))
        val ecart = kotlin.math.hypot(30f, 220f)
        assertEquals("l'écart depuis que les deux sont posés", kotlin.math.hypot(30f, 260f) / ecart, pinces.fold(1f) { f, m -> f * m.facteur }, 0.001f)
        assertEquals("leur milieu n'a pas bougé", 0f, pinces.map { it.dy }.sum(), 0.01f)
        envoyer(MotionEvent.ACTION_POINTER_UP, 1_200, *doigts(4), index = 1)
        envoyer(MotionEvent.ACTION_UP, 1_220, doigts(4)[0])
        assertTrue(traits.isEmpty())
    }

    @Test
    fun `un doigt sur un bouton pose par-dessus la page, l'autre sur la page - une pince, et pas de clic`() {
        val recus = ArrayList<Int>()
        hote.setOnTouchListener { _, ev -> recus.add(ev.actionMasked) }
        saisie.activer(RectF(0f, 200f, 540f, 960f), listOf(RectF(150f, 800f, 390f, 880f)), OutilEncre.STYLO)
        // La pastille « Page entière » d'abord, puis la page ; ensuite dans l'autre ordre.
        pincer(1_000, a = 200f to 840f, b = 330f to 700f)
        assertEquals("le bouton n'a pas été cliqué", listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_CANCEL), recus)
        assertTrue("$traits", traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        pinces.clear()
        pincer(3_000, a = 330f to 700f, b = 200f to 840f)
        assertTrue("$traits", traits.isEmpty())
        assertTrue(pinces.isNotEmpty())
        assertEquals(2, pincesFinies)
        // Un doigt seul sur le bouton est pour lui, du début à la fin, même si la saisie se coupe entre-temps.
        recus.clear()
        envoyer(MotionEvent.ACTION_DOWN, 5_000, Contact(0, 200f, 840f))
        saisie.desactiver()
        envoyer(MotionEvent.ACTION_MOVE, 5_020, Contact(0, 201f, 840f))
        envoyer(MotionEvent.ACTION_UP, 5_040, Contact(0, 201f, 840f))
        assertEquals(listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE, MotionEvent.ACTION_UP), recus)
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
