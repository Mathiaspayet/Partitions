package fr.partitions.lecteur

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import fr.partitions.lecteur.annotations.LocalFabriqueSaisie
import fr.partitions.lecteur.annotations.SaisieFactice
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.ProfilsCapture.TELEPHONE
import fr.partitions.lecteur.essai.ProfilsCapture.TELEPHONE_COUCHE
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.imports.EcranRecues
import fr.partitions.lecteur.lecture.EcranLecture
import fr.partitions.lecteur.maj.ContenuMiseAJour
import fr.partitions.lecteur.maj.MiseAJour
import fr.partitions.lecteur.synchro.AttenteWifi
import fr.partitions.lecteur.synchro.ContenuPremiereSynchro
import fr.partitions.lecteur.synchro.Progression
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.tournepage.EcranPedale
import fr.partitions.lecteur.ui.bibliotheque.EcranBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.etat.ActionsEtat
import fr.partitions.lecteur.ui.etat.ContenuEtatSynchro
import fr.partitions.lecteur.ui.etat.DonneesEtatSynchro
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.util.TimeZone

/**
 * Les écrans principaux sur un téléphone (§12.1), tenu droit puis couché, avec la taille de texte d'Android
 * normale puis agrandie (1,3) : rien hors de portée du doigt, rien de caché sans défilement. Les écrans
 * sont ceux de la tablette ; ce sont leurs dispositions qui changent (`TailleEcran`).
 *
 * Huit captures seulement ([REFERENCES]) : les écrans qui changent le plus. Les autres cas sont contrôlés
 * sans image, pour ne pas alourdir la CI.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class EcransTelephoneTest(private val profil: ProfilsCapture, private val police: Float) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1}")
        fun parametres() = listOf(1f, 1.3f).flatMap { police -> ProfilsCapture.telephones().map { it + police } }

        private val REFERENCES = setOf(
            Triple("lecture-proposition-scene", TELEPHONE, 1f),
            Triple("lecture-barre", TELEPHONE_COUCHE, 1f),
            Triple("annotations-outils", TELEPHONE, 1f),
            Triple("bibliotheque-accueil", TELEPHONE, 1f),
            Triple("setlist-probleme", TELEPHONE, 1f),
            Triple("edition-setlist", TELEPHONE, 1.3f),
            Triple("oeuvre-ma-partie", TELEPHONE_COUCHE, 1f),
            Triple("synchro-premiere-donnees-mobiles", TELEPHONE, 1f),
        )
    }

    @get:Rule
    val capture = RegleCapture(profil, police)

    private val compose get() = capture.compose
    private val couche get() = profil == TELEPHONE_COUCHE
    private val montage = MontageEssai()
    private val fuseau = TimeZone.getDefault()
    private lateinit var essai: ConteneurEssai

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(essai.conteneur)
        EssaiBibliotheque.miniatures(essai.conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    private fun afficher(contenu: @Composable () -> Unit) = capture.afficher {
        montage.Contenu {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalFabriqueSaisie provides { SaisieFactice() }) { contenu() }
        }
    }

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    /** Tout est à portée du doigt, aucun mot n'est coupé en deux ; photographie l'écran s'il fait partie des références. */
    private fun controler(nom: String) {
        assertEquals("$nom ($profil, police $police)", emptyList<String>(), compose.defautsDeToucher())
        assertEquals("$nom : mots coupés ($profil, police $police)", emptyList<String>(), compose.motsCoupes())
        if (Triple(nom, profil, police) in REFERENCES) capture.photographier(nom)
    }

    // --- Lecteur ---

    @Test
    fun `lecteur - barre complete, proposition de scene, et tous les morceaux dans Aller a`() {
        afficher { EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR), NavigateurInerte) }
        attendre(hasTestTag("proposition-scene"))
        attendre(hasTestTag("pages"))
        for (bouton in listOf("Aller à", "Parties", "Affichage", "Page", "Annoter", "Scène", "Pas maintenant", "Entrer en scène")) {
            compose.onNodeWithText(bouton).assertIsDisplayed()
        }
        controler("lecture-proposition-scene")
        compose.onNodeWithText("Aller à").performClick()
        attendre(hasTestTag("panneau-aller_a"))
        controler("lecture-panneau-aller-a")
        // Le panneau ne couvre pas la barre, qui sert à le refermer.
        val barre = compose.onNodeWithText("Aller à").fetchSemanticsNode().boundsInRoot
        val panneau = compose.onNodeWithTag("panneau-aller_a").fetchSemanticsNode().boundsInRoot
        assertTrue("panneau $panneau sous le bouton $barre", panneau.top >= barre.bottom - 1)
        compose.onNodeWithText("Valse en la mineur", substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `lecteur - couche, la page prend toute la largeur, et l'ecran dit pourquoi`() {
        afficher { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), NavigateurInerte) }
        attendre(hasTestTag("barre-lecture"))
        attendre(hasTestTag("pages"))
        controler("lecture-barre")
        compose.onNodeWithText("Affichage").performClick()
        attendre(hasTestTag("panneau-affichage"))
        controler("lecture-panneau-affichage")
        if (couche) {
            compose.onNodeWithTag("mode-ecran-bas").performScrollTo().assertIsDisplayed()
        } else {
            compose.onNodeWithTag("mode-ecran-bas").assertDoesNotExist()
        }
    }

    @Test
    fun `annotations - la barre laisse voir la musique`() {
        afficher { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), NavigateurInerte) }
        attendre(hasTestTag("pages"))
        compose.onNodeWithText("Annoter").performClick()
        attendre(hasTestTag("barre-annotations"))
        compose.onNodeWithText("Terminer").assertIsDisplayed()
        controler("annotations-outils")
        val ecran = compose.onNodeWithTag("ecran:Lecture").fetchSemanticsNode().boundsInRoot
        val barre = compose.onNodeWithTag("barre-annotations").fetchSemanticsNode().boundsInRoot
        assertTrue("barre $barre dans $ecran", barre.height < ecran.height * 0.45f)
        // Tenu droit, une page laisse libre le bas de l'écran : la barre s'y met.
        if (!couche) assertTrue("barre en bas : $barre", barre.top > ecran.height / 2)
    }

    // --- Bibliothèque, fiches, setlists, reçues ---

    @Test
    fun accueil() {
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendre(hasTestTag("carte-du-jour"))
        attendre(hasText("Prête hors ligne", substring = true))
        attendre(hasTestTag("rubrique:accueil"))
        controler("bibliotheque-accueil")
    }

    @Test
    fun `rubrique des recues - l'explication garde sa place a cote du bouton`() {
        afficher { EcranBibliotheque(NavigateurInerte) }
        attendre(hasTestTag("rubrique:recues"))
        compose.onNodeWithTag("rubrique:recues").performScrollTo().performClick()
        attendre(hasText("Gérer les partitions reçues"))
        controler("bibliotheque-recues")
    }

    @Test
    fun `bandeau avec une action longue - le texte garde la largeur de l'ecran`() {
        var appuis = 0
        afficher { BandeauInfo(MoteurSynchro.TEXTE_GARDE_FOU, action = "Retirer quand même…", surAction = { appuis++ }) }
        controler("bandeau-action-longue")
        val texte = compose.onNodeWithText(MoteurSynchro.TEXTE_GARDE_FOU).fetchSemanticsNode().boundsInRoot
        val ecran = compose.onRoot().fetchSemanticsNode().boundsInRoot
        assertTrue("texte $texte dans $ecran", texte.width > ecran.width * 0.6f)
        compose.onNodeWithText("Retirer quand même…").performClick()
        assertEquals(1, appuis)
    }

    @Test
    fun `fiche d'oeuvre - ma partie et toutes les parties sont atteignables`() {
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, HARMONIE), NavigateurInerte) }
        attendre(hasText("Lire ma partie"))
        attendre(hasText("Conducteur"))
        controler("oeuvre-ma-partie")
        // Le numéro du pupitre distingue les parties : le nom n'est jamais abrégé.
        val trompette = compose.onNodeWithText("Trompette en Si♭ 2").performScrollTo().fetchSemanticsNode()
        val mesure = mutableListOf<TextLayoutResult>().also { trompette.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
        assertFalse("nom abrégé", (0 until mesure.lineCount).any(mesure::isLineEllipsized))
        compose.onNodeWithText("Conducteur").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Je ne joue pas ce morceau").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `setlist avec un probleme`() {
        afficher { EcranSetlist(RouteSetlist(uuid("setlist:repetition-jeudi")), NavigateurInerte) }
        attendre(hasTestTag("tout-telecharger"))
        attendre(hasTestTag("element:e1"))
        for (bouton in listOf("Jouer la setlist", "Tout télécharger maintenant", "Modifier", "Dupliquer")) compose.onNodeWithText(bouton).assertExists()
        controler("setlist-probleme")
    }

    @Test
    fun `modifier une setlist`() {
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), NavigateurInerte) }
        attendre(hasTestTag("edition:e1"))
        controler("edition-setlist")
        compose.onNodeWithTag("ajouter-morceau").performClick()
        attendre(hasTestTag("panneau-morceau"))
        controler("edition-ajout-morceau")
        compose.onNodeWithText("Toute la bibliothèque").assertIsDisplayed()
    }

    @Test
    fun `supprimer une recue - on peut toujours annuler`() {
        afficher { EcranRecues(NavigateurInerte, scannerDisponible = true) }
        attendre(hasText("Supprimer"))
        controler("recues-liste")
        compose.onNodeWithText("Supprimer").performScrollTo().performClick()
        attendre(hasText("Supprimer « Valse en la mineur » ?"))
        controler("recues-supprimer")
        compose.onNodeWithText("Annuler").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `reglages de la pedale - les noms des touches tiennent sur une ligne`() {
        afficher { EcranPedale(NavigateurInerte) }
        attendre(hasTestTag("action:SUIVANTE"))
        controler("tournepage-reglages-pedale")
        val nom = compose.onNode(hasText("Page suivante") and hasAnyAncestor(hasTestTag("action:SUIVANTE"))).performScrollTo()
        val lignes = mutableListOf<TextLayoutResult>().also { nom.fetchSemanticsNode().config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single().lineCount
        assertEquals(1, lignes)
    }

    @Test
    fun `ecran vide - son bouton reste atteignable`() {
        var appuis = 0
        val texte = "Reliez-la pour y copier vos partitions : sur le site, ouvrez la page des tablettes et scannez le code affiché. "
        afficher { EcranVide("Cette tablette n'est pas encore reliée au NAS", texte.repeat(3), action = "Relier la tablette", surAction = { appuis++ }) }
        compose.onNodeWithText("Relier la tablette").performScrollTo().performClick()
        assertEquals(1, appuis)
    }

    // --- Données mobiles (§12.4) ---

    private val attente = ResultatSynchro(
        IssueSynchro.TERMINEE, HorlogesEssai().maintenant, fichiersManquants = 128, attenteWifi = AttenteWifi(128, 312_000_000),
    )

    @Test
    fun `premiere synchro en donnees mobiles - dit ce qui attend, et propose de le telecharger`() {
        var demande = 0
        var ouverte = 0
        afficher { ContenuPremiereSynchro(attente, Progression(), {}, { ouverte++ }, {}, {}, { demande++ }) }
        controler("synchro-premiere-donnees-mobiles")
        compose.onNodeWithText("Données mobiles : 128 partitions (312 Mo) attendent le Wi-Fi.").assertExists()
        compose.onNodeWithText("C'est prêt").assertDoesNotExist()
        compose.onNodeWithText("Télécharger maintenant (312 Mo)").performScrollTo().performClick()
        compose.onNodeWithText("Ouvrir la bibliothèque").performScrollTo().performClick()
        assertEquals(1 to 1, demande to ouverte)
    }

    @Test
    fun `etat de la synchro en donnees mobiles - telecharger quand meme`() {
        var demande = 0
        afficher {
            ContenuEtatSynchro(DonneesEtatSynchro(maintenant = HorlogesEssai().maintenant, dernier = attente), actions = ActionsEtat(surTelecharger = { demande++ }))
        }
        controler("etat-synchro-donnees-mobiles")
        compose.onNodeWithTag("etat:attente-wifi").performScrollTo().assertIsDisplayed()
        compose.onNodeWithTag("etat:telecharger").performScrollTo().performClick()
        assertEquals(1, demande)
    }

    @Test
    fun `mise a jour en donnees mobiles - dit qu'elle attend, et propose de la telecharger`() {
        var demande = 0
        afficher {
            ContenuMiseAJour(
                versionInstallee = "1.4.0", codeInstalle = 14, version = null, message = null, enScene = false, enCours = false, verifie = false,
                surInstaller = {}, surVerifier = {}, surRetour = {},
                enAttente = MiseAJour.VersionEnAttente("1.5.0", 38_000_000), surTelecharger = { demande++ },
            )
        }
        controler("maj-attente-wifi")
        compose.onNodeWithText("Une nouvelle version (1.5.0) attend le Wi-Fi").assertExists()
        compose.onNodeWithText("38 Mo", substring = true).assertExists()
        compose.onNodeWithText("Télécharger maintenant").performScrollTo().performClick()
        assertEquals(1, demande)
    }

    @Test
    fun `etat de la synchro en scene - rien a telecharger`() {
        afficher { ContenuEtatSynchro(DonneesEtatSynchro(maintenant = HorlogesEssai().maintenant, dernier = attente, enScene = true)) }
        compose.onNodeWithTag("etat:telecharger").assertDoesNotExist()
        compose.onNodeWithTag("etat:synchroniser").assertIsNotEnabled()
    }
}
