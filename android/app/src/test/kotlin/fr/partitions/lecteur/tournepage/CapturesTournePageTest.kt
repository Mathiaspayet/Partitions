package fr.partitions.lecteur.tournepage

import android.content.pm.PackageManager
import android.view.KeyEvent
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.reglages.EcranRubrique
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.GraphicsMode

/** Une page de partition factice (portées et titre) pour les captures du lecteur. */
@Composable
internal fun PageFactice(titre: String, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxSize().background(Color.White)) {
        Column(Modifier.fillMaxSize().padding(horizontal = 48.dp, vertical = 32.dp), verticalArrangement = Arrangement.spacedBy(26.dp)) {
            Text(titre, style = MaterialTheme.typography.headlineSmall, color = Color.Black, modifier = Modifier.align(Alignment.CenterHorizontally))
            repeat(9) {
                Canvas(Modifier.fillMaxWidth().height(40.dp)) {
                    val pas = size.height / 4
                    repeat(5) { ligne ->
                        drawLine(Color.Black, Offset(0f, ligne * pas), Offset(size.width, ligne * pas), strokeWidth = 1.5f)
                    }
                    drawLine(Color.Black, Offset(0f, 0f), Offset(0f, size.height), strokeWidth = 2f)
                    drawLine(Color.Black, Offset(size.width, 0f), Offset(size.width, size.height), strokeWidth = 2f)
                }
            }
        }
    }
}

