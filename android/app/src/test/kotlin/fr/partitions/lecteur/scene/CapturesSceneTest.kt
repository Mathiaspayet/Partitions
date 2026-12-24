package fr.partitions.lecteur.scene

import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.os.BatteryManager
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.tournepage.PageFactice
import fr.partitions.lecteur.ui.bibliotheque.EcranBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.reglages.EcranRubrique
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.time.LocalDate
import java.util.TimeZone

/**
 * Captures du mode scène (surcouche du lecteur en scène et en répétition, réglages) sur la tablette
 * classique et sur la liseuse. Enregistrer : `gradle-verrou.sh :app:recordRoborazziDebug`.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesSceneTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil)
    private val conteneur get() = essai.conteneur
    private val fuseauAvant = TimeZone.getDefault()
    private val montage = MontageEssai()

    @After
    fun fermer() {
        TimeZone.setDefault(fuseauAvant)
        // L'écran d'abord, la base ensuite : un flux de Room encore en cours (la bibliothèque relit
        // l'état de ses setlists) ne doit pas tomber sur une base fermée.
        montage.demonter(capture.compose)
        essai.fermer()
    }

    /** Heure de Paris (le 21 décembre à 19 h) et batterie à 78 % : des captures identiques partout. */
    private fun preparer(pedaleDebranchee: Boolean) {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        val contexte = ApplicationProvider.getApplicationContext<Context>()
        @Suppress("DEPRECATION")
        contexte.sendStickyBroadcast(
            Intent(Intent.ACTION_BATTERY_CHANGED)
                .putExtra(BatteryManager.EXTRA_LEVEL, 78)
                .putExtra(BatteryManager.EXTRA_SCALE, 100)
                .putExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_DISCHARGING),
        )
        if (pedaleDebranchee) {
            runBlocking {
                val pedale = ReglagesPedale(affectations = mapOf(93 to ActionPedale.SUIVANTE), appareil = "pedale-absente")
                conteneur.reglages.modifier { it.copy(pedale = pedale) }
                withTimeout(5_000) { conteneur.reglagesActuels.first { it.pedale == pedale } }
            }
        }
    }

    private fun avecConteneur(contenu: @Composable () -> Unit) = capture.afficher {
        montage.Contenu { CompositionLocalProvider(LocalConteneur provides conteneur) { contenu() } }
    }

    @Test
    fun lecteurEnScene() {
        preparer(pedaleDebranchee = true)
        runBlocking { conteneur.etatScene.entrer() }
        avecConteneur {
            Box(Modifier.fillMaxSize()) {
                PageFactice("Marche de Radetzky — Clarinette 1")
                EffetsScene()
            }
        }
        capture.compose.onNodeWithText("19:00 · 78 %").assertExists()
        capture.compose.onNodeWithText("Pédale déconnectée").assertExists()
        // Un appui trop court : la phrase qui dit comment sortir.
        capture.compose.onNodeWithTag("quitter-scene").performTouchInput { down(center) }
        capture.compose.mainClock.advanceTimeBy(300)
        capture.compose.onNodeWithTag("quitter-scene").performTouchInput { up() }
        capture.compose.waitForIdle()
        capture.photographier("scene-lecteur")
        assertTrue(conteneur.etatScene.enScene)
    }

    @Test
    fun lecteurEnRepetition() {
        preparer(pedaleDebranchee = true)
        avecConteneur {
            Box(Modifier.fillMaxSize()) {
                PageFactice("Marche de Radetzky — Clarinette 1")
                Column(Modifier.align(Alignment.TopCenter).fillMaxWidth()) {
                    BandeauProposerScene("concert", LocalDate.of(2026, 12, 21))
                }
                BoutonEntrerScene(Modifier.align(Alignment.BottomEnd).padding(12.dp))
                EffetsScene()
            }
        }
        capture.compose.onNodeWithTag("quitter-scene").assertDoesNotExist()
        capture.photographier("scene-repetition")
        // « Mode scène » fait entrer en scène ; les boutons d'entrée disparaissent.
        capture.compose.onNodeWithTag("entrer-scene").performClick()
        capture.compose.waitUntil(5_000) { conteneur.etatScene.enScene }
        capture.compose.waitForIdle()
        capture.compose.onNodeWithTag("entrer-scene").assertDoesNotExist()
        capture.compose.onNodeWithTag("proposer-scene").assertDoesNotExist()
        capture.compose.onNodeWithTag("quitter-scene").assertExists()
    }

    /**
     * Relancée en pleine scène : la bibliothèque montre le repère « Mode scène », sa sortie, et
     * « Reprendre » à la place lue avant l'arrêt.
     */
    @Test
    fun bibliothequeEnScene() {
        preparer(pedaleDebranchee = false)
        DonneesEssai.remplir(conteneur)
        EssaiBibliotheque.miniatures(conteneur)
        runBlocking {
            conteneur.etatScene.entrer()
            val place = PlaceScene(
                setlist = DonneesEssai.CONCERT_DU_JOUR, element = "e4", position = 1,
                titre = "Concert de Noël", repere = "3/5", morceau = "Carmen – Prélude", page = 2,
            )
            conteneur.reglages.ecrireModule(ControleurScene.CLE_PLACE, place.encoder())
        }
        avecConteneur { EcranBibliotheque(NavigateurInerte) }
        capture.compose.waitUntil(10_000) {
            capture.compose.onAllNodes(hasText("Marche de Radetzky", substring = true)).fetchSemanticsNodes().isNotEmpty()
        }
        capture.compose.waitUntil(5_000) { capture.compose.onAllNodes(hasTestTag("reprendre-scene")).fetchSemanticsNodes().isNotEmpty() }
        // Sur tablette, l'état hors ligne des setlists arrive juste après la liste (§12.9) : la photo l'attend.
        capture.compose.waitUntil(10_000) {
            capture.compose.onAllNodes(hasText("1 problème")).fetchSemanticsNodes().isNotEmpty()
        }
        capture.compose.onNodeWithTag("repere-scene").assertExists()
        capture.compose.onNodeWithTag("quitter-scene").assertExists()
        Thread.sleep(200) // Les miniatures se lisent sur un autre fil.
        capture.photographier("scene-bibliotheque")
    }

    @Test
    fun reglagesScene() {
        // Robolectric : l'accès à « Ne pas déranger » n'est pas accordé (cas du premier lancement refusé).
        avecConteneur { EcranRubrique(Rubrique.SCENE, NavigateurInerte) }
        capture.compose.onNodeWithTag("ecran:Mode scène").assertExists()
        capture.compose.onNodeWithTag("npd-autoriser").assertExists()
        capture.photographier("scene-reglages")
    }

    @Test
    fun reglagesNePasDerangerAccorde() {
        val faux = FauxNePasDeranger(acces = true, filtre = NotificationManager.INTERRUPTION_FILTER_ALL)
        avecConteneur { ContenuScene(nePasDeranger = faux) }
        // Accordé : c'est l'état normal, il ne se dit pas ; seul l'interrupteur reste.
        capture.compose.onNodeWithTag("reglage-npd").assertExists()
        capture.compose.onNodeWithTag("npd-autoriser").assertDoesNotExist()
    }
}
