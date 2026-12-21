package fr.partitions.lecteur.scene

import android.content.Context
import android.content.Intent
import android.os.BatteryManager
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.ui.theme.ThemePartitions
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant
import java.time.ZoneId

/** L'heure et la batterie discrètes de la scène. */
@RunWith(AndroidJUnit4::class)
class HeureBatterieTest {
    @get:Rule
    val compose = createComposeRule()

    private val contexte = ApplicationProvider.getApplicationContext<Context>()
    private val paris = ZoneId.of("Europe/Paris")
    private val essai = ConteneurEssai.creer()

    @After
    fun fermer() = essai.fermer()

    @Test
    fun `texte, heure sur 24 h et batterie`() {
        val soir = Instant.parse("2026-12-21T20:43:10Z")
        assertEquals("21:43 · 78 %", texteHeureBatterie(contexte, soir, paris, EtatBatterie(78, enCharge = false)))
        assertEquals("21:43 · 100 % en charge", texteHeureBatterie(contexte, soir, paris, EtatBatterie(100, enCharge = true)))
        assertEquals("21:43", texteHeureBatterie(contexte, soir, paris, null))
        assertEquals("08:05", texteHeureBatterie(contexte, Instant.parse("2026-12-22T07:05:00Z"), paris, null))
    }

    @Test
    fun `l'heure change au debut de chaque minute`() {
        assertEquals(50_000L, jusquALaMinute(Instant.parse("2026-12-21T20:43:10Z")))
        assertEquals(60_000L, jusquALaMinute(Instant.parse("2026-12-21T20:44:00Z")))
        assertEquals(1L, jusquALaMinute(Instant.parse("2026-12-21T20:44:59.999Z")))
    }

    @Test
    fun `la batterie est lue dans la diffusion d'Android`() {
        val intent = Intent(Intent.ACTION_BATTERY_CHANGED)
            .putExtra(BatteryManager.EXTRA_LEVEL, 39)
            .putExtra(BatteryManager.EXTRA_SCALE, 50)
            .putExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_CHARGING)
        contexte.sendStickyBroadcast(intent)
        assertEquals(EtatBatterie(78, enCharge = true), lireBatterie(contexte))
    }

    @Test
    fun `affichage, mis a jour a la minute`() {
        var maintenant = Instant.parse("2026-12-21T20:43:10Z")
        compose.mainClock.autoAdvance = false
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions { HeureBatterie(horloge = { maintenant }, zone = paris, batterie = { EtatBatterie(12, false) }) }
            }
        }
        compose.mainClock.advanceTimeByFrame()
        compose.onNodeWithText("21:43 · 12 %").assertExists()
        maintenant = Instant.parse("2026-12-21T20:44:00.050Z")
        compose.mainClock.advanceTimeBy(50_100)
        compose.onNodeWithText("21:44 · 12 %").assertExists()
    }
}
