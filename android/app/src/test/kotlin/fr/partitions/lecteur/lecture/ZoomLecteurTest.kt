package fr.partitions.lecteur.lecture

import android.os.SystemClock
import android.view.InputDevice
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import androidx.activity.ComponentActivity
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.annotations.LocalFabriqueSaisie
import fr.partitions.lecteur.annotations.Outil
import fr.partitions.lecteur.annotations.SaisieJetpackInk
import fr.partitions.lecteur.annotations.ServiceAnnotations
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import kotlin.math.abs

/**
 * Agrandir la page dans le vrai lecteur (§12.5, §12.8), sur un téléphone tenu droit, au doigt : de vrais
 * MotionEvent, donnés à la vue de l'activité comme le fait Android. Ils passent donc par la couche de saisie
 * puis, si elle n'en veut pas, par l'écran Compose.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w360dp-h780dp-port-hdpi")
class ZoomLecteurTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private lateinit var essai: ConteneurEssai
    private val service get() = ServiceAnnotations.de(essai.conteneur)

    /** Compte les nettoyages e-ink demandés : un par écran redessiné. */
    private val temoin = object : Rafraichisseur {
        var pages = 0
        override fun pageTournee(vue: View) {
            pages++
        }
        override fun menuFerme(vue: View) = Unit
        override fun nettoyer(vue: View) = Unit
    }

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    // --- Les doigts ---

    private var temps = 0L

    private fun envoyer(action: Int, vararg doigts: Pair<Int, Offset>, index: Int = 0, outil: Int = MotionEvent.TOOL_TYPE_FINGER, apres: Long = 12) {
        temps = maxOf(temps + apres, SystemClock.uptimeMillis())
        val proprietes = doigts.map { (i, _) -> MotionEvent.PointerProperties().apply { id = i; toolType = outil } }
        val coordonnees = doigts.map { (_, o) -> MotionEvent.PointerCoords().apply { x = o.x; y = o.y; pressure = 0.6f; touchMajor = 60f } }
        val complete = action or (index shl MotionEvent.ACTION_POINTER_INDEX_SHIFT)
        val ev = MotionEvent.obtain(
            temps, temps, complete, doigts.size, proprietes.toTypedArray(), coordonnees.toTypedArray(), 0, 0, 1f, 1f, 0, 0,
            InputDevice.SOURCE_TOUCHSCREEN, 0,
        )
        compose.runOnUiThread { compose.activity.findViewById<ViewGroup>(android.R.id.content).dispatchTouchEvent(ev) }
        ev.recycle()
        compose.waitForIdle()
    }

    /** Deux doigts posés autour de `centre`, qui s'écartent de `facteur` et se déplacent de `glisse`. */
    private fun pincer(centre: Offset, facteur: Float, glisse: Offset = Offset.Zero, pendant: () -> Unit = {}) {
        val demi = if (facteur >= 1f) Offset(45f, 45f) else Offset(130f, 130f)
        fun doigts(i: Int): Array<Pair<Int, Offset>> {
            val c = centre + glisse * (i / 8f)
            val d = demi * (1f + (facteur - 1f) * i / 8f)
            return arrayOf(0 to c - d, 1 to c + d)
        }
        envoyer(MotionEvent.ACTION_DOWN, doigts(0)[0], apres = 400)
        envoyer(MotionEvent.ACTION_POINTER_DOWN, *doigts(0), index = 1)
        for (i in 1..8) envoyer(MotionEvent.ACTION_MOVE, *doigts(i))
        pendant()
        envoyer(MotionEvent.ACTION_POINTER_UP, *doigts(8), index = 1)
        envoyer(MotionEvent.ACTION_UP, doigts(8)[0])
    }

    private fun glisser(de: Offset, a: Offset) {
        envoyer(MotionEvent.ACTION_DOWN, 0 to de, apres = 400)
        for (i in 1..10) envoyer(MotionEvent.ACTION_MOVE, 0 to de + (a - de) * (i / 10f))
        envoyer(MotionEvent.ACTION_UP, 0 to a)
    }

    private fun toucher(o: Offset) {
        envoyer(MotionEvent.ACTION_DOWN, 0 to o, apres = 400)
        envoyer(MotionEvent.ACTION_UP, 0 to o, apres = 60)
    }

    // --- L'écran ---

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun attendreAbsent(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isEmpty() }

    private fun present(repere: String) = compose.onAllNodes(hasTestTag(repere)).fetchSemanticsNodes().isNotEmpty()

    private fun repere(texte: String) = attendre(hasTestTag("repere") and hasText(texte))

    private fun cadre(repere: String): Rect = compose.onNodeWithTag(repere).fetchSemanticsNode().boundsInRoot

    private fun pastille(texte: String) = attendre(hasText("$texte\u00A0% · Page entière"))

    private fun ouvrir(route: RouteLecture = RouteLecture(partie = RADETZKY_CLARINETTE), profil: ProfilEcran = ProfilEcran.CLASSIQUE) {
        // La vraie saisie, sans son moteur de rendu natif : ce sont ses touchers qui comptent ici.
        val saisie = { SaisieJetpackInk({ essai.conteneur.reglagesActuels.value.styletSeulement }, service::styleEncre, utiliserInk = false, stylet = service.stylet) }
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalFabriqueSaisie provides saisie) {
                ThemePartitions(profil) { EcranLecture(route, NavigateurInerte, temoin) }
            }
        }
        attendre(hasTestTag("pages"))
        repere("p. 2/3")
    }

    /** La barre d'outils, montrée à l'ouverture, s'efface d'un toucher au milieu. */
    private fun cacherBarre() {
        toucher(Offset(270f, 585f))
        attendreAbsent(hasTestTag("barre-lecture"))
    }

    private fun annoter(outil: String? = null) {
        if (!present("barre-lecture")) toucher(Offset(270f, 585f))
        compose.onNodeWithText("Annoter").performClick()
        attendre(hasTestTag("barre-annotations"))
        if (outil != null) {
            compose.onNodeWithTag("outil-$outil").performScrollTo().performClick()
            compose.waitForIdle()
        }
    }

    private fun terminer() {
        attendre(hasTestTag("terminer"))
        compose.onNodeWithTag("terminer").performClick()
        compose.waitForIdle()
    }

    private fun annotations(): List<AnnotationLocale> =
        runBlocking { essai.conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first() }.filter { it.page == 1 }

    /** L'annotation posée par `geste`. */
    private fun posee(geste: () -> Unit): AnnotationLocale {
        val avant = annotations().map { it.uuid }.toSet()
        geste()
        compose.waitUntil(10_000) { annotations().any { it.uuid !in avant } }
        compose.waitForIdle()
        return annotations().single { it.uuid !in avant }
    }

    private fun image() = compose.onNodeWithTag("pages").captureToImage().asAndroidBitmap()

    private fun differentes(a: android.graphics.Bitmap, b: android.graphics.Bitmap, depuis: Int = 0): Int {
        var n = 0
        for (y in depuis until a.height step 5) for (x in 0 until a.width step 5) if (a.getPixel(x, y) != b.getPixel(x, y)) n++
        return n
    }

    // --- Lecture ---

    @Test
    fun `page agrandie - un doigt la deplace, un toucher tourne, la pastille la remet entiere`() {
        ouvrir()
        cacherBarre()
        val entiere = image()
        assertFalse(present("pastille-zoom"))
        pincer(Offset(270f, 585f), 2f)
        pastille("200")
        val agrandie = image()
        assertTrue(differentes(entiere, agrandie) > 300)
        // Un glissement qui aurait tourné la page la déplace seulement ; dans l'autre sens, elle revient.
        glisser(Offset(450f, 600f), Offset(150f, 600f))
        repere("p. 2/3")
        pastille("200")
        assertTrue(differentes(agrandie, image()) > 300)
        // Un toucher à droite tourne la page, agrandissement gardé ; à gauche, on revient.
        toucher(Offset(515f, 600f))
        repere("p. 3/3")
        pastille("200")
        toucher(Offset(20f, 600f))
        repere("p. 2/3")
        // La pédale aussi (même bus que tous les tourne-page).
        compose.onNodeWithTag("pastille-zoom").performClick()
        attendreAbsent(hasTestTag("pastille-zoom"))
        assertEquals("exactement la page d'avant", 0, differentes(entiere, image()))
        // Page entière : le même glissement tourne la page, comme toujours.
        glisser(Offset(450f, 600f), Offset(150f, 600f))
        repere("p. 3/3")
    }

    @Test
    fun `pincer jusqu'au bout remet la page entiere, et ne tourne rien`() {
        ouvrir()
        val entiere = image()
        pincer(Offset(270f, 585f), 1.6f)
        pastille("160")
        pincer(Offset(270f, 585f), 0.3f)
        attendreAbsent(hasTestTag("pastille-zoom"))
        repere("p. 2/3")
        assertEquals(0, differentes(entiere, image()))
        assertTrue("la barre n'a pas bougé", present("barre-lecture"))
    }

    @Test
    fun `sans pincer - les boutons du panneau Page`() {
        ouvrir()
        compose.onNodeWithText("Page").performClick()
        attendre(hasTestTag("panneau-page"))
        compose.onNodeWithTag("zoom-plus").performClick()
        compose.onNodeWithTag("zoom-plus").performClick()
        attendre(hasTestTag("zoom-pourcent") and hasText("150\u00A0%"))
        compose.onNodeWithTag("zoom-moins").performClick()
        pastille("125")
        compose.onNodeWithTag("zoom-moins").performClick()
        attendreAbsent(hasTestTag("pastille-zoom"))
        attendre(hasTestTag("zoom-pourcent") and hasText("100\u00A0%"))
    }

    @Test
    fun `un lien de saut marche sous le doigt, page agrandie`() {
        runBlocking {
            essai.conteneur.ecritures.creerAnnotation(
                RADETZKY_CLARINETTE, 1, "lien",
                buildJsonObject {
                    put("x", 0.4); put("y", 0.45); put("largeur", 0.2); put("hauteur", 0.1)
                    put("cible_page", 0); put("cible_y", 0.0); put("libelle", "D.S.")
                },
            )
        }
        ouvrir()
        compose.waitUntil(10_000) { annotations().any { it.type == "lien" } }
        compose.waitForIdle()
        // Le lien est au milieu de la page ; agrandie autour de son coin, il vient à gauche, là où l'on tournerait.
        pincer(Offset(400f, 585f), 2.5f)
        pastille("250")
        toucher(Offset(60f, 585f))
        repere("p. 1/3")
        attendre(hasTestTag("retour-lien"))
        pastille("250")
    }

    @Test
    fun `en scene, deux doigts ne changent rien, et y entrer remet la page entiere`() {
        ouvrir()
        cacherBarre()
        val entiere = image()
        pincer(Offset(270f, 585f), 2f)
        pastille("200")
        runBlocking { essai.conteneur.scene.entrer() }
        attendreAbsent(hasTestTag("pastille-zoom"))
        compose.waitForIdle()
        val scene = image()
        // L'indicateur de scène est en haut : le reste est la page d'avant, exactement.
        assertEquals(0, differentes(entiere, scene, depuis = 200))
        pincer(Offset(270f, 585f), 2f)
        assertFalse(present("pastille-zoom"))
        assertEquals(0, differentes(scene, image()))
        repere("p. 2/3")
    }

    @Test
    fun `liseuse - rien ne bouge sous les doigts, un seul redessin quand ils se levent`() {
        ouvrir(profil = ProfilEcran.EINK)
        val entiere = image()
        pincer(Offset(270f, 585f), 2f) {
            assertEquals("aucune image intermédiaire", 0, differentes(entiere, image()))
            assertFalse(present("pastille-zoom"))
        }
        pastille("200")
        compose.waitForIdle()
        assertEquals(1, temoin.pages)
        assertTrue(differentes(entiere, image()) > 300)
        glisser(Offset(300f, 700f), Offset(200f, 500f))
        compose.waitUntil(10_000) { temoin.pages == 2 }
        toucher(Offset(515f, 600f))
        repere("p. 3/3")
        compose.waitUntil(10_000) { temoin.pages == 3 }
    }

    // --- Annotation ---

    private fun point(a: AnnotationLocale, i: Int): Offset =
        (a.dessin["points"] as JsonArray)[i].jsonArray.let { Offset(it[0].jsonPrimitive.double.toFloat(), it[1].jsonPrimitive.double.toFloat()) }

    private fun assertProche(attendu: Offset, trouve: Offset, tolerance: Float = 0.002f) =
        assertTrue("$attendu ≠ $trouve", abs(attendu.x - trouve.x) < tolerance && abs(attendu.y - trouve.y) < tolerance)

    /** Où tombe un point de l'écran « page entière » après une pince de `facteur` autour de `centre`. */
    private fun agrandi(p: Offset, centre: Offset, facteur: Float) = centre + (p - centre) * facteur

    @Test
    fun `en annotant - deux doigts agrandissent sans rien ecrire, un doigt ecrit exactement dessous`() {
        ouvrir()
        annoter()
        val a = Offset(240f, 560f)
        val b = Offset(310f, 590f)
        val entier = posee { glisser(a, b) }
        val centre = Offset(280f, 580f)
        val nombre = annotations().size
        pincer(centre, 2.5f)
        pastille("250")
        assertEquals("ni trait ni point", nombre, annotations().size)
        // Le même endroit de la musique, à 250 %.
        val agrandi = posee { glisser(agrandi(a, centre, 2.5f), agrandi(b, centre, 2.5f)) }
        assertProche(point(entier, 0), point(agrandi, 0))
        val fin = (agrandi.dessin["points"] as JsonArray).size - 1
        assertProche(point(entier, (entier.dessin["points"] as JsonArray).size - 1), point(agrandi, fin))
        assertEquals("même épaisseur enregistrée", entier.dessin["epaisseur"], agrandi.dessin["epaisseur"])
        assertEquals("trait en cours : à l'échelle de la page", 2.5f, service.styleEncre(fr.partitions.lecteur.commun.OutilEncre.STYLO).largeurPx / largeurEntiere(), 0.05f)
        // Un point posé, un second doigt pendant un trait : comme à la page entière.
        posee { toucher(agrandi(Offset(300f, 560f), centre, 2.5f)) }
        val trait = posee {
            envoyer(MotionEvent.ACTION_DOWN, 0 to Offset(200f, 500f), apres = 400)
            envoyer(MotionEvent.ACTION_MOVE, 0 to Offset(230f, 500f))
            envoyer(MotionEvent.ACTION_POINTER_DOWN, 0 to Offset(230f, 500f), 1 to Offset(400f, 700f), index = 1)
            for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 0 to Offset(230f + 20 * i, 500f), 1 to Offset(400f + 10 * i, 700f))
            envoyer(MotionEvent.ACTION_POINTER_UP, 0 to Offset(310f, 500f), 1 to Offset(440f, 700f), index = 1)
            envoyer(MotionEvent.ACTION_UP, 0 to Offset(330f, 500f))
        }
        assertTrue("jusqu'au bout", point(trait, (trait.dessin["points"] as JsonArray).size - 1).x - point(trait, 0).x > 0.07f)
        pastille("250")
        // La pastille se touche pendant qu'on écrit, sans rien écrire dessous.
        val n = annotations().size
        toucher(cadre("pastille-zoom").center)
        attendreAbsent(hasTestTag("pastille-zoom"))
        assertEquals(n, annotations().size)
        assertEquals(Outil.STYLO, service.choix.value.outil)
    }

    private fun largeurEntiere(): Float {
        toucher(cadre("pastille-zoom").center)
        attendreAbsent(hasTestTag("pastille-zoom"))
        val largeur = service.styleEncre(fr.partitions.lecteur.commun.OutilEncre.STYLO).largeurPx
        pincer(Offset(280f, 580f), 2.5f)
        pastille("250")
        return largeur
    }

    @Test
    fun `gomme, symbole, texte - deux doigts ne posent ni n'effacent rien, un doigt tombe juste`() {
        ouvrir()
        annoter()
        val centre = Offset(280f, 580f)
        val cible = Offset(230f, 560f)
        val trait = posee { glisser(cible, cible + Offset(60f, 0f)) }
        compose.onNodeWithTag("outil-symbole").performScrollTo().performClick()
        compose.waitForIdle()
        val entier = posee { toucher(cible + Offset(0f, 60f)) }
        val nombre = annotations().size
        pincer(centre, 2f)
        pastille("200")
        assertEquals("aucun symbole", nombre, annotations().size)
        val agrandi = posee { toucher(agrandi(cible + Offset(0f, 60f), centre, 2f)) }
        for (axe in listOf("x", "y")) {
            assertEquals(entier.dessin[axe]!!.jsonPrimitive.double, agrandi.dessin[axe]!!.jsonPrimitive.double, 0.002)
        }
        // Texte : deux doigts n'ouvrent pas le formulaire.
        compose.onNodeWithTag("outil-texte").performScrollTo().performClick()
        pincer(centre, 1f, glisse = Offset(30f, 20f))
        assertNull(service.demande.value)
        pincer(centre, 1f, glisse = Offset(-30f, -20f))
        // Gomme : la pince passe sur le trait sans l'effacer, un doigt l'efface.
        compose.onNodeWithTag("outil-gomme").performScrollTo().performClick()
        pincer(agrandi(cible + Offset(30f, 0f), centre, 2f) + Offset(45f, 45f), 1f, glisse = Offset(0f, 12f))
        compose.waitForIdle()
        assertTrue(annotations().any { it.uuid == trait.uuid })
        pincer(centre, 1f, glisse = Offset(0f, -12f))
        toucher(agrandi(cible + Offset(30f, 0f), centre, 2f))
        compose.waitUntil(10_000) { annotations().none { it.uuid == trait.uuid } }
        assertEquals("elle seule", nombre, annotations().size)
    }

    @Test
    fun `en annotant, la page agrandie s'amene entierement hors des barres, et les bords restent reserves`() {
        ouvrir()
        annoter()
        val formes = cadre("barre-commandes") to cadre("barre-annotations")
        pincer(Offset(270f, 585f), 2f)
        pastille("200")
        assertEquals("les barres ne changent pas de forme", formes, cadre("barre-commandes") to cadre("barre-annotations"))
        assertEquals("au milieu, la page passe dessous", 0f, cadre("calque-entree").top, 0.5f)
        // Deux doigts tirent la page vers le bas, puis vers le haut, aussi loin qu'elle va.
        repeat(5) { pincer(Offset(270f, 500f), 1f, glisse = Offset(0f, 300f)) }
        assertEquals("le début de la page, juste sous les commandes", formes.first.bottom, cadre("calque-entree").top, 1f)
        repeat(8) { pincer(Offset(270f, 800f), 1f, glisse = Offset(0f, -300f)) }
        assertEquals("la fin de la page, juste au-dessus des outils", formes.second.top, cadre("calque-entree").bottom, 1f)
        assertTrue("la pastille au-dessus des outils", cadre("pastille-zoom").bottom <= formes.second.top)
        assertEquals("rien n'a été écrit", 0, annotations().count { it.type == "stylo" && it.enAttente })
        // Android garde à l'appli les 200 dp de bord où l'on écrit, où que soit la page.
        val bords = bords()
        assertEquals(300, bords.height())
        assertTrue("$bords", bords.top >= 0 && bords.bottom <= 1170)
        glisser(Offset(200f, 900f), Offset(300f, 900f))
        compose.waitForIdle()
        assertEquals("la bande suit la main", 900f, bords().exactCenterY(), 2f)
        // La page suivante arrive en haut, sous les commandes.
        compose.onNodeWithTag("page-suivante").performClick()
        compose.waitUntil(20_000) { present("calque-entree") && abs(cadre("calque-entree").top - formes.first.bottom) < 1f }
        pastille("200")
        // « Terminer » : la page reste agrandie.
        terminer()
        repere("p. 3/3")
        pastille("200")
    }

    @Test
    fun `stylet seulement - le doigt deplace la page agrandie pendant qu'on annote, et la tourne d'un toucher`() {
        runBlocking { essai.conteneur.reglages.modifier { it.copy(styletSeulement = true) } }
        compose.waitUntil(5_000) { essai.conteneur.reglagesActuels.value.styletSeulement }
        ouvrir()
        annoter()
        pincer(Offset(270f, 585f), 2f)
        pastille("200")
        val avant = image()
        glisser(Offset(300f, 600f), Offset(200f, 500f))
        assertTrue(differentes(avant, image()) > 300)
        // Le stylet, lui, écrit : à la même échelle.
        posee {
            envoyer(MotionEvent.ACTION_DOWN, 0 to Offset(200f, 500f), outil = MotionEvent.TOOL_TYPE_STYLUS, apres = 400)
            for (i in 1..4) envoyer(MotionEvent.ACTION_MOVE, 0 to Offset(200f + 20 * i, 500f), outil = MotionEvent.TOOL_TYPE_STYLUS)
            envoyer(MotionEvent.ACTION_UP, 0 to Offset(280f, 500f), outil = MotionEvent.TOOL_TYPE_STYLUS)
        }
        temps += 1_000 // juste après le stylet, un doigt serait la paume
        toucher(Offset(515f, 600f))
        terminer()
        repere("p. 3/3")
        pastille("200")
    }

    private fun bords(): android.graphics.Rect {
        fun chercher(v: View): List<android.graphics.Rect> =
            v.systemGestureExclusionRects + ((v as? ViewGroup)?.let { g -> (0 until g.childCount).flatMap { chercher(g.getChildAt(it)) } } ?: emptyList())
        return chercher(compose.activity.window.decorView).single()
    }
}
