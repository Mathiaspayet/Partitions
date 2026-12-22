package fr.partitions.lecteur.lecture

import android.view.View
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.printToString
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
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

private object SansRafraichir : Rafraichisseur {
    override fun pageTournee(vue: View) = Unit
    override fun menuFerme(vue: View) = Unit
    override fun nettoyer(vue: View) = Unit
}

/**
 * La place lue est gardée quand Android recrée l'écran (processus arrêté pendant la veille, §12.6) :
 * le lecteur revient au même morceau et à la même page, en setlist comme hors setlist, en scène ou
 * non. Une route peut aussi porter une position (« Reprendre » après un arrêt en scène).
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class PlaceLectureTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer().also { DonneesEssai.remplir(it.conteneur) }

    @After
    fun fermer() = essai.fermer()

    private fun attendre(condition: SemanticsMatcher) {
        try {
            compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }
        } catch (e: Throwable) {
            println("Repère au moment de l'échec : " + texteRepere())
            println(compose.onRoot(useUnmergedTree = true).printToString())
            throw e
        }
    }

    private fun texteRepere(): String? = compose.onAllNodes(hasTestTag("repere")).fetchSemanticsNodes().firstOrNull()
        ?.config?.getOrElseNullable(SemanticsProperties.Text) { null }?.joinToString { it.text }

    private fun repere(texte: String) = attendre(hasTestTag("repere") and hasText(texte))

    private fun toucher(fx: Float) {
        compose.onNodeWithTag("pages").performTouchInput { click(Offset(width * fx, height * 0.5f)) }
        compose.waitForIdle()
    }

    @Test
    fun `setlist - apres restauration de l'etat, meme morceau et meme page`() {
        val restauration = StateRestorationTester(compose)
        restauration.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR), NavigateurInerte, SansRafraichir) }
            }
        }
        repere("1/5 · p. 1/3")
        compose.onNodeWithText("Aller à").performClick()
        attendre(hasTestTag("panneau-aller_a"))
        compose.onNodeWithText("Carmen – Prélude").performClick()
        repere("3/5 · p. 1/3")
        toucher(0.95f)
        repere("3/5 · p. 2/3")

        restauration.emulateSavedInstanceStateRestore()
        repere("3/5 · p. 2/3")
        compose.waitForIdle()
        assertEquals("3/5 · p. 2/3", texteRepere())
    }

    @Test
    fun `partie seule - apres restauration, la page affichee revient`() {
        val restauration = StateRestorationTester(compose)
        restauration.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), NavigateurInerte, SansRafraichir) }
            }
        }
        repere("p. 2/3")
        toucher(0.95f)
        repere("p. 3/3")
        restauration.emulateSavedInstanceStateRestore()
        repere("p. 3/3")
    }

    @Test
    fun `une route avec une position ouvre l'element a cette position`() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) {
                    EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e4", position = 1), NavigateurInerte, SansRafraichir)
                }
            }
        }
        repere("3/5 · p. 2/3")
    }

    @Test
    fun `un element qui n'existe plus - debut de la setlist, sans planter`() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) {
                    EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR, element = "disparu", position = 2), NavigateurInerte, SansRafraichir)
                }
            }
        }
        repere("1/5 · p. 1/3")
        compose.waitForIdle()
        assertEquals("1/5 · p. 1/3", texteRepere())
    }
}

/** La vraie activité recréée (processus arrêté puis rendu par Android), en pleine scène dans une setlist. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class PlaceLectureActiviteTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private val essai = ConteneurEssai.creer()

    @After
    fun fermer() = essai.fermer()

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun texteRepere(): String? = compose.onAllNodes(hasTestTag("repere")).fetchSemanticsNodes().firstOrNull()
        ?.config?.getOrElseNullable(SemanticsProperties.Text) { null }?.joinToString { it.text }

    @Test
    fun `activite recreee en scene dans une setlist - meme morceau, meme page`() {
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(essai.conteneur)
        DonneesEssai.remplir(essai.conteneur)
        runBlocking { essai.conteneur.reglages.modifier { it.copy(premierLancementTermine = true) } }
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            attendre(hasTestTag("ecran:Bibliothèque"))
            essai.conteneur.navigationDemandee.value = RouteLecture(setlist = CONCERT_DU_JOUR)
            attendre(hasTestTag("repere") and hasText("1/5 · p. 1/3"))
            compose.onNodeWithText("Aller à").performClick()
            attendre(hasTestTag("panneau-aller_a"))
            compose.onNodeWithText("Carmen – Prélude").performClick()
            attendre(hasTestTag("repere") and hasText("3/5 · p. 1/3"))
            compose.onNodeWithTag("pages").performTouchInput { click(Offset(width * 0.95f, height * 0.5f)) }
            attendre(hasTestTag("repere") and hasText("3/5 · p. 2/3"))
            runBlocking { essai.conteneur.scene.entrer() }
            compose.waitForIdle()

            scenario.recreate()
            compose.waitForIdle()
            attendre(hasTestTag("repere") and hasText("3/5", substring = true))
            compose.waitForIdle()
            assertTrue(essai.conteneur.etatScene.enScene)
            assertEquals("3/5 · p. 2/3", texteRepere())
        }
    }
}
