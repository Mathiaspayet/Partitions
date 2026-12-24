package fr.partitions.lecteur.scene

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isEnabled
import androidx.compose.ui.test.isNotEnabled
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
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config

/**
 * Hors du lecteur, la scène se voit et se quitte (§12.10) : après une relance de l'appli en pleine
 * scène, on arrive dans la bibliothèque toujours en scène (synchro arrêtée). Un repère « Mode scène »
 * le dit, avec la même sortie que dans le lecteur (appui de 2 s), et l'écran Synchronisation explique
 * pourquoi son bouton est grisé.
 */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class RepereSceneTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private val essai = ConteneurEssai.creer()
    private val conteneur get() = essai.conteneur

    @After
    fun fermer() = essai.fermer()

    private fun attendre(tag: String) =
        compose.waitUntil(10_000) { compose.onAllNodes(hasTestTag(tag)).fetchSemanticsNodes().isNotEmpty() }

    private fun present(tag: String) = compose.onAllNodes(hasTestTag(tag), useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    /**
     * La bibliothèque affichée ET lue : elle montre « Chargement… » tant que la base n'a pas répondu,
     * puis tout d'un coup (§12.9) ; ses liens ne bougent plus ensuite.
     */
    private fun attendreBibliotheque() {
        attendre("ecran:Bibliothèque")
        attendre("rubrique:" + Rubriques.ACCUEIL)
    }

    @Test
    fun `relancee en pleine scene - la bibliotheque le dit et permet d'en sortir, la synchro l'explique`() {
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(conteneur)
        DonneesEssai.remplir(conteneur)
        conteneur.coffre.enregistrer("jeton-essai")
        runBlocking {
            conteneur.reglages.modifier { it.copy(premierLancementTermine = true, modeScene = true) }
            conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, conteneur.horloges.maintenant().minusSeconds(3_600).toEpochMilli().toString())
        }
        ActivityScenario.launch(ActivitePrincipale::class.java).use {
            attendreBibliotheque()
            compose.waitForIdle()
            assertTrue(conteneur.etatScene.enScene)
            // Le repère et sa sortie.
            assertTrue("repère « Mode scène » dans la bibliothèque", present("repere-scene"))
            compose.onNodeWithText("Mode scène").assertExists()
            assertTrue("« Quitter la scène » dans la bibliothèque", present("quitter-scene"))

            // L'écran Synchronisation dit pourquoi le bouton est grisé, et comment en sortir.
            compose.ouvrirRubrique(Rubriques.PLUS)
            attendre("rangee:SYNCHRONISATION")
            compose.onNodeWithTag("rangee:SYNCHRONISATION").performClick()
            attendre("etat:synchroniser")
            compose.onNode(hasTestTag("etat:synchroniser") and isNotEnabled()).assertExists()
            compose.onNodeWithTag("etat:scene").assertExists()
            compose.onNodeWithText("Pas de synchronisation en mode scène", substring = true).assertExists()
            // Sur la tablette, la synchronisation s'ouvre à côté de la liste : la bibliothèque est restée là, avec son repère.
            assertTrue(present("quitter-scene"))

            // Appui court : on reste en scène.
            compose.onNodeWithTag("quitter-scene").performTouchInput { down(center) }
            compose.mainClock.advanceTimeBy(800)
            compose.onNodeWithTag("quitter-scene").performTouchInput { up() }
            compose.waitForIdle()
            assertTrue(conteneur.etatScene.enScene)

            // Appui de 2 s : sortie de scène ; le repère disparaît, la synchro redevient possible.
            compose.onNodeWithTag("quitter-scene").performTouchInput { down(center) }
            compose.mainClock.advanceTimeBy(APPUI_SORTIE_MS + 100)
            compose.onNodeWithTag("ecran:Bibliothèque").performTouchInput { up() }
            compose.waitUntil(5_000) { !conteneur.etatScene.enScene }
            compose.waitForIdle()
            assertFalse(present("repere-scene"))
            compose.ouvrirRubrique(Rubriques.PLUS)
            attendre("rangee:SYNCHRONISATION")
            compose.onNodeWithTag("rangee:SYNCHRONISATION").performClick()
            attendre("etat:synchroniser")
            compose.waitUntil(10_000) { compose.onAllNodes(hasTestTag("etat:synchroniser") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
            assertFalse(present("etat:scene"))
        }
    }
}

/** Les écrans Setlists et Setlist, ouverts en scène, montrent aussi le repère et sa sortie. */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class RepereSceneSetlistsTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer()

    @After
    fun fermer() = essai.fermer()

    private fun present(tag: String) = compose.onAllNodes(hasTestTag(tag), useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun `setlists et setlist en scene - repere et sortie, rien hors scene`() {
        DonneesEssai.remplir(essai.conteneur)
        var setlist by mutableStateOf(false)
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions {
                    if (setlist) EcranSetlist(RouteSetlist(DonneesEssai.CONCERT_DU_JOUR), NavigateurInerte) else EcranSetlists(NavigateurInerte)
                }
            }
        }
        compose.waitForIdle()
        assertFalse("hors scène, aucun repère", present("repere-scene"))
        runBlocking { essai.conteneur.etatScene.entrer() }
        compose.waitUntil(5_000) { present("repere-scene") }
        assertTrue(present("quitter-scene"))
        setlist = true
        compose.waitUntil(5_000) { present("ecran:Setlist") }
        compose.waitForIdle()
        assertTrue("repère dans l'écran Setlist", present("repere-scene"))
        assertTrue(present("quitter-scene"))
    }
}
