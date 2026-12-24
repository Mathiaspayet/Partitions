package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isOn
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.printToString
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CANON
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.GROUPE_POP
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import java.util.TimeZone
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Captures des écrans de la bibliothèque, des fiches d'œuvre et des setlists, sur la tablette
 * classique et sur la liseuse e-ink, avec les données d'essai (cas réalistes, listes vides, listes
 * longues). Enregistrer : `gradle-verrou.sh :app:recordRoborazziDebug`, puis REGARDER chaque PNG de
 * src/test/screenshots/ ; vérifier : `:app:verifyRoborazziDebug`.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesBibliothequeTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val compose get() = capture.compose
    private lateinit var essai: ConteneurEssai
    private val fuseau = TimeZone.getDefault()
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        // Les heures affichées sont celles de la tablette : on fixe le fuseau pour des captures stables.
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(profil.profil)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    private fun remplir() {
        DonneesEssai.remplir(essai.conteneur)
        EssaiBibliotheque.miniatures(essai.conteneur)
    }

    private fun afficher(contenu: @Composable () -> Unit) =
        capture.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { contenu() } } }

    private fun attendreTexte(texte: String) = try {
        compose.waitUntil(10_000) { compose.onAllNodesWithText(texte, substring = true).fetchSemanticsNodes().isNotEmpty() }
    } catch (e: Throwable) {
        println("DEBUG-ARBRE " + compose.onRoot(useUnmergedTree = true).printToString())
        throw e
    }

    private fun attendreTag(tag: String) = compose.waitUntil(10_000) { compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }

    // --- Accueil -------------------------------------------------------------------------------

    @Test
    fun accueil() {
        remplir()
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendreTag("carte-du-jour")
        attendreTexte("Prête hors ligne")
        attendreTexte("Reprendre") // « Ouvertes récemment » avant le modèle « Cartes »
        capture.photographier("bibliotheque-accueil")
    }

    @Test
    fun accueilAvecBandeaux() {
        remplir()
        EssaiBibliotheque.annotationAncienne(essai.conteneur)
        ServicesBibliotheque.brancherSynchro(essai.conteneur, SynchroEssai(injoignable = true))
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendreTag("bandeau-annotations")
        attendreTag("bandeau-nas")
        attendreTexte("Prête hors ligne")
        capture.photographier("bibliotheque-bandeaux")
    }

    @Test
    fun accueilTabletteNonReliee() {
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendreTexte("Relier la tablette")
        // L'écran vide le dit : pas de bandeau d'état en plus (jamais deux fois le même message).
        compose.onAllNodesWithText("La tablette n'est pas encore reliée", substring = true).assertCountEquals(0)
        capture.photographier("bibliotheque-non-reliee")
    }

    @Test
    fun rubriqueFormation() {
        remplir()
        afficher { EcranBibliotheque(NavigateurInerte) }
        compose.ouvrirRubrique("formation:$BIG_BAND")
        attendreTexte("When the Saints")
        capture.photographier("bibliotheque-formation")
    }

    @Test
    fun rechercheInstantanee() {
        remplir()
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendreTag("carte-du-jour")
        compose.onNodeWithTag("recherche").performTextInput("joie")
        attendreTag("resultats")
        capture.photographier("bibliotheque-recherche")
    }

    @Test
    fun rubriqueRecues() {
        remplir()
        afficher { EcranBibliotheque(NavigateurInerte) }
        compose.ouvrirRubrique("recues")
        attendreTexte("Valse en la mineur")
        capture.photographier("bibliotheque-recues")
    }

    @Test
    fun nombreusesOeuvres() {
        remplir()
        EssaiBibliotheque.nombreuses(essai.conteneur)
        afficher { EcranBibliotheque(NavigateurInerte) }
        compose.ouvrirRubrique("toutes")
        attendreTexte("Adagio pour cordes")
        capture.photographier("bibliotheque-nombreuses")
    }

    // --- Formation et recherche ----------------------------------------------------------------

    @Test
    fun ecranFormation() {
        remplir()
        afficher { EcranFormation(RouteFormation(HARMONIE), NavigateurInerte) }
        attendreTexte("Danse hongroise") // première page de la liseuse
        capture.photographier("formation-harmonie")
    }

    @Test
    fun ecranRecherche() {
        remplir()
        afficher { EcranRecherche(NavigateurInerte) }
        attendreTag("recherche")
        compose.onNodeWithTag("recherche").performTextInput("strauss")
        attendreTag("resultats")
        capture.photographier("recherche")
    }

    // --- Fiches d'œuvre ------------------------------------------------------------------------

    @Test
    fun ficheMaPartie() {
        remplir()
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, HARMONIE), NavigateurInerte) }
        attendreTexte("Ouvrir ma partie")
        capture.photographier("oeuvre-ma-partie")
    }

    /** Au répertoire de deux formations : en cours dans l'une, archivé dans l'autre ; mes saxophones d'abord. */
    @Test
    fun ficheArchivee() {
        remplir()
        EssaiBibliotheque.saxophones(essai.conteneur)
        EssaiBibliotheque.auBigBand(essai.conteneur, "ode")
        afficher { EcranOeuvre(RouteOeuvre(oeuvreSax("ode"), HARMONIE_SAX), NavigateurInerte) }
        attendreTexte("Ouvrir ma partie")
        capture.photographier("oeuvre-archivee")
    }

    @Test
    fun fichePasSurLaTablette() {
        remplir()
        afficher { EcranOeuvre(RouteOeuvre(uuid("oeuvre:saints"), BIG_BAND), NavigateurInerte) }
        attendreTexte("Pas encore sur cet appareil")
        capture.photographier("oeuvre-pas-sur-tablette")
    }

    @Test
    fun ficheTacet() {
        remplir()
        afficher { EcranOeuvre(RouteOeuvre(CANON, GROUPE_POP), NavigateurInerte) }
        compose.waitUntil(10_000) { compose.onAllNodes(hasTestTag("tacet") and isOn()).fetchSemanticsNodes().isNotEmpty() }
        capture.photographier("oeuvre-tacet")
    }

    @Test
    fun fichePasDePartie() {
        remplir()
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, BIG_BAND), NavigateurInerte) }
        attendreTexte("Pas de partie pour")
        capture.photographier("oeuvre-pas-de-partie")
    }

    // --- Setlists ------------------------------------------------------------------------------

    @Test
    fun listeDesSetlists() {
        remplir()
        afficher { EcranSetlists(NavigateurInerte) }
        attendreTexte("Concert de printemps")
        attendreTexte("1 problème")
        capture.photographier("setlists")
    }

    @Test
    fun listeDesSetlistsVide() {
        afficher { EcranSetlists(NavigateurInerte) }
        attendreTexte("Aucune setlist")
        capture.photographier("setlists-vide")
    }

    @Test
    fun setlistPrete() {
        remplir()
        afficher { EcranSetlist(RouteSetlist(CONCERT_DU_JOUR), NavigateurInerte) }
        attendreTexte("Prête hors ligne")
        attendreTag("element:e7")
        capture.photographier("setlist-concert")
    }

    @Test
    fun setlistAvecProbleme() {
        remplir()
        afficher { EcranSetlist(RouteSetlist(uuid("setlist:repetition-jeudi")), NavigateurInerte) }
        attendreTag("tout-telecharger")
        capture.photographier("setlist-probleme")
    }

    @Test
    fun setlistLongue() {
        remplir()
        val longue = EssaiBibliotheque.nombreuses(essai.conteneur)
        afficher { EcranSetlist(RouteSetlist(longue), NavigateurInerte) }
        attendreTag("element:e1")
        capture.photographier("setlist-longue")
    }

    @Test
    fun modifierUneSetlist() {
        remplir()
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), NavigateurInerte) }
        attendreTag("enregistrer")
        if (profil == ProfilsCapture.LISEUSE) attendreTag("edition:e1") else attendreTag("poignee:e1")
        compose.onNodeWithTag("edition:e2").performClick()
        capture.photographier("edition-setlist")
    }

    @Test
    fun nouvelleSetlist() {
        remplir()
        afficher { EcranEditionSetlist(RouteEditionSetlist(), NavigateurInerte) }
        attendreTag("champ-titre")
        capture.photographier("edition-nouvelle")
    }

    @Test
    fun ajouterUnMorceau() {
        remplir()
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), NavigateurInerte) }
        attendreTag("ajouter-morceau")
        compose.onNodeWithTag("ajouter-morceau").performClick()
        attendreTag("panneau-morceau")
        compose.onNodeWithTag("ajouter:${uuid("oeuvre:jesu")}").performClick()
        attendreTexte("ajouté à la setlist")
        capture.photographier("edition-ajout-morceau")
    }
}
