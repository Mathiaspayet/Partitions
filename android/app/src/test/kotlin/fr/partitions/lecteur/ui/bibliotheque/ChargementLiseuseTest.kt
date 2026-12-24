package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.runtime.getValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.scene.ControleurScene
import fr.partitions.lecteur.scene.PlaceScene
import fr.partitions.lecteur.ui.etat.ContenuEtatSynchro
import fr.partitions.lecteur.ui.etat.DonneesEtatSynchro
import fr.partitions.lecteur.ui.etat.MessagesEtat
import fr.partitions.lecteur.ui.etat.ResumeFichiers
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.reglages.EcranRubrique
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.lecteur.ui.reglages.ValeurRubrique
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.noyau.synchro.Rejet
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.TimeZone

/**
 * Sur une liseuse, chaque changement de l'écran est un rafraîchissement (§12.9) : un écran ne doit pas
 * s'afficher par morceaux. Ces essais regardent l'écran image par image pendant que la base répond :
 * les setlists n'apparaissent jamais sans leur état hors ligne, et l'accueil ne dit jamais « Aucune
 * setlist prévue » alors qu'il y en a. En scène, à l'inverse, le repère « Mode scène » et « Reprendre »
 * sont là dès la première image (§12.10).
 */
@RunWith(AndroidJUnit4::class)
class ChargementLiseuseTest {
    @get:Rule
    val regle = RegleCapture(ProfilsCapture.LISEUSE)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val fuseau = TimeZone.getDefault()

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(ProfilsCapture.LISEUSE.profil)
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() {
        compose.mainClock.autoAdvance = true
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    private val ligneDeSetlist = SemanticsMatcher("ligne de setlist") {
        it.config.getOrNull(SemanticsProperties.TestTag)?.startsWith("setlist:") == true
    }

    private fun lignes() = compose.onAllNodes(ligneDeSetlist, useUnmergedTree = true).fetchSemanticsNodes().size

    private fun etiquettes() = compose.onAllNodesWithTag("etat-setlist", useUnmergedTree = true).fetchSemanticsNodes().size

    private fun fauxVide() = compose.onAllNodesWithText("Aucune setlist prévue", substring = true).fetchSemanticsNodes().isNotEmpty()

    /**
     * Affiche `ecran` horloge de Compose arrêtée, puis avance image par image (la base, elle, répond en
     * vrai) jusqu'à la première image qui montre des setlists. Renvoie le nombre d'étiquettes d'état
     * de cette image-là ; `chaqueImage` est vérifié sur chaque image d'ici là.
     */
    private fun premiereImageAvecSetlists(ecran: @Composable () -> Unit, chaqueImage: (Int) -> Unit = {}): Int {
        compose.mainClock.autoAdvance = false
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { ecran() } } }
        val fin = System.currentTimeMillis() + 10_000
        var image = 0
        while (true) {
            chaqueImage(image)
            if (lignes() > 0) return etiquettes()
            assertTrue("aucune setlist affichée après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(2)
            image++
        }
    }

    /** Le nombre d'étiquettes une fois tout lu (horloge rendue à Compose). */
    private fun etiquettesAuRepos(): Int {
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        Thread.sleep(300)
        compose.waitForIdle()
        return etiquettes()
    }

