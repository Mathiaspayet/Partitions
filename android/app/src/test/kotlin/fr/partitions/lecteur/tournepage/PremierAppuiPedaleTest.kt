package fr.partitions.lecteur.tournepage

import android.app.Activity
import android.content.Context
import android.os.Looper
import android.os.SystemClock
import android.view.InputDevice
import android.view.InputEvent
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.Window
import android.view.inputmethod.InputMethodManager
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isFocused
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RoutePedale
import fr.partitions.lecteur.ui.navigation.RouteRecherche
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.lang.reflect.Proxy

/**
 * Le premier appui de pédale après un toucher de l'écran (§12.7) : il doit tourner la page.
 *
 * Android, AVANT de livrer une touche à la fenêtre, quitte le « mode tactile » pour une flèche, Entrée,
 * Espace, Tab, Page suivante… : si aucune vue n'a le focus, il en choisit une et AVALE la touche
 * (`ViewRootImpl.checkForLeavingTouchModeAndConsume`). Les autres tests appellent `dispatchKeyEvent`
 * (ou la vue racine) et ne voient rien : ici, touchers et touches entrent par le vrai `ViewRootImpl`
 * d'Android ([EntreesFenetre]), comme sur la tablette.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class PremierAppuiPedaleTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private val banc = BancPedale()
    private val conteneur get() = banc.conteneur

    /** Les codes que les pédales du commerce envoient, tous concernés par le mode tactile. */
    private val codesDePedale = listOf(
        KeyEvent.KEYCODE_PAGE_DOWN, KeyEvent.KEYCODE_PAGE_UP, KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent.KEYCODE_DPAD_LEFT,
        KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_SPACE, KeyEvent.KEYCODE_ENTER,
        KeyEvent.KEYCODE_MOVE_HOME, KeyEvent.KEYCODE_MOVE_END,
    )

    @Before
    fun preparer() {
        // Une tablette qu'on touche est déjà en mode tactile quand l'appli s'ouvre (Robolectric, non) :
        // Android ne donne alors le focus à aucune vue.
        InstrumentationRegistry.getInstrumentation().setInTouchMode(true)
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(conteneur)
        runBlocking { conteneur.reglages.modifier { it.copy(premierLancementTermine = true) } }
        banc.regler(ReglagesPedale(affectations = codesDePedale.associateWith { ActionPedale.SUIVANTE }, antiRebondMs = 0))
    }

    @After
    fun fermer() {
        InstrumentationRegistry.getInstrumentation().setInTouchMode(false)
        banc.fermer()
    }

    @Test
    fun `apres chaque toucher de l'ecran, le premier appui de pedale arrive et ne compte qu'une fois`() {
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            banc.ouvrirLecteur()
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                assertNull("en mode tactile, Android ne donne le focus à aucune vue. ${entrees.etat()}", activite.window.decorView.findFocus())
                val attendues = mutableListOf<CommandeLecture>()
                for (code in codesDePedale) {
                    // À chaque ligne ajoutée au crayon, un toucher : Android repasse en mode tactile.
                    entrees.effleurer()
                    assertTrue("un toucher met la fenêtre en mode tactile. ${entrees.etat()}", activite.window.decorView.isInTouchMode)
                    entrees.vues.clear()
                    entrees.touche(code)
                    val nom = NomsTouches.nom(code)
                    assertEquals("$nom : touches arrivées à la fenêtre. ${entrees.etat()}", listOf("$nom appui", "$nom relâché"), entrees.vues)
                    attendues += CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)
                    assertEquals("$nom : commandes reçues par le lecteur. ${entrees.etat()}", attendues, banc.recues.toList())
                }
                // Tourner la page ne met en valeur aucun bouton (une image de trop sur liseuse).
                assertNull("aucune vue ne prend le focus", activite.window.decorView.findFocus())
            }
        }
    }

    @Test
    fun `dans le vrai lecteur, le premier appui apres un toucher tourne une page et une seule`() {
        DonneesEssai.remplir(conteneur)
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            conteneur.navigationDemandee.value = RouteLecture(partie = RADETZKY_CLARINETTE)
            attendre(hasTestTag("repere") and hasText("p. 2/3"))
            compose.waitUntil(5_000) { conteneur.bus.ecoute }
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                entrees.effleurer()
                entrees.touche(KeyEvent.KEYCODE_PAGE_DOWN)
                assertEquals("touches arrivées à la fenêtre. ${entrees.etat()}", listOf("Page suivante appui", "Page suivante relâché"), entrees.vues)
            }
            attendre(hasTestTag("repere") and hasText("p. 3/3"))
        }
    }

    /** En scène, un doigt au milieu de la page montre « Aller à » : un bouton, donc une vue prête à prendre le focus. */
    @Test
    fun `en scene, la barre montree au doigt ne mange pas l'appui de pedale qui suit`() {
        DonneesEssai.remplir(conteneur)
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            conteneur.navigationDemandee.value = RouteLecture(setlist = CONCERT_DU_JOUR)
            attendre(hasTestTag("repere") and hasText("1/5 · p. 1/3"))
            runBlocking { conteneur.scene.entrer() }
            val barre = hasTestTag("barre-lecture")
            compose.waitUntil(5_000) { conteneur.etatScene.enScene && compose.onAllNodes(barre).fetchSemanticsNodes().isEmpty() }
            scenario.onActivity { EntreesFenetre(it).toucher(it.window.decorView.width / 2f, it.window.decorView.height / 2f) }
            attendre(barre)
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                entrees.touche(KeyEvent.KEYCODE_PAGE_DOWN)
                assertEquals("touches arrivées à la fenêtre. ${entrees.etat()}", listOf("Page suivante appui", "Page suivante relâché"), entrees.vues)
            }
            attendre(hasTestTag("repere") and hasText("1/5 · p. 2/3"))
            assertTrue(conteneur.etatScene.enScene)
        }
    }

    @Test
    fun `l'ecran d'apprentissage retient le premier appui apres un toucher`() {
        banc.regler(ReglagesPedale())
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            conteneur.navigationDemandee.value = RoutePedale
            attendre(hasTestTag("ecran:Pédale et tourne-page"))
            banc.recepteur.commencerApprentissage(ActionPedale.SUIVANTE)
            scenario.onActivity { EntreesFenetre(it).apply { effleurer(); touche(KeyEvent.KEYCODE_DPAD_RIGHT) } }
            assertEquals(ToucheApprise(KeyEvent.KEYCODE_DPAD_RIGHT, ActionPedale.SUIVANTE, null), banc.recepteur.apprentissageEnCours.value?.apprise)
        }
    }

    @Test
    fun `une activite recreee garde le premier appui`() {
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            scenario.recreate()
            attendreBibliotheque()
            banc.ouvrirLecteur()
            scenario.onActivity { EntreesFenetre(it).apply { effleurer(); touche(KeyEvent.KEYCODE_PAGE_DOWN) } }
            assertEquals(1, banc.recues.size)
        }
    }

    @Test
    fun `la saisie garde son focus, et la pedale marche des que le champ est ferme`() {
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            assertFalse("aucun clavier à l'ouverture", clavierVisible())
            conteneur.navigationDemandee.value = RouteRecherche
            // Le champ de recherche prend le focus tout seul et ouvre le clavier : rien ne doit le lui voler.
            attendre(hasTestTag("recherche") and isFocused())
            assertTrue("le champ de recherche ouvre le clavier", clavierVisible())
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                entrees.effleurer()
                entrees.touche(KeyEvent.KEYCODE_A)
                entrees.touche(KeyEvent.KEYCODE_SPACE)
                entrees.touche(KeyEvent.KEYCODE_B)
            }
            compose.waitForIdle()
            compose.onNodeWithTag("recherche").assertIsFocused()
            attendre(hasTestTag("recherche") and texteSaisi("a b"))

            // Écran fermé au doigt : plus aucun champ, plus de focus. Le premier appui de pédale arrive quand même.
            scenario.onActivity { EntreesFenetre(it).effleurer() }
            compose.onNodeWithTag("recherche").assertIsFocused()
            compose.onNodeWithContentDescription("Retour").performClick()
            attendreBibliotheque()
            compose.waitForIdle()
            banc.ouvrirLecteur()
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                assertNull("le champ fermé, plus aucune vue n'a le focus. ${entrees.etat()}", activite.window.decorView.findFocus())
                entrees.touche(KeyEvent.KEYCODE_PAGE_DOWN)
                assertEquals("commandes reçues après la fermeture du champ. ${entrees.etat()}", 1, banc.recues.size)
            }
            compose.waitForIdle()
            assertFalse("la pédale n'ouvre jamais le clavier", clavierVisible())
        }
    }

    @Test
    fun `un champ touche du doigt se remplit normalement, meme juste apres un appui de pedale`() {
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            conteneur.navigationDemandee.value = RouteAppairage()
            attendre(hasTestTag("appairage:adresse"))
            val adresse = compose.onNodeWithTag("appairage:adresse").fetchSemanticsNode().boundsInRoot.center
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                entrees.effleurer()
                entrees.touche(KeyEvent.KEYCODE_PAGE_DOWN)
            }
            assertFalse("la pédale n'ouvre jamais le clavier", clavierVisible())
            scenario.onActivity { EntreesFenetre(it).toucher(adresse.x, adresse.y) }
            attendre(hasTestTag("appairage:adresse") and isFocused())
            assertTrue("le champ touché ouvre le clavier", clavierVisible())
            // Clavier physique : on écrit, puis Tab passe au champ suivant.
            scenario.onActivity { activite ->
                val entrees = EntreesFenetre(activite)
                entrees.touche(KeyEvent.KEYCODE_N)
                entrees.touche(KeyEvent.KEYCODE_A)
                entrees.touche(KeyEvent.KEYCODE_S)
                entrees.touche(KeyEvent.KEYCODE_TAB)
            }
            attendre(hasTestTag("appairage:adresse") and texteSaisi("http://nas"))
            attendre(hasTestTag("appairage:code") and isFocused())
        }
    }

    @Test
    fun `sans lecteur, Tab et les fleches d'un clavier physique parcourent toujours l'ecran`() {
        // Aucune touche apprise : l'essai de la pédale, sur cet écran, prendrait les flèches.
        banc.regler(ReglagesPedale())
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendreBibliotheque()
            for (code in listOf(KeyEvent.KEYCODE_TAB, KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_DPAD_LEFT)) {
                conteneur.navigationDemandee.value = RoutePedale
                attendre(hasTestTag("ecran:Pédale et tourne-page"))
                scenario.onActivity { activite ->
                    val entrees = EntreesFenetre(activite)
                    entrees.effleurer()
                    entrees.touche(code)
                    assertNotNull("${NomsTouches.nom(code)} donne le focus à l'écran. ${entrees.etat()}", activite.window.decorView.findFocus())
                }
                attendre(isFocused())
                val premier = elementFocalise()
                scenario.onActivity { EntreesFenetre(it).touche(KeyEvent.KEYCODE_TAB) }
                compose.waitUntil(5_000) { elementFocalise() != premier }
                compose.onNodeWithContentDescription("Retour").performClick()
                attendreBibliotheque()
            }
        }
    }

    /** La bibliothèque chargée, avec ses boutons (tant qu'elle écrit « Chargement… », rien ne peut prendre le focus). */
    private fun attendreBibliotheque() = attendre(hasTestTag("rubrique:accueil"))

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun elementFocalise(): Int? = compose.onAllNodes(isFocused()).fetchSemanticsNodes().firstOrNull()?.id

    private fun texteSaisi(texte: String) = SemanticsMatcher("texte saisi « $texte »") {
        it.config.getOrNull(SemanticsProperties.EditableText)?.text == texte
    }

    private fun clavierVisible(): Boolean {
        val clavier = ApplicationProvider.getApplicationContext<Context>().getSystemService(InputMethodManager::class.java)
        return shadowOf(clavier).isSoftInputVisible
    }
}

