package fr.partitions.lecteur.scene

import android.app.NotificationManager
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performTouchInput
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

/**
 * Les effets de la scène sur l'écran de lecture : écran allumé, retour intercepté, sortie par appui
 * long, « Ne pas déranger » (le vrai NotificationManager, simulé par Robolectric), aucun dialogue ni
 * Toast en scène.
 */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class EffetsSceneTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private val essai = ConteneurEssai.creer()
    private val conteneur get() = essai.conteneur
    private var lecteurOuvert by mutableStateOf(true)
    private var dialogueDemande by mutableStateOf(false)
    private var retoursRecus = 0

    @After
    fun fermer() = essai.fermer()

    private val notifications: NotificationManager
        get() = compose.activity.getSystemService(NotificationManager::class.java)

    /** Un lecteur d'essai : la page, un « retour » du lecteur (quitter la partition) et les effets de scène. */
    private fun afficher() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions {
                    if (lecteurOuvert) {
                        BackHandler { retoursRecus++ }
                        Box(Modifier.fillMaxSize()) {
                            Text("Page de la partition")
                            EffetsScene()
                        }
                        DialogueHorsScene(visible = dialogueDemande, surFermer = { dialogueDemande = false }) {
                            Text("Dialogue d'essai")
                        }
                    }
                }
            }
        }
        compose.waitForIdle()
    }

    private fun retour() {
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        compose.waitForIdle()
    }

    private fun flags() = compose.activity.window.attributes.flags

    @Test
    fun `l'ecran reste allume tant que la partition est ouverte`() {
        afficher()
        assertTrue(flags() and WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON != 0)
        lecteurOuvert = false
        compose.waitForIdle()
        assertEquals(0, flags() and WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    @Test
    fun `hors scene, retour revient au lecteur et rien n'est dessine en scene`() {
        afficher()
        retour()
        assertEquals(1, retoursRecus)
        compose.onNodeWithTag("quitter-scene").assertDoesNotExist()
        compose.onNodeWithTag("heure-batterie").assertDoesNotExist()
    }

    @Test
    fun `sequence complete d'entree et de sortie de scene`() {
        shadowOf(notifications).setNotificationPolicyAccessGranted(true)
        notifications.setInterruptionFilter(NotificationManager.INTERRUPTION_FILTER_PRIORITY)
        afficher()
        runBlocking { conteneur.scene.entrer() }
        compose.waitForIdle()

        // Notifications coupées, filtre d'avant mémorisé.
        assertEquals(NotificationManager.INTERRUPTION_FILTER_NONE, notifications.currentInterruptionFilter)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_PRIORITY, runBlocking { conteneur.reglages.actuels().filtreNePasDeranger })
        // Plein écran : les barres ne reviennent qu'un instant, d'un glissement depuis le bord.
        val barres = WindowCompat.getInsetsController(compose.activity.window, compose.activity.window.decorView)
        assertEquals(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE, barres.systemBarsBehavior)
        compose.onNodeWithTag("quitter-scene").assertExists()
        compose.onNodeWithTag("heure-batterie").assertExists()

        // Retour intercepté : le lecteur ne se ferme pas, une phrase dit comment sortir.
        retour()
        assertEquals(0, retoursRecus)
        compose.onNodeWithTag("indice-sortie").assertExists()
        compose.onNodeWithText("Maintenez 2 secondes pour quitter la scène").assertExists()

        // Aucun dialogue, aucun Toast en scène : le message part au journal.
        dialogueDemande = true
        compose.waitForIdle()
        compose.onNodeWithText("Dialogue d'essai").assertDoesNotExist()
        assertFalse(conteneur.gardien.toast(compose.activity, "Message d'essai"))
        assertNull(ShadowToast.getLatestToast())
        compose.waitUntil(5_000) { conteneur.base.journal().aEnvoyer(100).any { it.message.contains("Message d'essai") } }

        // Appui court sur l'icône : on reste en scène.
        compose.onNodeWithTag("quitter-scene").performTouchInput { down(center) }
        compose.mainClock.advanceTimeBy(800)
        compose.onNodeWithTag("quitter-scene").performTouchInput { up() }
        compose.waitForIdle()
        assertTrue(conteneur.etatScene.enScene)

        // Appui long de 2 s : sortie de scène, filtre d'avant remis.
        compose.onNodeWithTag("quitter-scene").performTouchInput { down(center) }
        compose.mainClock.advanceTimeBy(APPUI_SORTIE_MS + 100)
        // L'icône a déjà disparu (sortie de scène) : le doigt se lève sur la page.
        compose.onNodeWithText("Page de la partition").performTouchInput { up() }
        compose.waitUntil(5_000) { !conteneur.etatScene.enScene }
        compose.waitUntil(5_000) { notifications.currentInterruptionFilter == NotificationManager.INTERRUPTION_FILTER_PRIORITY }
        assertNull(runBlocking { conteneur.reglages.actuels().filtreNePasDeranger })
        compose.waitForIdle()
        compose.onNodeWithTag("quitter-scene").assertDoesNotExist()
        // Le dialogue resté demandé s'ouvre maintenant, et « retour » revient au lecteur.
        compose.onNodeWithText("Dialogue d'essai").assertExists()
        dialogueDemande = false
        compose.waitForIdle()
        retour()
        assertEquals(1, retoursRecus)
    }

    @Test
    fun `hors scene, un Toast reste possible`() {
        afficher()
        assertTrue(conteneur.gardien.toast(compose.activity, "Partition importée"))
        assertEquals("Partition importée", ShadowToast.getTextOfLatestToast())
        var lance = false
        assertTrue(conteneur.gardien.siPeutInterrompre { lance = true })
        assertTrue(lance)
        runBlocking { conteneur.etatScene.entrer() }
        lance = false
        assertFalse(conteneur.gardien.siPeutInterrompre { lance = true })
        assertFalse(lance)
    }
}