    @Test
    fun `liste des setlists - les setlists apparaissent d'un coup, avec leur etat hors ligne`() {
        val premiere = premiereImageAvecSetlists({ EcranSetlists(navigateur) })
        // L'horloge de Compose est arrêtée : l'arbre est encore celui de la première image.
        assertTrue(
            "la première image des setlists montre déjà leur formation",
            // Son carré remplace son nom écrit ; le lecteur d'écran dit toujours le nom.
            compose.onAllNodesWithContentDescription("Harmonie de démonstration", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty(),
        )
        val auRepos = etiquettesAuRepos()
        assertTrue("des setlists à venir ont un état", auRepos > 0)
        assertEquals("la première image des setlists montre déjà leur état (pas de second rafraîchissement)", auRepos, premiere)
    }

    @Test
    fun `accueil - la barre est la des la premiere image, avec la date, puis tout le reste arrive d'un coup`() {
        ouvrir { EcranBibliotheque(navigateur) }
        val barre = haut("barre-bas")
        assertTrue("première image : la barre du bas, sans attendre la base", present("rubrique:" + Rubriques.FORMATIONS))
        val image = jusqua("accueil", { image ->
            assertEquals("image $image : la barre ne bouge pas", barre, haut("barre-bas"))
            // Le haut de l'accueil est la date (modèle « Cartes »), plus le nom du compte : connue sans la base, elle
            // est là avec la barre. Arrivée entre la barre et la page, elle ferait un rafraîchissement de plus.
            assertTrue("image $image : la date est là", ecrit("Lundi 21 décembre"))
        }) { present("accueil") }
        val premiere = textes()
        repeat(40) {
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(5)
        }
        assertEquals("image $image : l'accueil arrive complet", premiere, textes())
    }

    @Test
    fun `fiche d'oeuvre - arrive d'un coup, avec son repertoire, jamais toutes vos formations a tort`() {
        // La fiche lue avant les formations se montrait d'abord sans « Au répertoire de : … », avec
        // « Pour toutes vos formations » (faux : on vient d'une formation), puis se
        // corrigeait un instant après : un message faux et un second rafraîchissement. Qui, de la fiche
        // ou des formations, répond le premier dépend de la charge : on ouvre la fiche plusieurs fois.
        fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
        fun texte(t: String) = compose.onAllNodesWithText(t, substring = true).fetchSemanticsNodes().isNotEmpty()
        var ouverture by mutableStateOf(0)
        compose.mainClock.autoAdvance = false
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                    key(ouverture) { EcranOeuvre(RouteOeuvre(DonneesEssai.RADETZKY, DonneesEssai.HARMONIE), navigateur) }
                }
            }
        }
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            val fin = System.currentTimeMillis() + 10_000
            var image = 0
            compose.mainClock.advanceTimeByFrame()
            while (!present("ma-partie")) {
                assertTrue("ouverture $essaiNo : aucune fiche affichée après $image images", System.currentTimeMillis() < fin)
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(1)
                image++
            }
            val ou = "ouverture $essaiNo, image $image"
            assertTrue("$ou : « Au répertoire de » dès la première image", present("repertoire:${DonneesEssai.HARMONIE}"))
            assertTrue("$ou : « Pour Harmonie… » dès la première image", texte("Pour Harmonie de démonstration"))
            assertTrue("$ou : jamais « toutes vos formations » en venant d'une formation", !texte("toutes vos formations"))
        }
    }

    @Test
    fun `setlist - le sous-titre arrive avec sa formation, des la premiere image`() {
        // Plusieurs ouvertures : qui, de la setlist ou des formations, répond le premier dépend de la charge.
        var ouverture by mutableStateOf(0)
        compose.mainClock.autoAdvance = false
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                    key(ouverture) { EcranSetlist(RouteSetlist(DonneesEssai.CONCERT_DU_JOUR), navigateur) }
                }
            }
        }
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            val fin = System.currentTimeMillis() + 10_000
            var image = 0
            compose.mainClock.advanceTimeByFrame()
            while (compose.onAllNodesWithText("Concert de Noël").fetchSemanticsNodes().isEmpty()) {
                assertTrue("ouverture $essaiNo : aucune setlist affichée après $image images", System.currentTimeMillis() < fin)
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(1)
                image++
            }
            assertTrue(
                "ouverture $essaiNo, image $image : la formation est dans le sous-titre dès que la setlist s'affiche",
                compose.onAllNodesWithText("Harmonie de démonstration", substring = true).fetchSemanticsNodes().isNotEmpty(),
            )
        }
    }

    @Test
    fun `accueil - jamais « Aucune setlist prevue » a tort, et les setlists arrivent avec leur etat`() {
        val premiere = premiereImageAvecSetlists({ EcranBibliotheque(navigateur) }) { image ->
            assertTrue("image $image : « Aucune setlist prévue » alors que la tablette en a", !fauxVide())
        }
        val auRepos = etiquettesAuRepos()
        assertTrue("des setlists à venir ont un état", auRepos > 0)
        assertEquals("la première image des setlists montre déjà leur état", auRepos, premiere)
    }

    // ------------------------------------------------------------------ Outils des essais suivants

    private fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun ecrit(texte: String) = compose.onAllNodesWithText(texte, substring = true, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    /** Le haut d'un élément à l'écran, en pixels. */
    private fun haut(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().first().boundsInRoot.top

    /** Tous les textes affichés, dans l'ordre. */
    private fun textes(): List<String> = compose.onAllNodes(SemanticsMatcher("texte") { it.config.getOrNull(SemanticsProperties.Text) != null }, useUnmergedTree = true)
        .fetchSemanticsNodes().flatMap { n -> n.config[SemanticsProperties.Text].map { it.text } }

    /** Avance image par image jusqu'à `fini`, `chaqueImage` vérifié sur chacune (la dernière comprise) ; renvoie son numéro. */
    private fun jusqua(quoi: String, chaqueImage: (Int) -> Unit = {}, fini: () -> Boolean): Int {
        val fin = System.currentTimeMillis() + 10_000
        var image = 0
        while (true) {
            chaqueImage(image)
            if (fini()) return image
            assertTrue("$quoi : rien après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(1)
            image++
        }
    }

    /** Affiche `ecran`, horloge de Compose arrêtée ; `ouverture` change pour le rouvrir (tout est relu). */
    private fun ouvrir(ouverture: () -> Int = { 0 }, ecran: @Composable () -> Unit) {
        compose.mainClock.autoAdvance = false
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { key(ouverture()) { ecran() } } } }
    }

    /** L'appli relancée en pleine scène, à la page 2 de « Carmen ». */
    private fun relancerEnScene() = runBlocking {
        val c = essai.conteneur
        val place = PlaceScene(
            setlist = DonneesEssai.CONCERT_DU_JOUR, element = "e4", position = 1,
            titre = "Concert de Noël", repere = "3/5", morceau = "Carmen – Prélude", page = 2,
        )
        c.reglages.modifier { it.copy(premierLancementTermine = true, modeScene = true) }
        c.reglages.ecrireModule(ControleurScene.CLE_ENTREE, c.horloges.maintenant().minusSeconds(1_800).toEpochMilli().toString())
        c.reglages.ecrireModule(ControleurScene.CLE_PLACE, place.encoder())
        c.demarrer()
    }

    // ------------------------------------------------------------------ En scène (§12.10)

    @Test
    fun `accueil en scene - le repere et Reprendre sont la des la premiere image, sans attendre le catalogue`() {
        // Relance en plein concert : « Reprendre » et « Quitter la scène » servent tout de suite. Avec une
        // grande bibliothèque, la lecture du catalogue dure ; et le repère ne doit ni arriver sans son
        // bouton, ni bouger quand le reste s'affiche.
        relancerEnScene()
        ouvrir { EcranBibliotheque(navigateur) }
        assertTrue("première image : le catalogue n'est pas encore lu", !present("accueil"))
        assertTrue("première image : le repère « Mode scène »", present("repere-scene"))
        assertTrue("première image : sa sortie", present("quitter-scene"))
        assertTrue("première image : « Reprendre »", present("reprendre-scene"))
        val avant = haut("reprendre-scene")
        jusqua("accueil", { image ->
            assertEquals("image $image : « Reprendre » ne bouge pas", avant, haut("reprendre-scene"))
        }) { present("accueil") }
        assertEquals("un seul repère", 1, compose.onAllNodesWithTag("repere-scene", useUnmergedTree = true).fetchSemanticsNodes().size)
        compose.onNodeWithTag("reprendre-scene").performClick()
        assertEquals("Concert de Noël, 3/5, page 2", DonneesEssai.CONCERT_DU_JOUR, (navigateur.routes.last() as RouteLecture).setlist)
    }

    @Test
    fun `setlists et setlist en scene - Reprendre arrive avec le repere, des la premiere image`() {
        relancerEnScene()
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) {
            if (ouverture == 0) EcranSetlists(navigateur) else EcranSetlist(RouteSetlist(DonneesEssai.CONCERT_DU_JOUR), navigateur)
        }
        assertTrue("setlists : « Reprendre » dès la première image", present("reprendre-scene"))
        val setlists = haut("reprendre-scene")
        jusqua("setlists", { assertEquals("setlists, image $it : « Reprendre » ne bouge pas", setlists, haut("reprendre-scene")) }) { lignes() > 0 }
        ouverture = 1
        jusqua("écran Setlist") { present("ecran:Setlist") }
        assertTrue("setlist : « Reprendre » dès la première image", present("reprendre-scene"))
        val setlist = haut("reprendre-scene")
        jusqua("setlist", { assertEquals("setlist, image $it : « Reprendre » ne bouge pas", setlist, haut("reprendre-scene")) }) { lignesDElement() > 0 }
    }

    private fun lignesDElement() = compose.onAllNodes(
        SemanticsMatcher("élément") { it.config.getOrNull(SemanticsProperties.TestTag)?.startsWith("element:") == true },
        useUnmergedTree = true,
    ).fetchSemanticsNodes().size

    // ------------------------------------------------------------------ Bandeaux de l'accueil

    @Test
    fun `accueil - les bandeaux arrivent avec le contenu, qu'ils ne poussent jamais apres coup`() {
        // Un bandeau qui arrive une image plus tard fait descendre « Jouer la setlist » sous le doigt.
        // Compte connu mais jeton perdu : « relier de nouveau », jamais « pas encore reliée ».
        essai.conteneur.coffre.effacer()
        EssaiBibliotheque.annotationAncienne(essai.conteneur)
        ServicesBibliotheque.brancherSynchro(essai.conteneur, SynchroEssai(injoignable = true))
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) { EcranBibliotheque(navigateur) }
        repeat(10) { essaiNo ->
            ouverture = essaiNo
            if (essaiNo > 0) compose.mainClock.advanceTimeByFrame()
            val image = jusqua("ouverture $essaiNo", { image ->
                assertTrue("ouverture $essaiNo, image $image : la tablette est reliée", !ecrit(MessagesEtat.TEXTE_PAS_APPAIREE))
            }) { present("accueil") }
            for (bandeau in listOf("bandeau:etat", "bandeau-annotations", "bandeau-nas")) {
                assertTrue("ouverture $essaiNo, image $image : $bandeau dès la première image", present(bandeau))
            }
        }
    }

    @Test
    fun `recents - jamais aucune partition ouverte recemment a tort`() {
        ouvrir { EcranBibliotheque(navigateur) }
        jusqua("accueil") { present("accueil") }
        compose.onNodeWithTag("rubrique:" + Rubriques.TOUTES).performClick()
        jusqua("filtres") { present("filtre:" + Rubriques.RECENTS) }
        compose.onNodeWithTag("filtre:" + Rubriques.RECENTS).performClick()
        jusqua("récentes", { image ->
            assertTrue("image $image : des partitions ont été ouvertes récemment", !ecrit("Aucune partition récente"))
        }) { !present("toutes") && ecrit("Marche de Radetzky") }
    }

    @Test
    fun `choix d'une formation - un panneau pose d'un coup, sans glissement`() {
        ouvrir { EcranBibliotheque(navigateur) }
        jusqua("accueil") { present("accueil") }
        compose.onNodeWithTag("rubrique:" + Rubriques.FORMATIONS).performClick()
        jusqua("formation") { ecrit("Maple Leaf Rag") && !present("accueil") }
        compose.onNodeWithTag("rubrique:" + Rubriques.FORMATIONS).performClick()
        jusqua("panneau") { present("feuille-formations") }
        val place = haut("feuille-formations")
        val premiere = textes()
        repeat(20) {
            compose.mainClock.advanceTimeByFrame()
            assertEquals("image $it : le panneau est à sa place d'emblée", place, haut("feuille-formations"))
        }
        assertEquals(premiere, textes())
        compose.onNodeWithTag("rubrique:" + Rubriques.formation(DonneesEssai.HARMONIE)).performClick()
        compose.mainClock.advanceTimeByFrame()
        assertTrue("il disparaît d'un coup", !present("feuille-formations"))
    }

    // ------------------------------------------------------------------ Éditeur, recherche, synchronisation

    @Test
    fun `modifier une setlist - jamais une oeuvre supprimee a tort, et les boutons ne bougent pas`() {
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) { EcranEditionSetlist(RouteEditionSetlist(DonneesEssai.CONCERT_DU_JOUR), navigateur) }
        // Qui, de la setlist, des œuvres ou des reçues, répond le premier dépend de la charge.
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            if (essaiNo > 0) compose.mainClock.advanceTimeByFrame()
            val image = jusqua("ouverture $essaiNo", { image ->
                assertTrue("ouverture $essaiNo, image $image : aucune œuvre n'est supprimée", !ecrit("Œuvre supprimée"))
            }) { present("ajouter-pause") }
            assertTrue("ouverture $essaiNo, image $image : « Ajouter une partition reçue » dès la première image", present("ajouter-recue"))
            assertTrue("ouverture $essaiNo, image $image : les titres dès la première image", ecrit("Carmen – Prélude"))
        }
    }

    @Test
    fun `modifier une setlist - les formations arrivent avec le formulaire`() {
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) { EcranEditionSetlist(RouteEditionSetlist(), navigateur) }
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            if (essaiNo > 0) compose.mainClock.advanceTimeByFrame()
            val image = jusqua("ouverture $essaiNo") { present("champ-titre") }
            assertTrue("ouverture $essaiNo, image $image : les formations dès la première image", ecrit("Harmonie de démonstration"))
        }
    }

    @Test
    fun `rechercher - de retour sur une recherche, jamais rien ne correspond a tort`() {
        // « Valse en la mineur » n'est qu'une partition reçue : on l'ouvre, puis « Retour » (le texte tapé est gardé).
        var affiche by mutableStateOf(true)
        compose.mainClock.autoAdvance = true
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                    val gardien = rememberSaveableStateHolder()
                    if (affiche) gardien.SaveableStateProvider("recherche") { EcranRecherche(navigateur) }
                }
            }
        }
        compose.onNode(hasSetTextAction()).performTextInput("valse en la")
        compose.waitUntil(5_000) { ecrit("Valse en la mineur") }
        compose.mainClock.autoAdvance = false
        repeat(25) { essaiNo ->
            affiche = false
            compose.mainClock.advanceTimeByFrame()
            compose.mainClock.advanceTimeByFrame()
            affiche = true
            compose.mainClock.advanceTimeByFrame()
            jusqua("retour $essaiNo", { image ->
                assertTrue("retour $essaiNo, image $image : la partition reçue correspond", !ecrit("Rien ne correspond"))
            }) { ecrit("Valse en la mineur") }
        }
    }

    @Test
    fun `Plus - la page arrive d'un coup, avec toutes ses valeurs`() {
        // La place prise et la place libre se mesurent hors du fil de l'écran : arrivées après la page, elles la feraient
        // redessiner, et la ligne « Tablette » grandirait sous le doigt.
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) { PagePlus(ValeurRubrique("À jour, 18 h 30"), 1, navigateur) }
        repeat(10) { essaiNo ->
            ouverture = essaiNo
            if (essaiNo > 0) compose.mainClock.advanceTimeByFrame()
            val image = jusqua("ouverture $essaiNo", {}) { present("rangee:SYNCHRONISATION") }
            val premiere = textes()
            repeat(40) {
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(5)
            }
            assertEquals("ouverture $essaiNo, image $image : la page arrive complète", premiere, textes())
            compose.onNodeWithText("Suivante").performClick()
            compose.mainClock.advanceTimeByFrame()
            val seconde = textes()
            assertTrue("ouverture $essaiNo : la place libre est écrite", seconde.any { "libres" in it })
            repeat(20) {
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(5)
            }
            assertEquals("ouverture $essaiNo : la seconde page aussi", seconde, textes())
        }
    }

    @Test
    fun `synchronisation - l'ecran arrive d'un coup, jamais tout est envoye a tort`() {
        // Une annotation attend d'être envoyée, une modification a été refusée, un PDF manque : l'écran ne
        // dit pas d'abord « Tout est envoyé au NAS », « Pas encore de synchronisation réussie » ni « 0 partition ».
        val c = essai.conteneur
        c.coffre.enregistrer("jeton-essai")
        EssaiBibliotheque.annotationAncienne(c)
        c.depot.ajouterRejet(Rejet("x", "favori", null, "objet_efface", "Cet objet n'existe plus sur le NAS.", "{}", "2026-12-21T17:00:00Z"))
        var ouverture by mutableStateOf(0)
        ouvrir({ ouverture }) { EcranRubrique(Rubrique.SYNCHRONISATION, navigateur) }
        repeat(10) { essaiNo ->
            ouverture = essaiNo
            if (essaiNo > 0) compose.mainClock.advanceTimeByFrame()
            val image = jusqua("ouverture $essaiNo", { image ->
                val ou = "ouverture $essaiNo, image $image"
                assertTrue("$ou : une annotation attend", !ecrit("Tout est envoyé au NAS"))
                assertTrue("$ou : la tablette a déjà synchronisé", !ecrit("Pas encore de synchronisation réussie"))
                assertTrue("$ou : la tablette est reliée", !ecrit(MessagesEtat.TEXTE_PAS_APPAIREE))
            }) { present("etat:synchroniser") }
            val premiere = textes()
            repeat(40) {
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(5)
            }
            assertEquals("ouverture $essaiNo, image $image : l'écran arrive complet", premiere, textes())
        }
    }

    @Test
    fun `synchronisation - si le compte de ce qui attend echoue, l'ecran le dit au lieu de rassurer`() {
        regle.afficher {
            ContenuEtatSynchro(DonneesEtatSynchro(maintenant = essai.conteneur.horloges.maintenant(), enAttente = null, fichiers = ResumeFichiers(presents = 3, manquants = null)))
        }
        assertTrue(ecrit("n'a pas pu être compté"))
        assertTrue(!ecrit("Tout est envoyé au NAS"))
        // Sans le compte de ce qui manque, l'écran dit seulement ce qui est là.
        assertTrue(ecrit("3 partitions"))
        assertTrue(!ecrit("à recevoir"))
    }
}