/**
 * Envoie touchers et touches par le vrai `ViewRootImpl` de la fenêtre, comme le fait Android (toutes les
 * étapes : mode tactile, clavier, fenêtre, activité, puis déplacement du focus). À utiliser sur le fil
 * principal. [vues] : les touches arrivées à la fenêtre, dans l'ordre.
 */
internal class EntreesFenetre(private val activite: Activity) {
    val vues = mutableListOf<String>()
    private val racine: View = activite.window.decorView

    init {
        val origine = activite.window.callback
        activite.window.callback = Proxy.newProxyInstance(Window.Callback::class.java.classLoader, arrayOf(Window.Callback::class.java)) { _, methode, args ->
            val evenement = args?.firstOrNull()
            if (methode.name == "dispatchKeyEvent" && evenement is KeyEvent) {
                vues += NomsTouches.nom(evenement.keyCode) + if (evenement.action == KeyEvent.ACTION_DOWN) " appui" else " relâché"
            }
            if (args == null) methode.invoke(origine) else methode.invoke(origine, *args)
        } as Window.Callback
    }

    /** Le doigt se pose puis Android annule le geste : le mode tactile est pris, aucun bouton n'est appuyé. */
    fun effleurer() = doigt(racine.width / 2f, racine.height / 2f, MotionEvent.ACTION_CANCEL)

