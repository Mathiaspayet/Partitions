package fr.partitions.lecteur

import android.content.pm.PackageManager
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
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
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.annotations.LocalFabriqueSaisie
import fr.partitions.lecteur.annotations.SaisieFactice
import fr.partitions.lecteur.appairage.EcranAppairage
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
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
import fr.partitions.lecteur.essai.degager
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.imports.EcranRecues
import fr.partitions.lecteur.lecture.EcranLecture
import fr.partitions.lecteur.maj.ContenuMiseAJour
import fr.partitions.lecteur.maj.MiseAJour
import fr.partitions.lecteur.synchro.AttenteWifi
import fr.partitions.lecteur.synchro.ContenuPremiereSynchro
import fr.partitions.lecteur.synchro.Progression
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.ui.bibliotheque.EcranBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.partieSax
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.etat.ActionsEtat
import fr.partitions.lecteur.ui.etat.ContenuEtatSynchro
import fr.partitions.lecteur.ui.etat.DonneesEtatSynchro
import fr.partitions.lecteur.ui.etat.LocalPlaceDesMessages
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import java.util.TimeZone
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.GraphicsMode
import fr.partitions.lecteur.ui.reglages.EcranRubrique
import fr.partitions.lecteur.ui.reglages.Rubrique

/**
 * Les écrans principaux sur un téléphone (§12.1), tenu droit puis couché, avec la taille de texte d'Android
 * normale puis agrandie (1,3) : rien hors de portée du doigt, rien de caché sans défilement. Les écrans
 * sont ceux de la tablette ; ce sont leurs dispositions qui changent (`TailleEcran`).
 *
 * Quelques captures seulement ([REFERENCES]) : les écrans qui changent le plus. Les autres cas sont contrôlés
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
            Triple("lecture-setlist-bandeau", TELEPHONE, 1f),
            Triple("lecture-barre", TELEPHONE_COUCHE, 1f),
            Triple("annotations-outils", TELEPHONE, 1f),
            Triple("bibliotheque-accueil", TELEPHONE, 1f),
            Triple("coquille-formation", TELEPHONE, 1f),
            Triple("coquille-formation-police", TELEPHONE, 1.3f),
            Triple("coquille-formation-archives", TELEPHONE, 1f),
            Triple("oeuvre-archivee", TELEPHONE, 1f),
            Triple("setlist-probleme", TELEPHONE, 1f),
            Triple("edition-setlist", TELEPHONE, 1.3f),
            Triple("oeuvre-ma-partie", TELEPHONE_COUCHE, 1f),
            Triple("synchro-premiere-donnees-mobiles", TELEPHONE, 1f),
            Triple("synchro-appairage-lien-https", TELEPHONE, 1f),
        )

        /** Les écrans photographiés aussi en sombre. */
        private val DE_NUIT = setOf("lecture-panneau-affichage", "setlist-probleme", "edition-setlist", "recues-liste", "synchro-premiere-donnees-mobiles")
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
        if (nom in DE_NUIT && profil == TELEPHONE && police == 1f) {
            capture.sombre = true
            capture.photographier("$nom-nuit")
            capture.sombre = false
        }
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
    fun `lecteur - derniere page pleine d'un morceau, avec la barre et le bandeau Ensuite`() {
        // La page 2 du PDF d'essai (pleine) lue en dernier ; dans le concert, « Radetzky » s'enchaîne.
        val ligne = essai.conteneur.depot.ligne(RADETZKY_CLARINETTE)!!
        val ordre = JsonArray(listOf(0, 2, 1).map { JsonPrimitive(it) })
        essai.conteneur.depot.ecrire(ligne.copy(donnees = JsonObject(ligne.donnees + ("ordre_lecture" to ordre))))
        afficher { EcranLecture(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e1", position = 2), NavigateurInerte) }
        attendre(hasTestTag("proposition-scene"))
        attendre(hasTestTag("pages"))
        // Droit, la proposition d'entrer en scène prend la place du bandeau, le temps d'y répondre.
        if (!couche) compose.onNodeWithTag("bandeau-ensuite").assertDoesNotExist()
        compose.onNodeWithText("Pas maintenant").performClick()
        if (!couche) attendre(hasTestTag("bandeau-ensuite"))
        controler("lecture-setlist-bandeau")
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
        controler("bibliotheque-accueil")
    }

    @Test
    fun `formation - les pastilles se lisent en entier, le reste derriere le plus, archiver s'annule d'un toucher`() {
        EssaiBibliotheque.saxophones(essai.conteneur)
        afficher {
            // Comme la racine de l'appli : le message s'affiche au-dessus de la barre du bas.
            CompositionLocalProvider(LocalPlaceDesMessages provides remember { mutableStateOf(0.dp) }) {
                Box(Modifier.fillMaxSize()) {
                    EcranBibliotheque(NavigateurInerte)
                    MessagesPassagers(Modifier.align(Alignment.BottomCenter))
                }
            }
        }
        compose.ouvrirRubrique(Rubriques.formation(HARMONIE_SAX))
        val bolero = oeuvreSax("bolero")
        attendre(hasTestTag("morceau:$bolero"))
        // Le nom de chaque partie montrée est entier, même avec un texte agrandi ; « +n » dit combien il en manque.
        // « Carmen » : trois autres parties, dont une seule derrière « +1 » quand elles ne tiennent pas toutes.
        val autres = mapOf(
            "bolero" to listOf("soprano" to "Soprano", "alto-2" to "Alto 2", "tenor-1" to "Ténor 1", "tenor-2" to "Ténor 2", "baryton" to "Baryton"),
            "carmen" to listOf("alto-2" to "Alto 2", "tenor-1" to "Ténor 1", "baryton" to "Baryton"),
        )
        for ((morceau, parties) in autres) {
            val montrees = parties.filter { (cle, _) -> compose.onAllNodes(hasTestTag("bouton-partie:${partieSax(morceau, cle)}")).fetchSemanticsNodes().isNotEmpty() }
            assertTrue("$morceau : au moins une pastille", montrees.isNotEmpty())
            for ((cle, nom) in montrees) {
                val texte = compose.onNode(hasText(nom) and hasAnyAncestor(hasTestTag("bouton-partie:${partieSax(morceau, cle)}")), useUnmergedTree = true).fetchSemanticsNode()
                val mesure = mutableListOf<TextLayoutResult>().also { texte.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
                assertFalse("$morceau : $nom abrégé", mesure.isLineEllipsized(0) || mesure.lineCount > 1 || mesure.getLineEnd(0) < nom.length)
            }
            val cachees = parties.size - montrees.size
            if (cachees > 0) compose.onNode(hasText("+$cachees") and hasAnyAncestor(hasTestTag("plus:${oeuvreSax(morceau)}")), useUnmergedTree = true).assertExists()
        }
        controler(if (police == 1f) "coquille-formation" else "coquille-formation-police")
        compose.degager(hasTestTag("actions:$bolero"))
        compose.onNodeWithTag("actions:$bolero").performClick()
        attendre(hasTestTag("feuille-morceau"))
        compose.onNodeWithTag("archiver:$bolero").performScrollTo().performClick()
        attendre(hasTestTag("message-action"))
        compose.onNodeWithTag("repertoire").performScrollToNode(hasTestTag("morceau:${oeuvreSax("ode")}"))
        controler("coquille-formation-archives")
        compose.onNodeWithTag("message-action").performClick()
        // De nouveau en cours : devant le bandeau des archivés.
        compose.waitUntil(20_000) {
            compose.waitForIdle()
            compose.onNodeWithTag("repertoire").performScrollToNode(hasTestTag("morceau:${oeuvreSax("carmen")}"))
            compose.onAllNodes(hasTestTag("morceau:$bolero")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun `rubrique des recues - l'explication garde sa place a cote du bouton`() {
        afficher { EcranBibliotheque(NavigateurInerte) }
        compose.ouvrirRubrique(Rubriques.RECUES)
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
        attendre(hasText("Ouvrir ma partie"))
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
    fun `fiche d'un morceau archive - en cours ou archive, formation par formation`() {
        EssaiBibliotheque.saxophones(essai.conteneur)
        EssaiBibliotheque.auBigBand(essai.conteneur, "ode")
        afficher { EcranOeuvre(RouteOeuvre(oeuvreSax("ode"), HARMONIE_SAX), NavigateurInerte) }
        attendre(hasText("Ouvrir ma partie"))
        controler("oeuvre-archivee")
        compose.onNodeWithTag("remettre:$HARMONIE_SAX").performScrollTo().assertIsDisplayed()
        compose.onNodeWithTag("archiver:$BIG_BAND").performScrollTo().assertIsDisplayed()
        for (titre in listOf("Saxophones · 5 parties", "Autres instruments · 7 parties")) {
            // Couché, les parties ont leur propre liste, à droite.
            if (couche) compose.onNodeWithTag("parties").performScrollToNode(hasText(titre)) else compose.onNodeWithText(titre).performScrollTo()
            compose.onNodeWithText(titre).assertIsDisplayed()
        }
    }

    @Test
    fun `setlist avec un probleme`() {
        afficher { EcranSetlist(RouteSetlist(uuid("setlist:repetition-jeudi")), NavigateurInerte) }
        attendre(hasTestTag("tout-telecharger"))
        attendre(hasTestTag("element:e1"))
        for (bouton in listOf("Jouer la setlist", "Tout télécharger maintenant", "Modifier", "Dupliquer")) compose.onNodeWithText(bouton).assertExists()
        controler("setlist-probleme")
        // Ici, aucune synchro ne peut partir. Le message ne demande pas d'être à la maison : la 4G suffit.
        compose.onNodeWithTag("tout-telecharger").performClick()
        compose.onNodeWithText("Le NAS ne répond pas pour l'instant", substring = true).assertExists()
        compose.onNodeWithText("(Wi-Fi ou 4G)", substring = true).assertExists()
        controler("setlist-telechargement-impossible")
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
        afficher { EcranRubrique(Rubrique.TOURNE_PAGE, NavigateurInerte) }
        attendre(hasTestTag("action:SUIVANTE"))
        controler("tournepage-reglages-pedale")
        val nom = compose.onNode(hasText("Page suivante") and hasAnyAncestor(hasTestTag("action:SUIVANTE"))).performScrollTo()
        val lignes = mutableListOf<TextLayoutResult>().also { nom.fetchSemanticsNode().config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single().lineCount
        assertEquals(1, lignes)
    }

    @Test
    fun `autres gestes - quel bouton et quel cote avancent, en entier`() {
        val appli = ApplicationProvider.getApplicationContext<android.app.Application>()
        shadowOf(appli.packageManager).setSystemFeature(PackageManager.FEATURE_CAMERA_FRONT, true)
        shadowOf(appli).grantPermissions(android.Manifest.permission.CAMERA)
        runBlocking { essai.conteneur.reglages.modifier { it.copy(gesteTete = true) } }
        afficher { EcranRubrique(Rubrique.TOURNE_PAGE, NavigateurInerte) }
        for (texte in listOf("Volume − : page suivante. Volume + : précédente.", "Tête à droite : page suivante. À gauche : précédente.")) {
            attendre(hasText(texte))
            val noeud = compose.onNodeWithText(texte, useUnmergedTree = true).performScrollTo().fetchSemanticsNode()
            val mesure = mutableListOf<TextLayoutResult>().also { noeud.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
            assertFalse("« $texte » abrégé", (0 until mesure.lineCount).any(mesure::isLineEllipsized))
        }
    }

    @Test
    fun `ecran vide - son bouton reste atteignable`() {
        var appuis = 0
        val texte = "Reliez-la pour y copier vos partitions : sur le site, ouvrez la page des tablettes et scannez le code affiché. "
        afficher { EcranVide("Cette tablette n'est pas encore reliée au NAS", texte.repeat(3), action = "Relier la tablette", surAction = { appuis++ }) }
        compose.onNodeWithText("Relier la tablette").performScrollTo().performClick()
        assertEquals(1, appuis)
    }

    // --- Relier au NAS, hors de la maison (§6.6) ---

    /** Le lien du QR code d'un NAS qui a une adresse en https. */
    private fun lienADistance(domaine: String, codeDistant: String = "ABCDEFGHJKMNPQRS") =
        Appairage.lienQr("ABCD2345", listOf("https://$domaine", "http://192.168.1.10:8050"), codeDistant)

    @Test
    fun `relier hors de la maison - le code de 16 caracteres se lit en entier`() {
        shadowOf(essai.conteneur.contexte.packageManager).setSystemFeature(PackageManager.FEATURE_CAMERA_ANY, true)
        // Avec la taille de texte normale, même un code fait des lettres les plus larges doit tenir.
        val code = if (police == 1f) "MWQHMWQHMWQHMWQH" else "ABCDEFGHJKMNPQRS"
        afficher { EcranAppairage(RouteAppairage(lienADistance("partitions.exemple.fr", code)), NavigateurInerte) }
        for (bouton in listOf("Relier la tablette", "Scanner le QR code")) compose.onNodeWithText(bouton).performScrollTo().assertIsDisplayed()
        // Le code tient dans son champ, sans glisser : on le compare d'un coup d'œil à celui de la page.
        val champ = compose.onNodeWithTag("appairage:code").performScrollTo().assert(hasText(Appairage.afficherCode(code))).fetchSemanticsNode()
        val texte = mutableListOf<TextLayoutResult>().also { champ.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
        val dp = champ.layoutInfo.density.density
        assertTrue("code de ${texte.size.width / dp} dp dans un champ de ${champ.size.width / dp} dp", texte.size.width <= champ.size.width - 32 * dp)
        compose.onNodeWithTag("appairage:adresse").performScrollTo()
        controler("synchro-appairage-lien-https")
    }

    @Test
    fun `relier hors de la maison - un echec se lit, et les boutons restent atteignables`() {
        afficher { EcranAppairage(RouteAppairage(lienADistance("partitions.un-domaine-assez-long.exemple.fr")), NavigateurInerte) }
        // Un autre code long, tapé avec l'adresse de la maison : le plus long des messages qui disent quoi corriger.
        compose.onNodeWithTag("appairage:adresse").performTextReplacement("192.168.1.10:8050")
        compose.onNodeWithTag("appairage:code").performTextReplacement("ZZZZ-YYYY-XXXX-WWWW")
        compose.onNodeWithText("Relier la tablette").performScrollTo().performClick()
        attendre(hasText("Ce code long (16 caractères) va avec l'adresse en https://", substring = true))
        controler("synchro-appairage-melange")
        compose.onNodeWithText("Relier la tablette").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `premiere synchro, NAS muet - la 4G suffit, pas besoin d'etre a la maison`() {
        afficher { ContenuPremiereSynchro(ResultatSynchro(IssueSynchro.NAS_INJOIGNABLE, HorlogesEssai().maintenant), Progression(), {}, {}, {}, {}) }
        compose.onNodeWithText("Le NAS ne répond pas").assertIsDisplayed()
        compose.onNodeWithText("4G", substring = true).assertExists()
        controler("synchro-premiere-nas-eteint")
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
        compose.onNodeWithText("La version 1.5.0 attend le Wi-Fi").assertExists()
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