/** La colonne de gauche sur une liseuse couchée (840 dp et plus) : elle aussi arrive d'un coup. */
@RunWith(AndroidJUnit4::class)
class ChargementLiseuseCoucheeTest {
    @get:Rule
    val regle = RegleCapture(ProfilsCapture.LISEUSE, qualificatifs = "w936dp-h702dp-land-xhdpi")

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(ProfilsCapture.LISEUSE.profil)
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() {
        compose.mainClock.autoAdvance = true
        montage.demonter(compose)
        essai.fermer()
    }

    @Test
    fun `accueil - les rubriques arrivent d'un coup, avec les formations et la date`() {
        // Sans cela, la colonne montre d'abord « Accueil », « Morceaux »… puis les formations s'y
        // insèrent : deux rafraîchissements sur une liseuse, et « Morceaux » et « Setlists » descendent
        // sous le doigt qui allait les toucher.
        val formation = "rubrique:" + Rubriques.formation(DonneesEssai.HARMONIE)
        fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
        compose.mainClock.autoAdvance = false
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranBibliotheque(navigateur) } } }
        val fin = System.currentTimeMillis() + 10_000
        var image = 0
        while (!present("rubrique:" + Rubriques.ACCUEIL)) {
            assertFalse("image $image : pas de « Plus » avant les autres rubriques", present("rubrique:" + Rubriques.PLUS))
            assertTrue("aucune rubrique affichée après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(2)
            image++
        }
        assertTrue("image $image : la première image des rubriques montre déjà les formations", present(formation))
        assertTrue(
            "image $image : la première image montre déjà la date, en haut de la page",
            compose.onAllNodesWithText("Lundi 21 décembre", substring = true).fetchSemanticsNodes().isNotEmpty(),
        )
    }
}