    /** Un vrai toucher court (en pixels de la fenêtre). */
    fun toucher(x: Float, y: Float) = doigt(x, y, MotionEvent.ACTION_UP)

    private fun doigt(x: Float, y: Float, fin: Int) {
        val t = SystemClock.uptimeMillis()
        for (action in listOf(MotionEvent.ACTION_DOWN, fin)) {
            envoyer(MotionEvent.obtain(t, t, action, x, y, 0).apply { source = InputDevice.SOURCE_TOUCHSCREEN })
        }
    }

    /** Un appui puis un relâchement. */
    fun touche(code: Int) {
        val t = SystemClock.uptimeMillis()
        envoyer(KeyEvent(t, t, KeyEvent.ACTION_DOWN, code, 0))
        envoyer(KeyEvent(t, t + 60, KeyEvent.ACTION_UP, code, 0))
    }

    private fun envoyer(evenement: InputEvent) {
        val racineAndroid = View::class.java.getMethod("getViewRootImpl").invoke(racine)
        racineAndroid.javaClass.getMethod("dispatchInputEvent", InputEvent::class.java).invoke(racineAndroid, evenement)
        shadowOf(Looper.getMainLooper()).idle()
    }

    fun etat() = "Mode tactile : ${racine.isInTouchMode} ; focus de la fenêtre : ${activite.hasWindowFocus()} ; " +
        "vue qui a le focus : ${racine.findFocus()} ; touches vues par la fenêtre : $vues"
}
