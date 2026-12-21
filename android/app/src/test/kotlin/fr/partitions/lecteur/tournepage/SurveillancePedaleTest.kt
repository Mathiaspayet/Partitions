package fr.partitions.lecteur.tournepage

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Des périphériques simulés : on branche et on débranche la pédale à volonté. */
internal class FaussesPeripheriques(vararg connectes: String) : SourcePeripheriques {
    private var ids = connectes.toSet()
    private val ecouteurs = mutableListOf<() -> Unit>()

    override fun connectes() = ids

    override fun ecouter(changement: () -> Unit): () -> Unit {
        ecouteurs += changement
        return { ecouteurs -= changement }
    }

    fun changer(vararg connectes: String) {
        ids = connectes.toSet()
        ecouteurs.toList().forEach { it() }
    }

    val nombreEcouteurs get() = ecouteurs.size
}

/** L'indicateur « Pédale déconnectée » (§12.7) suit les branchements en direct. */
@RunWith(AndroidJUnit4::class)
class SurveillancePedaleTest {
    @get:Rule
    val compose = createComposeRule()

    private val banc = BancPedale()

    @After
    fun fermer() = banc.fermer()

    @Test
    fun `l'indicateur apparait quand la pedale apprise se debranche`() {
        val source = FaussesPeripheriques("pedale-1", "clavier")
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides banc.conteneur) {
                ThemePartitions { IndicateurPedale(source = source) }
            }
        }
        // Aucune pédale apprise : jamais d'indicateur.
        source.changer("clavier")
        compose.onNodeWithTag("pedale-deconnectee").assertDoesNotExist()

        banc.regler(ReglagesPedale(affectations = mapOf(93 to ActionPedale.SUIVANTE), appareil = "pedale-1"))
        compose.waitForIdle()
        compose.onNodeWithText("Pédale déconnectée").assertExists()

        compose.runOnIdle { source.changer("pedale-1", "clavier") }
        compose.onNodeWithTag("pedale-deconnectee").assertDoesNotExist()
        compose.runOnIdle { source.changer() }
        compose.onNodeWithTag("pedale-deconnectee").assertExists()
        assertEquals(1, source.nombreEcouteurs)
    }

    @Test
    fun `les boutons de la liseuse seuls ne declenchent jamais l'indicateur`() {
        // Touches apprises sur les boutons intégrés : aucun appareil retenu.
        banc.regler(ReglagesPedale(affectations = mapOf(93 to ActionPedale.SUIVANTE), appareil = null))
        val source = FaussesPeripheriques()
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides banc.conteneur) {
                ThemePartitions { IndicateurPedale(source = source) }
            }
        }
        compose.onNodeWithTag("pedale-deconnectee").assertDoesNotExist()
    }
}
