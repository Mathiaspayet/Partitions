package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasAnyDescendant
import androidx.compose.ui.test.performClick
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.imports.NavigateurNote
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.navigation.RouteReglagesPerimetre
import fr.partitions.lecteur.ui.navigation.RouteReglagesScene
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.noyau.modeles.Perimetres
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Les réglages sur la tablette classique (liste et rubrique côte à côte) et sur la liseuse (liste,
 * puis la rubrique en plein écran) : chaque rubrique photographiée, et les réglages bien écrits.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class EcranReglagesTest(private val profil: ProfilsCapture) {
    companion object {
        /** Une place libre fixe (12,5 Go), pour des captures identiques sur toutes les machines. */
        private val PLACE_LIBRE: (java.io.File) -> Long = { 12_500_000_000L }

        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil)
    private val conteneur get() = essai.conteneur
    private val navigateur = NavigateurNote()
    private val compose get() = capture.compose
    private val liseuse get() = profil == ProfilsCapture.LISEUSE

    /** Faux : l'écran est retiré (ses lectures de la base s'arrêtent avant qu'on la ferme). */
    private var visible by mutableStateOf(true)

    @After
    fun fermer() {
        visible = false
        compose.waitForIdle()
        essai.fermer()
    }

    private fun attendre(texte: String, sousChaine: Boolean = false) =
        compose.waitUntil(5_000) { compose.onAllNodesWithText(texte, substring = sousChaine).fetchSemanticsNodes().isNotEmpty() }

    /**
     * Attend que les réglages enregistrés vérifient `condition` : l'écriture part du fil principal
     * (qu'il ne faut donc pas bloquer) et DataStore écrit sur un autre fil.
     */
    private fun reglages(condition: (ReglagesAppareil) -> Boolean): ReglagesAppareil {
        compose.waitUntil(5_000) { condition(conteneur.reglagesActuels.value) }
        return conteneur.reglagesActuels.value
    }

    private fun afficherReglages() {
        DonneesEssai.remplir(conteneur)
        capture.afficher {
            if (visible) CompositionLocalProvider(LocalConteneur provides conteneur, LocalPlaceLibre provides PLACE_LIBRE) { EcranReglages(navigateur) }
        }
    }

    /** Ouvre une rubrique depuis la liste (sur la tablette classique, la liste reste à gauche). */
    private fun ouvrir(rubrique: Rubrique) {
        // Par l'action de clic (pas un toucher) : pas d'onde de toucher dessinée par Android, dont la
        // durée ne suit pas l'horloge du test et rendrait les captures changeantes.
        compose.onNodeWithText(rubrique.titre).performSemanticsAction(SemanticsActions.OnClick)
        compose.onNodeWithTag("rubrique:${rubrique.titre}").assertIsDisplayed()
    }

    @Test
    fun `affichage, et le choix du type d'ecran est enregistre`() {
        afficherReglages()
        compose.onNodeWithTag("ecran:Réglages").assertIsDisplayed()
        if (liseuse) {
            // Sur la liseuse, d'abord la liste des rubriques, chacune avec son résumé.
            compose.onNodeWithText("Liseuse e-ink · thème original · une page à la fois").assertIsDisplayed()
            capture.photographier("reglages-liste")
            ouvrir(Rubrique.AFFICHAGE)
        } else {
            // Sur la tablette, la rubrique Affichage est ouverte d'emblée à droite de la liste.
            compose.onNodeWithTag("rubrique:Affichage").assertIsDisplayed()
        }
        capture.photographier("reglages-affichage")
        compose.onNodeWithText(if (liseuse) "Tablette classique" else "Liseuse à encre électronique (e-ink)").performClick()
        val attendu = if (liseuse) ProfilEcran.CLASSIQUE else ProfilEcran.EINK
        val r = reglages { it.profilEcran == attendu }
        assertTrue("le choix est marqué comme fait par la personne", r.profilEcranChoisi)
        if (liseuse) {
            // Retour à la liste, pas à l'écran précédent.
            compose.onNodeWithContentDescription("Retour").performClick()
            attendre("Mode scène")
            assertEquals(0, navigateur.retours)
        }
    }

    @Test
    fun `tourne-page`() {
        afficherReglages()
        ouvrir(Rubrique.TOURNE_PAGE)
        // Les vraies sections du module tourne-page, dans la rubrique même (plus d'écran provisoire).
        attendre("Pédale Bluetooth et boutons de page")
        capture.photographier("reglages-tournepage")
        // L'apprentissage pas à pas s'ouvre à la place de la section, sans changer d'écran.
        compose.onNodeWithText("Apprendre pas à pas").performClick()
        attendre("Apprendre la pédale")
        assertTrue(navigateur.routes.isEmpty())
        capture.photographier("reglages-tournepage-assistant")
        // « Plus tard » ramène à la section (rien n'est appris).
        compose.onNodeWithText("Plus tard").performClick()
        attendre("Apprendre pas à pas")
        // Les boutons de volume (une section par page sur la liseuse ; plus bas sur la tablette).
        if (liseuse) {
            // Une carte par page : touches, délai anti-rebond, essai, puis les boutons de volume.
            repeat(3) {
                assertTrue(compose.onAllNodesWithText("Tourner les pages avec les boutons de volume").fetchSemanticsNodes().isEmpty())
                // Le bouton de page (la carte d'essai montre aussi « Suivante »).
                compose.onNode(hasText("Suivante") and hasClickAction()).performClick()
            }
        } else {
            // La liste des blocs, retrouvée par son identifiant : la carte qui sert à la reconnaître sort
            // de la composition en défilant.
            val liste = compose.onNode(hasScrollAction() and hasAnyDescendant(hasText("Pédale Bluetooth et boutons de page"))).fetchSemanticsNode().id
            compose.onNode(SemanticsMatcher("liste du tourne-page") { it.id == liste }).performScrollToNode(hasText("Tourner les pages avec les boutons de volume"))
        }
        attendre("Tourner les pages avec les boutons de volume")
        compose.onNodeWithText("Tourner les pages avec les boutons de volume").performClick()
        reglages { it.pedale.volume }
    }

    @Test
    fun `annotations`() {
        afficherReglages()
        ouvrir(Rubrique.ANNOTATIONS)
        capture.photographier("reglages-annotations")
        compose.onNodeWithText("Stylet seulement").performClick()
        reglages { it.styletSeulement }
    }

    @Test
    fun `le mode scene ouvre l'ecran du module scene`() {
        afficherReglages()
        compose.onNodeWithText("Mode scène").performClick()
        assertEquals(listOf<Any>(RouteReglagesScene), navigateur.routes)
    }

    @Test
    fun `synchronisation`() {
        afficherReglages()
        ouvrir(Rubrique.SYNCHRONISATION)
        attendre("Dernière synchronisation aujourd'hui", sousChaine = true)
        capture.photographier("reglages-synchronisation")
        if (capture.profil == ProfilsCapture.LISEUSE) compose.onNodeWithText("Suivante").performClick()
        compose.onNodeWithText("Télécharger aussi en 4G et 5G").performClick()
        reglages { !it.telechargerEnMobile }
        if (capture.profil == ProfilsCapture.LISEUSE) compose.onNodeWithText("Précédente").performClick()
        compose.onNodeWithText("Choisir les partitions gardées").performClick()
        compose.onNodeWithText("État de la synchronisation").performClick()
        assertEquals(listOf<Any>(RouteReglagesPerimetre, RouteEtatSynchro), navigateur.routes)
        // L'aide de la rubrique.
        compose.onNodeWithContentDescription("Aide").performClick()
        assertEquals(RouteSujetAide("tablettes"), navigateur.routes.last())
    }

    @Test
    fun `tablette, liberer de la place`() {
        afficherReglages()
        ouvrir(Rubrique.TABLETTE)
        attendre("L'appli occupe", sousChaine = true)
        compose.onNodeWithText("Libérer de la place…").performClick()
        attendre("Rien à retirer : tout ce qui est sur la tablette sert encore.")
        capture.photographier("reglages-tablette")
        compose.onNodeWithText("Fermer").performClick()
        attendre("Libérer de la place…")
    }

    @Test
    fun `tablette, effacer les donnees apres avoir dit ce qui sera perdu`() {
        afficherReglages()
        ouvrir(Rubrique.TABLETTE)
        attendre("L'appli occupe", sousChaine = true)
        if (liseuse) compose.onNodeWithText("Suivante").performClick()
        compose.onNodeWithText("Effacer les données…").performClick()
        attendre("1 partition reçue n'a pas encore été envoyée au NAS : elle sera perdue.", sousChaine = true)
        capture.photographier("reglages-effacer")
        // « Annuler » ne touche à rien.
        compose.onNodeWithText("Annuler").performClick()
        assertTrue(conteneur.base.envois().tous().isNotEmpty())
        compose.onNodeWithText("Effacer les données…").performClick()
        attendre("Tout effacer")
        compose.onNodeWithText("Tout effacer").performClick()
        compose.waitUntil(5_000) { navigateur.routes.isNotEmpty() }
        assertEquals(listOf<Any>(RoutePremierLancement), navigateur.routes)
        assertTrue(conteneur.base.envois().tous().isEmpty())
        assertTrue(conteneur.depot.lignes().isEmpty())
    }

    @Test
    fun `a propos`() {
        afficherReglages()
        ouvrir(Rubrique.A_PROPOS)
        compose.onNodeWithText("Version essai (1)").assertIsDisplayed()
        capture.photographier("reglages-apropos")
        compose.onNodeWithText("Aide").performClick()
        assertEquals(listOf<Any>(RouteAide), navigateur.routes)
    }

    @Test
    fun `partitions gardees sur la tablette`() {
        DonneesEssai.remplir(conteneur)
        capture.afficher {
            if (visible) CompositionLocalProvider(LocalConteneur provides conteneur, LocalPlaceLibre provides PLACE_LIBRE) { EcranReglagesPerimetre(navigateur) }
        }
        compose.onNodeWithTag("ecran:Partitions gardées sur la tablette").assertIsDisplayed()
        attendre("4 partitions", sousChaine = true)
        capture.photographier("reglages-perimetre")
        compose.onNodeWithText("Toute la bibliothèque").performClick()
        reglages { it.perimetre == Perimetres.TOUT }
        compose.onNodeWithContentDescription("Retour").performClick()
        assertEquals(1, navigateur.retours)
    }

    @Test
    fun `l'autre compte, les autres comptes, ou personne`() {
        DonneesEssai.remplir(conteneur)
        capture.afficher {
            if (visible) CompositionLocalProvider(LocalConteneur provides conteneur, LocalPlaceLibre provides PLACE_LIBRE) { EcranReglagesPerimetre(navigateur) }
        }
        attendre("Garder aussi les parties de l'autre compte")
        DonneesEssai.compte(conteneur, "noa", "Noa")
        attendre("Garder aussi les parties des autres comptes")
        // Plus personne ne partage avec ce compte : la question ne se pose plus.
        DonneesEssai.retirerCompte(conteneur, "noa")
        DonneesEssai.retirerCompte(conteneur, "sacha")
        compose.waitUntil(10_000) { compose.onAllNodesWithText("Garder aussi les parties", substring = true).fetchSemanticsNodes().isEmpty() }
    }

    @Test
    fun `affichage en ecran a part`() {
        capture.afficher {
            if (visible) CompositionLocalProvider(LocalConteneur provides conteneur, LocalPlaceLibre provides PLACE_LIBRE) { EcranReglagesAffichage(navigateur) }
        }
        compose.onNodeWithTag("ecran:Affichage").assertIsDisplayed()
        compose.onNodeWithText("Sépia").performClick()
        reglages { it.themeLecture.name == "SEPIA" }
    }
}
