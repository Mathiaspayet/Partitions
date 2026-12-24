package fr.partitions.lecteur.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import fr.partitions.lecteur.ui.navigation.NavigationPartitions
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteBibliotheque
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RoutePedale
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.navigation.RoutePremiereSynchro
import fr.partitions.lecteur.ui.navigation.RouteRecherche
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteRubrique
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.navigation.RouteSetlists
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config

/** Chaque route mène à son écran ; la barre du haut ramène en arrière ; un partage ouvre « Partitions reçues ». */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land")
class NavigationTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer()

    @After
    fun fermer() = essai.fermer()

    /** Toutes les routes de Routes.kt, avec le titre attendu de leur écran. */
    private val routes: List<Pair<Any, String>> = listOf(
        RoutePremierLancement to "Bienvenue",
        RouteAppairage("partitions://appairer?c=ABCD2345") to "Relier la tablette au NAS",
        RoutePremiereSynchro to "Première synchronisation",
        RouteBibliotheque to "Bibliothèque",
        RouteFormation("e") to "Formation",
        RouteRecherche to "Rechercher",
        RouteOeuvre("o", "e") to "Œuvre",
        RouteSetlists to "Setlists",
        RouteSetlist("s") to "Setlist",
        RouteEditionSetlist() to "Nouvelle setlist",
        RouteEditionSetlist("s") to "Modifier la setlist",
        RouteLecture(partie = "p") to "Lecture",
        RouteRecues to "Partitions reçues",
        RoutePedale to "Tourne-page",
        RouteEtatSynchro to "Synchronisation",
        RouteMiseAJour to "Mise à jour de l'appli",
        RouteAide to "Aide",
        RouteSujetAide("scene") to "Aide",
    ) + Rubrique.entries.filter { it.route is RouteRubrique }.map { it.route to it.titre }

    @Test
    fun `chaque route ouvre son ecran`() {
        val depart = mutableStateOf<Any>(RouteBibliotheque)
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions {
                    key(depart.value) { NavigationPartitions(depart = depart.value) }
                }
            }
        }
        // 18 cas pour 17 routes (la nouvelle setlist et sa modification partagent une route), et une route par rubrique des réglages.
        assertEquals(18 + 8, routes.size)
        for ((route, titre) in routes) {
            depart.value = route
            compose.waitForIdle()
            compose.onNodeWithTag("ecran:$titre").assertIsDisplayed()
        }
    }

    /** Android peut rendre à l'appli, juste après une mise à jour, la pile d'écrans gardée par la version d'avant. */
    @Test
    fun `l'ecran ouvert se retrouve, sauf apres une mise a jour`() {
        var version = 1L // pas un état observé : il ne change que quand l'appli est fermée
        val restauration = StateRestorationTester(compose)
        restauration.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions { NavigationPartitions(depart = RouteBibliotheque, version = version) }
            }
        }
        essai.conteneur.navigationDemandee.value = RouteAide
        compose.waitForIdle()
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()
        restauration.emulateSavedInstanceStateRestore()
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()

        version = 2L
        restauration.emulateSavedInstanceStateRestore()
        compose.onNodeWithTag("ecran:Bibliothèque").assertIsDisplayed()
    }

    @Test
    fun `aller puis revenir`() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions { NavigationPartitions(depart = RouteBibliotheque) }
            }
        }
        // La bibliothèque montre « Chargement… » jusqu'à la réponse de la base, puis tout d'un coup (§12.9).
        compose.waitUntil(10_000) { compose.onAllNodesWithTag("rubrique:accueil").fetchSemanticsNodes().isNotEmpty() }
        compose.ouvrirRubrique(Rubriques.PLUS)
        // Sur un grand écran, un réglage s'ouvre à côté de la liste ; l'aide et ses pages ont leurs écrans.
        compose.waitUntil(10_000) { compose.onAllNodesWithTag("rangee:SCENE").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("rangee:SCENE").performClick()
        compose.onNodeWithTag("rubrique:Mode scène").assertIsDisplayed()
        compose.onNodeWithTag("rangee:AIDE").performScrollTo().performClick()
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()
        compose.waitUntil(10_000) { compose.onAllNodesWithText("Bien démarrer").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Bien démarrer").performClick()
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()
        compose.onNodeWithContentDescription("Retour").performClick()
        compose.onNodeWithContentDescription("Retour").performClick()
        compose.onNodeWithTag("ecran:Bibliothèque").assertIsDisplayed()
    }

    @Test
    fun `une demande exterieure change d'ecran`() {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions { NavigationPartitions(depart = RouteBibliotheque) }
            }
        }
        essai.conteneur.navigationDemandee.value = RouteAppairage("partitions://appairer?c=ABCD2345")
        compose.waitForIdle()
        compose.onNodeWithTag("ecran:Relier la tablette au NAS").assertIsDisplayed()
        assertEquals("la demande est consommée", null, essai.conteneur.navigationDemandee.value)
    }
}

/** L'activité, lancée par un partage de PDF depuis une autre appli. */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land")
class ActivitePrincipaleTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private val essai = ConteneurEssai.creer()

    @After
    fun fermer() = essai.fermer()

    @Test
    fun `un partage de PDF ouvre les partitions recues, sauf en scene`() {
        val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
        appli.installer(essai.conteneur)
        val pdf = Uri.parse("content://fichiers/partition.pdf")
        val partage = Intent(appli, ActivitePrincipale::class.java)
            .setAction(Intent.ACTION_SEND).setType("application/pdf").putExtra(Intent.EXTRA_STREAM, pdf)
        ActivityScenario.launch<ActivitePrincipale>(partage).use {
            compose.waitUntil(5_000) { compose.onAllNodesWithTag("ecran:Partitions reçues").fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithTag("ecran:Partitions reçues").assertIsDisplayed()
            // L'écran prend le partage aussitôt (ce faux fichier ne s'ouvre pas : il est refusé, sans plantage).
            compose.waitUntil(5_000) { essai.conteneur.partages.enAttente.value.isEmpty() }
        }
    }

    @Test
    fun `apres un arret en pleine scene, un partage attend sans changer d'ecran`() {
        val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
        appli.installer(essai.conteneur)
        // Seul DataStore se souvient de la scène (l'appli a été tuée) : l'activité doit le relire d'abord.
        runBlocking { essai.conteneur.reglages.modifier { it.copy(premierLancementTermine = true, modeScene = true) } }
        val pdf = Uri.parse("content://fichiers/partition.pdf")
        val partage = Intent(appli, ActivitePrincipale::class.java)
            .setAction(Intent.ACTION_SEND).setType("application/pdf").putExtra(Intent.EXTRA_STREAM, pdf)
        ActivityScenario.launch<ActivitePrincipale>(partage).use {
            compose.waitUntil(5_000) { essai.conteneur.partages.enAttente.value.isNotEmpty() }
            compose.waitForIdle()
            assertTrue(essai.conteneur.etatScene.enScene)
            compose.onNodeWithTag("ecran:Bibliothèque").assertIsDisplayed()
            assertEquals(null, essai.conteneur.navigationDemandee.value)
            assertEquals(1, essai.conteneur.partages.enAttente.value.size)
        }
    }
}
