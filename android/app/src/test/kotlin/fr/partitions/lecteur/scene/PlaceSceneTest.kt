package fr.partitions.lecteur.scene

import android.view.View
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.lecture.EcranLecture
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** La place lue en scène : texte, lecture tolérante d'un réglage abîmé. */
class PlaceSceneTexteTest {
    @Test
    fun `description d'une place en setlist et hors setlist`() {
        val setlist = PlaceScene(setlist = "s", element = "e4", position = 1, titre = "Concert de Noël", repere = "3/5", morceau = "Carmen – Prélude", page = 2)
        assertEquals("Concert de Noël – 3/5 Carmen – Prélude, p. 2", setlist.description())
        assertEquals(RouteLecture(setlist = "s", element = "e4", position = 1), setlist.route())
        assertEquals("Marche de Radetzky, p. 3", PlaceScene(partie = "p", position = 2, titre = "Marche de Radetzky", page = 3).description())
        // Page spéciale (pause) : ni page ni morceau.
        assertEquals("Concert de Noël – 3/7", PlaceScene(setlist = "s", element = "e3", titre = "Concert de Noël", repere = "3/7").description())
    }

    @Test
    fun `une place illisible ou vide n'est pas proposee`() {
        val p = PlaceScene(setlist = "s", element = "e4", position = 1, titre = "Concert")
        assertEquals(p, PlaceScene.lire(p.encoder()))
        assertNull(PlaceScene.lire(null))
        assertNull(PlaceScene.lire(""))
        assertNull(PlaceScene.lire("{pas du json"))
        assertNull(PlaceScene.lire("{}"))
    }
}

/**
 * En scène, la place lue est gardée dans DataStore (même délai de 3 s que la position L11), et
 * effacée en sortant de scène ; hors scène, rien n'est écrit.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class PlaceSceneLecteurTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer().also { DonneesEssai.remplir(it.conteneur) }
    private val conteneur get() = essai.conteneur

    private object SansRafraichir : Rafraichisseur {
        override fun pageTournee(vue: View) = Unit
        override fun menuFerme(vue: View) = Unit
        override fun nettoyer(vue: View) = Unit
    }

    @After
    fun fermer() = essai.fermer()

    private fun place(): PlaceScene? = runBlocking { PlaceScene.lire(conteneur.reglages.fluxModule(ControleurScene.CLE_PLACE, "").first()) }

    private fun repere(texte: String) =
        compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("repere") and hasText(texte)).fetchSemanticsNodes().isNotEmpty() }

    @Test
    fun `en scene la place est gardee, hors scene rien, et la sortie l'efface`() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR), NavigateurInerte, SansRafraichir) }
            }
        }
        repere("1/5 · p. 1/3")
        compose.onNodeWithText("Aller à").performClick()
        compose.waitUntil(5_000) { compose.onAllNodes(hasTestTag("panneau-aller_a")).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Carmen – Prélude").performClick()
        repere("3/5 · p. 1/3")
        // Hors scène : rien n'est gardé (la setlist reprend au début, comme prévu par §12.6).
        Thread.sleep(3_500)
        compose.waitForIdle()
        assertNull(place())

        runBlocking { conteneur.scene.entrer() }
        compose.onNodeWithTag("pages").performTouchInput { click(Offset(width * 0.95f, height * 0.5f)) }
        repere("3/5 · p. 2/3")
        val attendue = PlaceScene(
            setlist = CONCERT_DU_JOUR, element = "e4", position = 1,
            titre = "Concert de Noël", repere = "3/5", morceau = "Carmen – Prélude", page = 2,
        )
        val limite = System.currentTimeMillis() + 8_000
        while (place() != attendue && System.currentTimeMillis() < limite) {
            compose.waitForIdle()
            Thread.sleep(50)
        }
        assertEquals(attendue, place())

        runBlocking { conteneur.scene.sortir() }
        assertNull("la sortie de scène efface la place", place())
    }
}

/**
 * Relancée en pleine scène : l'appli ne rouvre JAMAIS le lecteur toute seule (une page qui ferait
 * planter l'appli la ferait replanter à chaque lancement) ; la bibliothèque propose « Reprendre », qui
 * rouvre la setlist au même morceau et à la même page.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class PlaceSceneRelanceTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private val essai = ConteneurEssai.creer()
    private val conteneur get() = essai.conteneur

    @After
    fun fermer() = essai.fermer()

    private fun present(tag: String) = compose.onAllNodes(hasTestTag(tag), useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun `relancee en scene - la bibliotheque propose de reprendre, au meme morceau et a la meme page`() {
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(conteneur)
        DonneesEssai.remplir(conteneur)
        val place = PlaceScene(
            setlist = CONCERT_DU_JOUR, element = "e4", position = 1,
            titre = "Concert de Noël", repere = "3/5", morceau = "Carmen – Prélude", page = 2,
        )
        runBlocking {
            conteneur.reglages.modifier { it.copy(premierLancementTermine = true, modeScene = true) }
            conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, conteneur.horloges.maintenant().minusSeconds(1_800).toEpochMilli().toString())
            conteneur.reglages.ecrireModule(ControleurScene.CLE_PLACE, place.encoder())
        }
        ActivityScenario.launch(ActivitePrincipale::class.java).use {
            compose.waitUntil(10_000) { present("ecran:Bibliothèque") }
            compose.waitUntil(10_000) { present("reprendre-scene") }
            assertTrue("le lecteur ne s'ouvre pas tout seul", !present("ecran:Lecture"))
            compose.onNodeWithText("Reprendre : Concert de Noël – 3/5 Carmen – Prélude, p. 2").assertExists()
            compose.onNodeWithTag("reprendre-scene").performClick()
            compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("repere") and hasText("3/5 · p. 2/3")).fetchSemanticsNodes().isNotEmpty() }
            assertTrue(conteneur.etatScene.enScene)
        }
    }
}
