package fr.partitions.lecteur.tournepage

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.click
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipe
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.reglages.ZonesTactiles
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
import org.robolectric.annotation.Config

/** Zones tactiles et balayage (T1) : les règles pures, puis sur une vraie surface Compose. */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class ZonesTourneePageTest {
    @get:Rule
    val compose = createComposeRule()

    private val banc = BancPedale()

    @After
    fun fermer() = banc.fermer()

    private val zones = ZonesTactiles(actives = true, largeurPourcent = 30, balayage = true)

    @Test
    fun `toucher a gauche, a droite, au milieu`() {
        val h = SensZones.HORIZONTAL
        assertEquals(ActionLecture.PRECEDENTE, ZonesTourneePage.actionToucher(100f, 400f, 1000f, 800f, zones, h))
        assertEquals(ActionLecture.SUIVANTE, ZonesTourneePage.actionToucher(900f, 400f, 1000f, 800f, zones, h))
        assertNull(ZonesTourneePage.actionToucher(500f, 400f, 1000f, 800f, zones, h))
        // Zones plus étroites : 25 % de chaque côté.
        assertNull(ZonesTourneePage.actionToucher(280f, 400f, 1000f, 800f, zones.copy(largeurPourcent = 25), h))
        // Largeur hors bornes : ramenée entre 10 et 50 %.
        assertEquals(ActionLecture.PRECEDENTE, ZonesTourneePage.actionToucher(80f, 400f, 1000f, 800f, zones.copy(largeurPourcent = 2), h))
        assertNull(ZonesTourneePage.actionToucher(10f, 10f, 0f, 0f, zones, h))
    }

    @Test
    fun `en haut et en bas`() {
        val v = SensZones.VERTICAL
        assertEquals(ActionLecture.PRECEDENTE, ZonesTourneePage.actionToucher(900f, 100f, 1000f, 800f, zones, v))
        assertEquals(ActionLecture.SUIVANTE, ZonesTourneePage.actionToucher(100f, 700f, 1000f, 800f, zones, v))
        assertNull(ZonesTourneePage.actionToucher(900f, 400f, 1000f, 800f, zones, v))
        assertEquals(SensZones.VERTICAL, SensZones.lire("VERTICAL"))
        assertEquals(SensZones.HORIZONTAL, SensZones.lire("n'importe quoi"))
        assertEquals(SensZones.HORIZONTAL, SensZones.lire(null))
    }

    @Test
    fun `balayage comme dans un livre`() {
        val h = SensZones.HORIZONTAL
        assertEquals(ActionLecture.SUIVANTE, ZonesTourneePage.actionBalayage(-300f, 20f, 1000f, 800f, zones, h))
        assertEquals(ActionLecture.PRECEDENTE, ZonesTourneePage.actionBalayage(300f, -20f, 1000f, 800f, zones, h))
        // Trop court, ou plus vertical qu'horizontal : rien.
        assertNull(ZonesTourneePage.actionBalayage(-50f, 0f, 1000f, 800f, zones, h))
        assertNull(ZonesTourneePage.actionBalayage(-300f, 400f, 1000f, 800f, zones, h))
        // Balayage coupé.
        assertNull(ZonesTourneePage.actionBalayage(-300f, 0f, 1000f, 800f, zones.copy(balayage = false), h))
        // En vertical : glisser vers le haut montre la page suivante.
        assertEquals(ActionLecture.SUIVANTE, ZonesTourneePage.actionBalayage(10f, -300f, 1000f, 800f, zones, SensZones.VERTICAL))
    }

    @Test
    fun `en scene, pedale seulement coupe les zones`() {
        assertTrue(ZonesTourneePage.actives(zones, enScene = false, pedaleSeulementEnScene = true))
        assertTrue(ZonesTourneePage.actives(zones, enScene = true, pedaleSeulementEnScene = false))
        assertFalse(ZonesTourneePage.actives(zones, enScene = true, pedaleSeulementEnScene = true))
        assertFalse(ZonesTourneePage.actives(zones.copy(actives = false), enScene = false, pedaleSeulementEnScene = false))
        // Pédale apprise débranchée : le toucher reprend le relais (même règle que le lecteur).
        assertTrue(ZonesTourneePage.actives(zones, enScene = true, pedaleSeulementEnScene = true, pedaleDeconnectee = true))
        assertFalse(ZonesTourneePage.actives(zones, enScene = true, pedaleSeulementEnScene = true, pedaleDeconnectee = false))
    }

    private fun afficherPage() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides banc.conteneur) {
                ThemePartitions {
                    Box(Modifier.fillMaxSize().testTag("page").zonesTourneePage()) {
                        // Un élément de la page (un lien de saut) garde ses touchers pour lui.
                        Box(Modifier.align(Alignment.CenterEnd).size(60.dp).testTag("lien").clickable { })
                    }
                }
            }
        }
        compose.waitForIdle()
    }

    private fun toucher(fractionX: Float, fractionY: Float = 0.2f) {
        compose.onNodeWithTag("page").performTouchInput { click(Offset(width * fractionX, height * fractionY)) }
        compose.waitForIdle()
    }

    @Test
    fun `sur la page, touchers et balayages partent sur le bus`() {
        banc.ouvrirLecteur()
        afficherPage()
        toucher(0.9f)
        toucher(0.1f)
        toucher(0.5f) // le milieu reste au lecteur
        // Balayages à hauteur du haut de la page (loin du lien, au milieu à droite).
        compose.onNodeWithTag("page").performTouchInput { swipe(Offset(width * 0.8f, height * 0.2f), Offset(width * 0.2f, height * 0.2f)) }
        compose.onNodeWithTag("page").performTouchInput { swipe(Offset(width * 0.2f, height * 0.25f), Offset(width * 0.8f, height * 0.25f)) }
        compose.waitForIdle()
        // Un toucher pris par un lien de la page ne tourne pas la page, même dans la zone de droite.
        compose.onNodeWithTag("lien").performClick()
        compose.waitForIdle()
        assertEquals(
            listOf(
                CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.TOUCHER),
                CommandeLecture(ActionLecture.PRECEDENTE, SourceCommande.TOUCHER),
                CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.BALAYAGE),
                CommandeLecture(ActionLecture.PRECEDENTE, SourceCommande.BALAYAGE),
            ),
            banc.recues.toList(),
        )
    }

    @Test
    fun `sens vertical, zones coupees et scene avec pedale seulement`() {
        banc.ouvrirLecteur()
        runBlocking { banc.conteneur.reglages.ecrireModule(ZonesTourneePage.CLE_SENS, SensZones.VERTICAL.name) }
        afficherPage()
        // Le sens est relu dans DataStore : on retouche le bas de la page jusqu'à ce qu'il soit pris
        // (au milieu en horizontal, ce toucher ne fait rien : aucun faux départ possible).
        repeat(40) {
            if (banc.recues.isEmpty()) {
                toucher(0.5f, 0.9f)
                Thread.sleep(25)
            }
        }
        assertEquals(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.TOUCHER), banc.recues.last())

        // En scène avec « pédale seulement » : plus aucun toucher ne tourne la page.
        runBlocking {
            banc.conteneur.reglages.modifier { it.copy(pedaleSeulementEnScene = true) }
            banc.conteneur.etatScene.entrer()
        }
        banc.attendre { it.pedaleSeulementEnScene }
        compose.waitForIdle()
        val avant = banc.recues.size
        toucher(0.5f, 0.9f)
        toucher(0.5f, 0.1f)
        assertEquals(avant, banc.recues.size)

        // Hors scène, mais zones coupées dans les réglages : rien non plus.
        runBlocking {
            banc.conteneur.etatScene.sortir()
            banc.conteneur.reglages.modifier { it.copy(zones = it.zones.copy(actives = false)) }
        }
        banc.attendre { !it.zones.actives }
        compose.waitForIdle()
        toucher(0.5f, 0.9f)
        assertEquals(avant, banc.recues.size)
    }
}
