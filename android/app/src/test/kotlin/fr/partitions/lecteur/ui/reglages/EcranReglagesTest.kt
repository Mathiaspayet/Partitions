package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performClick
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.imports.NavigateurNote
import fr.partitions.lecteur.reglages.Apparence
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.navigation.ModePage
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Les réglages sur la tablette classique (liste et rubrique côte à côte) et sur la liseuse (la liste, puis chaque rubrique dans
 * son écran) : chaque rubrique photographiée, et les réglages bien écrits.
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

    /** La rubrique ouverte à la place de la liste (sur la liseuse ; à côté d'elle sur la tablette). */
    private var ouverte by mutableStateOf<Rubrique?>(null)

    private fun afficherReglages() {
        DonneesEssai.remplir(conteneur)
        capture.afficher {
            if (visible) {
                CompositionLocalProvider(LocalConteneur provides conteneur, LocalPlaceLibre provides PLACE_LIBRE) {
                    ouverte?.let { EcranRubrique(it, navigateur) } ?: PageRubriques(navigateur)
                }
            }
        }
    }

    /** Ouvre une rubrique depuis la liste : à côté sur la tablette, dans son propre écran sur la liseuse. */
    private fun ouvrir(rubrique: Rubrique) {
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("rangee:SYNCHRONISATION").fetchSemanticsNodes().isNotEmpty() }
        // Par l'action de clic (pas un toucher) : pas d'onde de toucher dessinée par Android, dont la
        // durée ne suit pas l'horloge du test et rendrait les captures changeantes.
        if (compose.onAllNodesWithTag("rangee:${rubrique.name}").fetchSemanticsNodes().isEmpty()) compose.onNodeWithText("Suivante").performClick()
        compose.onNodeWithTag("rangee:${rubrique.name}").performSemanticsAction(SemanticsActions.OnClick)
        if (liseuse) {
            compose.waitForIdle()
            assertEquals(listOf(rubrique.route), navigateur.routes)
            navigateur.routes.clear()
            ouverte = rubrique
        }
        compose.onNodeWithTag("rubrique:${rubrique.titre}").assertIsDisplayed()
    }

    /** Un choix dans un menu : on l'ouvre par sa description, puis on touche l'option. */
    private fun choisirDansMenu(menu: String, option: String) {
        compose.onNode(hasContentDescription(menu, substring = true) and hasClickAction()).performSemanticsAction(SemanticsActions.OnClick)
        compose.waitForIdle()
        compose.onNodeWithTag(option).performSemanticsAction(SemanticsActions.OnClick)
        compose.waitForIdle()
    }

    private fun toucher(tag: String) = compose.onNodeWithTag(tag).performSemanticsAction(SemanticsActions.OnClick)

    @Test
    fun `la liste dit la valeur de chaque rubrique`() {
        afficherReglages()
        // Une ligne par rubrique, avec sa valeur actuelle.
        attendre("Une page à la fois")
        attendre("Doigt et stylet")
        attendre("Toucher seulement")
        capture.photographier("reglages-liste")
        if (liseuse) compose.onNodeWithText("Suivante").performClick()
        attendre("12,5 Go libres")
        attendre("Mes parties", sousChaine = true)
        if (liseuse) capture.photographier("reglages-liste-2")
        toucher("rangee:AIDE")
        assertEquals(listOf<Any>(RouteAide), navigateur.routes)
    }

    @Test
    fun lecture() {
        afficherReglages()
        // Sur la tablette, elle est ouverte d'emblée à droite de la liste.
        if (liseuse) ouvrir(Rubrique.LECTURE) else compose.waitUntil(5_000) { compose.onAllNodesWithTag("rubrique:Lecture").fetchSemanticsNodes().isNotEmpty() }
        choisirDansMenu("Pages", "mode:deux_pages")
        reglages { it.modePage.type == ModePage.DEUX_PAGES }
        // « Tourner » n'existe qu'avec deux pages.
        compose.onNodeWithText("Deux pages").performSemanticsAction(SemanticsActions.OnClick)
        reglages { it.modePage.avance == 2 }
        capture.photographier("reglages-lecture")
        if (liseuse) {
            compose.onNodeWithContentDescription("Augmenter : Nettoyer l'écran").performClick()
            val avant = ReglagesAppareil().nettoyageEinkPages
            reglages { it.nettoyageEinkPages == avant + 1 }
        } else {
            compose.onNodeWithContentDescription("Sépia").performSemanticsAction(SemanticsActions.OnClick)
            reglages { it.themeLecture == ThemeLecture.SEPIA }
        }
    }

    @Test
    fun `apparence, et le choix du type d'ecran est enregistre`() {
        afficherReglages()
        ouvrir(Rubrique.APPARENCE)
        capture.photographier("reglages-apparence")
        if (liseuse) {
            compose.onAllNodesWithText("Couleurs").assertCountEquals(0) // une liseuse n'a pas de version sombre
        } else {
            compose.onNode(hasContentDescription("Couleurs", substring = true) and hasClickAction()).performSemanticsAction(SemanticsActions.OnClick)
            compose.waitForIdle()
            compose.onNodeWithText("Sombre").performSemanticsAction(SemanticsActions.OnClick)
            reglages { it.apparence == Apparence.SOMBRE }
        }
        toucher(if (liseuse) "profil:classique" else "profil:eink")
        val attendu = if (liseuse) ProfilEcran.CLASSIQUE else ProfilEcran.EINK
        val r = reglages { it.profilEcran == attendu }
        assertTrue("le choix est marqué comme fait par la personne", r.profilEcranChoisi)
    }

    @Test
    fun `tourne-page`() {
        afficherReglages()
        ouvrir(Rubrique.TOURNE_PAGE)
        attendre("Pas encore apprise")
        capture.photographier("reglages-tournepage")
        // L'apprentissage pas à pas s'ouvre à la place de la rubrique, sans changer d'écran.
        compose.onNodeWithText("Apprendre pas à pas").performClick()
        attendre("Apprendre la pédale")
        assertTrue(navigateur.routes.isEmpty())
        capture.photographier("reglages-tournepage-assistant")
        // Passer les deux étapes, puis terminer, ramène à la rubrique (rien n'est appris).
        repeat(2) { compose.onNodeWithText("Passer").performClick() }
        attendre("Aucune touche apprise")
        compose.onNodeWithText("Terminer").performClick()
        attendre("Apprendre pas à pas")
        // Les boutons de volume : troisième page sur la liseuse, plus bas sur la tablette.
        if (liseuse) {
            repeat(2) {
                compose.onAllNodesWithTag("reglage-volume").assertCountEquals(0)
                // Le bouton de page (la carte d'essai montre aussi « Suivante »).
                compose.onNode(hasText("Suivante") and hasClickAction()).performClick()
            }
            capture.photographier("reglages-tournepage-3")
        }
        toucher("reglage-volume")
        reglages { it.pedale.volume }
    }

    @Test
    fun `annotations`() {
        afficherReglages()
        ouvrir(Rubrique.ANNOTATIONS)
        attendre("Annotations de l'autre compte")
        capture.photographier("reglages-annotations")
        compose.onNodeWithText("Stylet seulement").performClick()
        reglages { it.styletSeulement }
    }

    @Test
    fun `mode scene`() {
        afficherReglages()
        ouvrir(Rubrique.SCENE)
        toucher("reglage-epinglage")
        reglages { it.epinglageEnScene }
    }

    @Test
    fun `synchronisation`() {
        afficherReglages()
        ouvrir(Rubrique.SYNCHRONISATION)
        attendre("Aujourd'hui à ", sousChaine = true)
        capture.photographier("reglages-synchronisation")
        toucher("etat:mobile")
        reglages { !it.telechargerEnMobile }
        toucher("etat:relier")
        assertEquals(listOf<Any>(RouteAppairage()), navigateur.routes)
        // L'aide de la rubrique.
        compose.onNodeWithContentDescription("Aide").performClick()
        assertEquals(RouteSujetAide("tablettes"), navigateur.routes.last())
    }

    @Test
    fun `tablette, liberer de la place`() {
        afficherReglages()
        ouvrir(Rubrique.TABLETTE)
        attendre("12,5 Go libres", sousChaine = true)
        compose.onNodeWithText("Libérer de la place").performClick()
        attendre("Rien à retirer : tout ce qui est sur la tablette sert encore.")
        capture.photographier("reglages-tablette")
        compose.onNodeWithText("Fermer").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText("Rien à retirer", substring = true).fetchSemanticsNodes().isEmpty() }
        compose.onNodeWithText("Libérer de la place").assertIsDisplayed()
    }

    @Test
    fun `tablette, effacer les donnees apres avoir dit ce qui sera perdu`() {
        afficherReglages()
        ouvrir(Rubrique.TABLETTE)
        compose.onNodeWithText("Effacer la tablette").performClick()
        attendre("1 partition reçue n'a pas encore été envoyée au NAS : elle sera perdue.", sousChaine = true)
        capture.photographier("reglages-effacer")
        // « Annuler » ne touche à rien.
        compose.onNodeWithText("Annuler").performClick()
        assertTrue(conteneur.base.envois().tous().isNotEmpty())
        compose.onNodeWithText("Effacer la tablette").performClick()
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
        compose.onNodeWithText("Mise à jour").performClick()
        assertEquals(listOf<Any>(RouteMiseAJour), navigateur.routes)
    }

    @Test
    fun `partitions gardees sur la tablette`() {
        DonneesEssai.remplir(conteneur)
        ouverte = Rubrique.PERIMETRE
        afficherReglages()
        compose.onNodeWithTag("ecran:Partitions gardées").assertIsDisplayed()
        attendre("4 partitions", sousChaine = true)
        capture.photographier("reglages-perimetre")
        choisirDansMenu("Partitions gardées", "perimetre:${Perimetres.TOUT}")
        reglages { it.perimetre == Perimetres.TOUT }
        compose.onNodeWithContentDescription("Retour").performClick()
        assertEquals(1, navigateur.retours)
    }

    @Test
    fun `l'autre compte, les autres comptes, ou personne`() {
        ouverte = Rubrique.PERIMETRE
        afficherReglages()
        attendre("Parties de l'autre compte")
        DonneesEssai.compte(conteneur, "noa", "Noa")
        attendre("Parties des autres comptes")
        // Plus personne ne partage avec ce compte : la question ne se pose plus.
        DonneesEssai.retirerCompte(conteneur, "noa")
        DonneesEssai.retirerCompte(conteneur, "sacha")
        compose.waitUntil(10_000) { compose.onAllNodesWithText("Parties de", substring = true).fetchSemanticsNodes().isEmpty() }
    }
}