/**
 * Captures du tourne-page (assistant pédale, réglages, filage et lecture minutée) sur la tablette
 * classique et sur la liseuse. Enregistrer : `gradle-verrou.sh :app:recordRoborazziDebug`.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesTournePageTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val banc = BancPedale(fr.partitions.lecteur.essai.ConteneurEssai.creer(profil.profil))
    private val conteneur get() = banc.conteneur

    @After
    fun fermer() = banc.fermer()

    private fun avecConteneur(contenu: @Composable () -> Unit) = capture.afficher {
        CompositionLocalProvider(LocalConteneur provides conteneur) { contenu() }
    }

    @Test
    fun assistantPedale() {
        var termine = 0
        var passe = 0
        avecConteneur {
            Box(Modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.TopCenter) {
                AssistantPedale(surTermine = { termine++ }, surPasser = { passe++ })
            }
        }
        capture.photographier("tournepage-assistant")

        // Étape 1 : la flèche droite d'une pédale Bluetooth.
        assertTrue(banc.recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 1_000))
        banc.recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, false, 0, 1_050)
        capture.compose.waitForIdle()
        capture.compose.onNodeWithText("« Page suivante » : Flèche droite.").assertExists()
        // Étape 2 : la même touche est refusée (déjà prise par « Page suivante »).
        banc.recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 3_000)
        capture.compose.waitForIdle()
        capture.photographier("tournepage-assistant-refus")
        banc.recepteur.recevoir(KeyEvent.KEYCODE_DPAD_LEFT, true, 0, 4_000)
        banc.attendre { it.pedale.affectations[KeyEvent.KEYCODE_DPAD_LEFT] == ActionPedale.PRECEDENTE }
        capture.compose.waitForIdle()
        // Bilan : on essaie la pédale (l'essai écoute le bus comme le lecteur).
        banc.recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 6_000)
        capture.compose.waitForIdle()
        capture.compose.onNodeWithText("Reçu : Page suivante").assertExists()
        capture.photographier("tournepage-assistant-bilan")
        capture.compose.onNodeWithText("Terminer").performClick()
        assertEquals(1, termine)
        assertEquals(0, passe)
        assertEquals(
            mapOf(KeyEvent.KEYCODE_DPAD_RIGHT to ActionPedale.SUIVANTE, KeyEvent.KEYCODE_DPAD_LEFT to ActionPedale.PRECEDENTE),
            conteneur.reglagesActuels.value.pedale.affectations,
        )
    }

    @Test
    fun reglagesPedale() {
        banc.regler(
            ReglagesPedale(
                affectations = mapOf(
                    KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.SUIVANTE,
                    KeyEvent.KEYCODE_DPAD_RIGHT to ActionPedale.SUIVANTE,
                    KeyEvent.KEYCODE_PAGE_UP to ActionPedale.PRECEDENTE,
                ),
                appareil = "pedale-essai",
            ),
        )
        avecConteneur { EcranRubrique(Rubrique.TOURNE_PAGE, NavigateurInerte) }
        capture.compose.onNodeWithTag("ecran:Tourne-page").assertExists()
        capture.photographier("tournepage-reglages-pedale")
        // « Apprendre » attend une touche pour l'action, puis l'écrit.
        capture.compose.onNode(hasText("Apprendre") and hasAnyAncestor(hasTestTag("action:MORCEAU_SUIVANT"))).performScrollTo().performClick()
        assertEquals(ActionPedale.MORCEAU_SUIVANT, banc.recepteur.apprentissageEnCours.value?.action)
        banc.recepteur.recevoir(KeyEvent.KEYCODE_SPACE, true, 0, 1_000)
        banc.attendre { it.pedale.affectations[KeyEvent.KEYCODE_SPACE] == ActionPedale.MORCEAU_SUIVANT }
    }

    /** Les trois parties de la rubrique : à la suite sur la tablette, une page chacune sur la liseuse. */
    private fun ouvrirTournePage(page: Int, repere: String) {
        avecConteneur { EcranRubrique(Rubrique.TOURNE_PAGE, NavigateurInerte) }
        if (profil == ProfilsCapture.LISEUSE) {
            // Le bouton de page (la carte d'essai montre aussi « Suivante »).
            repeat(page) { capture.compose.onNode(hasText("Suivante") and hasClickAction()).performClick() }
        }
        capture.compose.onNodeWithTag(repere).performScrollTo()
    }

    @Test
    fun reglagesToucher() {
        ouvrirTournePage(1, "zones-balayage")
        capture.photographier("tournepage-reglages-toucher")
        capture.compose.onNodeWithTag("sens:VERTICAL").performClick()
        capture.compose.onNodeWithTag("zones-balayage").performScrollTo().performClick()
        banc.attendre { !it.zones.balayage }
        capture.compose.onNodeWithTag("zones-actives").performScrollTo().performClick()
        banc.attendre { !it.zones.actives }
    }

    @Test
    fun reglagesAutresGestes() {
        val appli = ApplicationProvider.getApplicationContext<android.app.Application>()
        shadowOf(appli.packageManager).setSystemFeature(PackageManager.FEATURE_CAMERA_FRONT, true)
        runBlocking { conteneur.reglages.modifier { it.copy(tourneMinute = true, vitesseMinutePourcent = 90) } }
        banc.attendre { it.tourneMinute }
        shadowOf(appli).grantPermissions(android.Manifest.permission.CAMERA)
        ouvrirTournePage(2, "vitesse-minute")
        capture.compose.onNodeWithText("Volume − : page suivante. Volume + : précédente.").assertExists()
        // De quoi se décider d'abord ; le geste à faire une fois allumé.
        capture.compose.onNodeWithText("Aucune image n'est enregistrée").assertExists()
        capture.compose.onNodeWithTag("reglage-tete").performScrollTo().performClick()
        banc.attendre { it.gesteTete }
        capture.compose.onNodeWithText("Tête à droite : page suivante. À gauche : précédente.").assertExists()
        capture.compose.onNodeWithTag("vitesse-minute").performScrollTo()
        capture.photographier("tournepage-reglages-gestes")
        if (profil == ProfilsCapture.LISEUSE) {
            // « − » et « + » à la place du curseur, qui redessinerait l'écran sans arrêt.
            capture.compose.onNodeWithContentDescription("Diminuer : Vitesse").performClick()
            banc.attendre { it.vitesseMinutePourcent == 85 }
        }
    }

    /** Un lecteur d'essai : page factice, navigation du noyau, tourne-page minuté en bas. */
    @Composable
    private fun LecteurEssai(contexte: ContextePartie, depart: EtatLecture, horloge: () -> Long) {
        var etat by remember { mutableStateOf(depart) }
        LaunchedEffect(Unit) {
            conteneur.bus.commandes.collect { c ->
                if (c.action == ActionLecture.SUIVANTE) etat = Navigation.appliquer(contexte, etat, Commande.Suivante).etat
            }
        }
        Box(Modifier.fillMaxSize()) {
            PageFactice("Marche de Radetzky — Clarinette 1 — page ${etat.position + 1}")
            TourneMinuteLecteur(DonneesEssai.RADETZKY_CLARINETTE, contexte, etat, Modifier.align(Alignment.BottomCenter), horloge = horloge)
        }
    }

    @Test
    fun filage() {
        DonneesEssai.remplir(conteneur)
        runBlocking { conteneur.reglages.modifier { it.copy(tourneMinute = true) } }
        banc.attendre { it.tourneMinute }
        val contexte = ContextePartie(listOf(0, 1, 2), ModePage())
        var maintenant = 0L
        avecConteneur { LecteurEssai(contexte, Navigation.etatDebut(contexte)) { maintenant } }
        capture.photographier("tournepage-lecteur-filage-pret")
        capture.compose.onNodeWithTag("filage-lancer").performClick()
        maintenant = 20_000
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)))
        maintenant = 40_000
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)))
        capture.compose.waitForIdle()
        capture.photographier("tournepage-lecteur-filage-fin")
    }

    @Test
    fun lectureMinutee() {
        DonneesEssai.remplir(conteneur)
        runBlocking {
            conteneur.reglages.modifier { it.copy(tourneMinute = true) }
            conteneur.ecritures.enregistrerLecture(DonneesEssai.RADETZKY_CLARINETTE, 0, Minutage(listOf(0, 1, 2), listOf(20_000L, 20_000L, 20_000L)))
        }
        banc.attendre { it.tourneMinute }
        val contexte = ContextePartie(listOf(0, 1, 2), ModePage())
        avecConteneur { LecteurEssai(contexte, Navigation.etatDebut(contexte)) { capture.compose.mainClock.currentTime } }
        capture.compose.waitUntil(5_000) { capture.compose.onAllNodesWithTag("minute-marche").fetchSemanticsNodes().isNotEmpty() }
        capture.compose.mainClock.autoAdvance = false
        capture.compose.onNodeWithTag("minute-marche").performClick()
        // 9 s sur 20 : la barre est à moitié pleine (4 crans sur 10 en e-ink).
        capture.compose.mainClock.advanceTimeBy(9_000)
        capture.photographier("tournepage-lecteur-minute")
        capture.compose.onNodeWithText("Pause du minuté").assertExists()
        capture.compose.mainClock.autoAdvance = true
    }
}
