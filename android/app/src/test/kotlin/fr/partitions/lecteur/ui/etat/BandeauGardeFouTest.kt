package fr.partitions.lecteur.ui.etat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.synchro.GardeFou
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.CompletableDeferred
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.time.Instant
import java.time.ZoneId

/**
 * Le bandeau du garde-fou des 50 % (§6.3 étape 5) dans l'écran d'état de la synchro : texte du moteur,
 * question posée dans l'écran, un seul appel au moteur, résultat en clair, rien en scène. Captures
 * `garde-fou-*` sur la tablette et la liseuse (src/test/screenshots/).
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class BandeauGardeFouTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil)

    @After
    fun fermer() = essai.fermer()

    private val compose get() = capture.compose

    @Test
    fun `le bandeau, la question dans l'ecran, un seul appel au moteur, puis le resultat`() {
        var appels = 0
        val reponse = CompletableDeferred<BilanSynchro>()
        var leve by mutableStateOf(true)
        capture.afficher {
            BandeauGardeFou(leve = leve, enScene = false, confirmer = { appels++; reponse.await() })
        }
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertExists()
        capture.photographier("garde-fou-bandeau")

        // « Annuler » ramène au bandeau sans rien faire.
        compose.onNodeWithText("Retirer quand même…").performClick()
        compose.onNodeWithTag("garde-fou:question").assertExists()
        capture.photographier("garde-fou-question")
        compose.onNodeWithText("Annuler").performClick()
        compose.onNodeWithTag("garde-fou:question").assertDoesNotExist()
        assertEquals(0, appels)

        // « Retirer » : un seul appel, boutons grisés pendant le retrait.
        compose.onNodeWithText("Retirer quand même…").performClick()
        compose.onNodeWithTag("garde-fou:retirer").performClick()
        compose.waitForIdle()
        compose.onNodeWithTag("garde-fou:en-cours").assertExists()
        compose.onNodeWithTag("garde-fou:retirer").assertIsNotEnabled()
        compose.onNodeWithTag("garde-fou:annuler").assertIsNotEnabled()
        compose.onNodeWithTag("garde-fou:retirer").performClick()
        assertEquals(1, appels)

        // Le moteur a fini : l'indicateur retombe, le résultat s'affiche, « J'ai compris » le range.
        reponse.complete(BilanSynchro(IssueSynchro.TERMINEE))
        leve = false
        compose.waitForIdle()
        compose.onNodeWithText(GardeFou.TEXTE_FAIT).assertExists()
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertDoesNotExist()
        capture.photographier("garde-fou-fait")
        compose.onNodeWithText("J'ai compris").performClick()
        compose.onNodeWithText(GardeFou.TEXTE_FAIT).assertDoesNotExist()
    }

    @Test
    fun `un echec laisse le bandeau et dit quoi faire`() {
        capture.afficher {
            BandeauGardeFou(leve = true, enScene = false, confirmer = { BilanSynchro(IssueSynchro.NAS_INJOIGNABLE, message = "NAS éteint ou hors de portée : tout est disponible hors ligne.") })
        }
        compose.onNodeWithText("Retirer quand même…").performClick()
        compose.onNodeWithTag("garde-fou:retirer").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("NAS éteint ou hors de portée : tout est disponible hors ligne. ${GardeFou.TEXTE_PAS_ENCORE}").assertExists()
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertExists()
    }

    @Test
    fun `rien en scene ni quand le garde-fou n'est pas leve`() {
        var enScene by mutableStateOf(true)
        var leve by mutableStateOf(true)
        capture.afficher {
            Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                BandeauGardeFou(leve = leve, enScene = enScene, confirmer = { error("jamais appelé") })
            }
        }
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertDoesNotExist()
        enScene = false
        compose.waitForIdle()
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertExists()
        leve = false
        compose.waitForIdle()
        compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertDoesNotExist()
    }

    @Test
    fun `l'ecran d'etat de la synchro montre le bandeau en tete, une seule fois, et confirme par l'orchestrateur`() {
        val conteneur = essai.conteneur
        conteneur.coffre.enregistrer("jeton-essai")
        conteneur.depot.ecrireEtat(EtatSynchro(utilisateur = "u", gardeFou = true))
        capture.afficher {
            CompositionLocalProvider(LocalConteneur provides conteneur) { EcranEtatSynchro(NavigateurInerte) }
        }
        compose.waitUntil(5_000) { compose.onAllNodesWithText(MoteurSynchro.TEXTE_GARDE_FOU).fetchSemanticsNodes().isNotEmpty() }
        // Un seul texte : le message principal de l'écran ne répète pas celui du bandeau.
        compose.onAllNodesWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertCountEquals(1)
        compose.onNodeWithTag("etat:garde-fou").assertExists()

        // « Retirer de la tablette » passe par l'orchestrateur : ici aucun NAS ne répond, rien n'est
        // retiré, le bandeau reste et la personne sait quoi faire.
        compose.onNodeWithText("Retirer quand même…").performClick()
        compose.onNodeWithTag("garde-fou:retirer").performClick()
        compose.waitUntil(10_000) { compose.onAllNodesWithTag("garde-fou:resultat").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText(GardeFou.TEXTE_PAS_ENCORE, substring = true).assertExists()
        assertTrue(conteneur.depot.etat().gardeFou)
        assertFalse(conteneur.declencheursSynchro.orchestrateur.occupee)

        conteneur.depot.ecrireEtat(conteneur.depot.etat().copy(gardeFou = false))
        compose.waitUntil(5_000) { compose.onAllNodesWithText(MoteurSynchro.TEXTE_GARDE_FOU).fetchSemanticsNodes().isEmpty() }
    }

    @Test
    fun `capture de l'ecran d'etat avec le garde-fou leve`() {
        val message = MessagesEtat.principal(SituationSynchro(EtatSynchro(utilisateur = "u", gardeFou = true), jetonPresent = true))
        assertEquals(MoteurSynchro.TEXTE_GARDE_FOU, message!!.texte)
        capture.afficher {
            ContenuEtatSynchro(
                DonneesEtatSynchro(
                    message = message,
                    maintenant = Instant.parse("2026-12-21T18:00:00Z"),
                    zone = ZoneId.of("Europe/Paris"),
                    derniereReussie = Instant.parse("2026-12-21T16:42:00Z"),
                    gardeFou = true,
                    fichiers = ResumeFichiers(presents = 184, octets = 2_430_000_000, placeLibre = 21_400_000_000),
                    versionNom = "1.4.0",
                    versionCode = 14,
                    nomTablette = "Tablette de Camille",
                    compte = "Camille",
                ),
            )
        }
        compose.onAllNodesWithText(MoteurSynchro.TEXTE_GARDE_FOU).assertCountEquals(1)
        capture.photographier("garde-fou-ecran-etat")
    }
}
