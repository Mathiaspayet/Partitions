package fr.partitions.lecteur.lecture

import android.view.View
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.printToString
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.annotations.NombreAnnotations
import fr.partitions.lecteur.annotations.Outil
import fr.partitions.lecteur.annotations.ServiceAnnotations
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.tournepage.FaussesPeripheriques
import fr.partitions.lecteur.tournepage.LocalPeripheriques
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * L'écran de lecture en vrai (Robolectric) : zones tactiles, barre d'outils, liens de saut, commandes
 * du bus, nettoyage e-ink compté une fois par page, scène « pédale seulement ».
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class EcranLectureTest {
    @get:Rule
    val compose = createComposeRule()

    private lateinit var essai: ConteneurEssai

    /** Témoin du nettoyage e-ink : combien de pages tournées, de menus fermés. */
    private class Temoin : Rafraichisseur {
        var pages = 0
        var menus = 0
        override fun pageTournee(vue: View) {
            pages++
        }
        override fun menuFerme(vue: View) {
            menus++
        }
        override fun nettoyer(vue: View) = Unit
    }

    private class NavigateurTemoin : Navigateur {
        var retours = 0
        override fun aller(route: Any) = Unit
        override fun retour() {
            retours++
        }
        override fun remplacerTout(route: Any) = Unit
    }

    private val temoin = Temoin()
    private val navigateur = NavigateurTemoin()

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun regler(changement: (ReglagesAppareil) -> ReglagesAppareil) = runBlocking {
        val voulu = essai.conteneur.reglages.modifier(changement)
        withTimeout(5_000) { essai.conteneur.reglagesActuels.first { it == voulu } }
    }

    private fun ouvrir(route: RouteLecture) {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(route, navigateur, temoin) }
            }
        }
        attendre(hasTestTag("pages"))
    }

    private fun attendre(condition: SemanticsMatcher) {
        try {
            compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }
        } catch (e: Throwable) {
            println("Arbre de l'écran au moment de l'échec : " + compose.onRoot(useUnmergedTree = true).printToString())
            throw e
        }
    }

    private fun attendreAbsent(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isEmpty() }

    private fun toucher(fractionX: Float, fractionY: Float = 0.5f) {
        compose.onNodeWithTag("pages").performTouchInput { click(Offset(width * fractionX, height * fractionY)) }
        compose.waitForIdle()
    }

    private fun repere(texte: String) = attendre(hasTestTag("repere") and hasText(texte))

    @Test
    fun `zones - a droite la suivante, a gauche la precedente, au milieu la barre`() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        // Rouverte à la dernière position (L11), barre d'outils visible à l'ouverture en répétition.
        repere("p. 2/3")
        compose.onNodeWithTag("barre-lecture").assertIsDisplayed()
        compose.onNodeWithText("Marche de Radetzky", substring = true).assertIsDisplayed()

        toucher(0.95f)
        repere("p. 3/3")
        attendreAbsent(hasTestTag("barre-lecture"))
        assertEquals("un seul nettoyage e-ink par page tournée", 1, temoin.pages)
        assertEquals("la barre partie avec la page ne compte pas un nettoyage de plus", 0, temoin.menus)

        toucher(0.5f)
        attendre(hasTestTag("barre-lecture"))
        toucher(0.5f)
        attendreAbsent(hasTestTag("barre-lecture"))
        assertEquals("menu fermé : un nettoyage", 1, temoin.menus)

        toucher(0.05f)
        repere("p. 2/3")
        assertEquals(2, temoin.pages)

        // Balayage vers la gauche : page suivante, comme dans un livre.
        compose.onNodeWithTag("pages").performTouchInput {
            down(Offset(width * 0.7f, height * 0.5f))
            moveTo(Offset(width * 0.55f, height * 0.5f))
            moveTo(Offset(width * 0.3f, height * 0.5f))
            up()
        }
        repere("p. 3/3")
    }

    @Test
    fun `zones en haut et en bas - le reglage du tourne-page est suivi`() {
        runBlocking { essai.conteneur.reglages.ecrireModule(GestesLecture.CLE_SENS_ZONES, "VERTICAL") }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        toucher(0.5f, 0.95f)
        repere("p. 3/3")
        toucher(0.5f, 0.05f)
        repere("p. 2/3")
        // Le bord droit n'est plus une zone : il montre la barre au lieu de tourner.
        attendreAbsent(hasTestTag("barre-lecture"))
        toucher(0.95f, 0.5f)
        attendre(hasTestTag("barre-lecture"))
        compose.onNodeWithText("p. 2/3").assertIsDisplayed()
    }

    @Test
    fun `la pedale passe par le bus, la fleche retour de la barre quitte le lecteur`() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        assertTrue(essai.conteneur.bus.emettre(CommandeLecture(ActionLecture.PRECEDENTE, SourceCommande.PEDALE)))
        repere("p. 1/3")
        // La page tournée a effacé la barre ; un toucher au milieu la ramène.
        attendreAbsent(hasTestTag("barre-lecture"))
        assertEquals(1, temoin.pages)
        toucher(0.5f)
        compose.onNodeWithTag("barre-lecture").assertIsDisplayed()
        compose.onNode(hasContentDescription("Fermer la partition")).performClick()
        assertEquals(1, navigateur.retours)
    }

    @Test
    fun `en scene, pedale seulement - les zones ne tournent plus, rien ne surgit`() {
        regler { it.copy(pedaleSeulementEnScene = true) }
        runBlocking { essai.conteneur.etatScene.entrer() }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        // En scène, pas de barre à l'ouverture.
        assertTrue(compose.onAllNodes(hasTestTag("barre-lecture")).fetchSemanticsNodes().isEmpty())
        toucher(0.95f)
        toucher(0.05f)
        compose.onNodeWithText("p. 2/3").assertIsDisplayed()
        assertTrue("un doigt sur le bord ne fait rien surgir", compose.onAllNodes(hasTestTag("barre-lecture")).fetchSemanticsNodes().isEmpty())
        // La pédale, elle, tourne toujours.
        essai.conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE))
        repere("p. 3/3")
    }

    /**
     * « En scène, pédale seulement » protège des frôlements, mais si la pédale se déconnecte (piles à
     * plat), le toucher doit reprendre le relais, comme l'aide le promet (aide/pedale.md) ; dès qu'elle
     * revient, les bords redeviennent inertes.
     */
    @Test
    fun `en scene, pedale seulement - pedale deconnectee, le toucher reprend le relais`() {
        regler {
            it.copy(
                pedaleSeulementEnScene = true,
                pedale = ReglagesPedale(affectations = mapOf(22 to ActionPedale.SUIVANTE, 21 to ActionPedale.PRECEDENTE), appareil = "pedale-bluetooth"),
            )
        }
        val peripheriques = FaussesPeripheriques("pedale-bluetooth")
        runBlocking { essai.conteneur.etatScene.entrer() }
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalPeripheriques provides peripheriques) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur, temoin) }
            }
        }
        attendre(hasTestTag("pages"))
        repere("p. 2/3")
        // Pédale connectée : un doigt sur le bord ne fait rien.
        toucher(0.95f)
        compose.onNodeWithText("p. 2/3").assertIsDisplayed()
        assertTrue(compose.onAllNodes(hasTestTag("pedale-deconnectee")).fetchSemanticsNodes().isEmpty())

        // Les piles lâchent : l'indicateur s'allume et le toucher tourne la page.
        compose.runOnIdle { peripheriques.changer() }
        attendre(hasTestTag("pedale-deconnectee"))
        toucher(0.95f)
        repere("p. 3/3")

        // La pédale revient : les bords redeviennent inertes.
        compose.runOnIdle { peripheriques.changer("pedale-bluetooth") }
        attendreAbsent(hasTestTag("pedale-deconnectee"))
        toucher(0.05f)
        compose.onNodeWithText("p. 3/3").assertIsDisplayed()
        assertTrue(essai.conteneur.etatScene.enScene)
    }

    @Test
    fun `un lien de saut emmene a sa cible, le bouton retour ramene`() {
        // Un lien sur la page 2, au centre, vers le haut de la page 1.
        runBlocking {
            essai.conteneur.ecritures.creerAnnotation(
                RADETZKY_CLARINETTE, 1, "lien",
                buildJsonObject {
                    put("x", 0.4); put("y", 0.4); put("largeur", 0.2); put("hauteur", 0.2)
                    put("cible_page", 0); put("cible_y", 0.0); put("libelle", "D.S.")
                },
            )
        }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        // Le lien est lu dans la base (flux) : laisser le temps de l'avoir.
        runBlocking { delay(100) }
        compose.waitForIdle()
        toucher(0.5f, 0.5f)
        repere("p. 1/3")
        compose.onNodeWithTag("retour-lien").assertIsDisplayed()
        compose.onNodeWithTag("retour-lien").performClick()
        repere("p. 2/3")
        attendreAbsent(hasTestTag("retour-lien"))
    }

    @Test
    fun `setlist - aller a un morceau depuis la barre, proposition d'entrer en scene`() {
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR))
        repere("1/5 · p. 1/3")
        // Concert daté d'aujourd'hui : le lecteur propose d'entrer en scène (jamais automatiquement).
        compose.onNodeWithTag("proposition-scene").assertIsDisplayed()
        compose.onNodeWithText("Aller à").performClick()
        attendre(hasTestTag("panneau-aller_a"))
        compose.onNodeWithText("Carmen – Prélude").performClick()
        repere("3/5 · p. 1/3")
        attendreAbsent(hasTestTag("panneau-aller_a"))
        // Le morceau changé efface la barre et la proposition ; un toucher au milieu les ramène.
        attendreAbsent(hasTestTag("proposition-scene"))
        toucher(0.5f)
        attendre(hasTestTag("proposition-scene"))
        compose.onNodeWithText("Entrer en scène").performClick()
        compose.waitUntil(5_000) { essai.conteneur.etatScene.enScene }
        attendreAbsent(hasTestTag("proposition-scene"))
        attendreAbsent(hasTestTag("barre-lecture"))
    }

    @Test
    fun `annoter depuis la barre du lecteur, la partie ouverte est protegee tant que l'ecran est affiche`() {
        val orchestrateur = essai.conteneur.declencheursSynchro.orchestrateur
        val service = ServiceAnnotations.de(essai.conteneur)
        var visible by mutableStateOf(true)
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) {
                    if (visible) EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur, temoin)
                }
            }
        }
        attendre(hasTestTag("pages"))
        repere("p. 2/3")
        // La partie lue ne quitte pas la tablette tant qu'elle est à l'écran (retrait des PDF, §12.4).
        assertTrue(RADETZKY_CLARINETTE in orchestrateur.partiesOuvertes())
        // Hors annotation, pas de bouton flottant du calque : on annote depuis la barre du lecteur.
        assertTrue(compose.onAllNodes(hasTestTag("annoter")).fetchSemanticsNodes().isEmpty())
        compose.onNodeWithTag("barre-lecture").assertIsDisplayed()
        compose.onNodeWithText("Annoter").performClick()
        compose.waitUntil(5_000) { service.choix.value.outil == Outil.STYLO }
        // La barre d'outils du calque remplace celle du lecteur ; « Terminer » rend la main.
        attendre(hasTestTag("barre-annotations"))
        attendreAbsent(hasTestTag("barre-lecture"))
        // Le repère « p. x/y » s'efface : il se poserait sur le bouton « Terminer » de la barre d'outils.
        attendreAbsent(hasTestTag("repere"))
        compose.onNodeWithTag("terminer").performClick()
        compose.waitUntil(5_000) { service.choix.value.outil == Outil.AUCUN }
        attendreAbsent(hasTestTag("barre-annotations"))
        attendre(hasTestTag("repere"))
        // L'écran fermé : plus rien d'épinglé.
        visible = false
        compose.waitForIdle()
        assertTrue(RADETZKY_CLARINETTE !in orchestrateur.partiesOuvertes())
    }

    @Test
    fun `le tourne-page minute est pose sur la page quand le reglage est actif`() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        assertTrue(compose.onAllNodes(hasTestTag("tourne-minute")).fetchSemanticsNodes().isEmpty())
        regler { it.copy(tourneMinute = true) }
        attendre(hasTestTag("tourne-minute"))
        // Pendant qu'on annote, il s'efface (il couvrirait le bas de la page).
        compose.onNodeWithText("Annoter").performClick()
        attendreAbsent(hasTestTag("tourne-minute"))
        ServiceAnnotations.de(essai.conteneur).terminer()
        attendre(hasTestTag("tourne-minute"))
    }

    @Test
    fun `en quittant une partie annotee, une synchro est demandee seulement si ses annotations attendent`() = runBlocking {
        val c = essai.conteneur
        val inconnue = "00000000-0000-4000-8000-00000000abcd"
        assertFalse(annotationsEnAttente(c, setOf(inconnue)))
        assertFalse(annotationsEnAttente(c, emptySet()))
        c.ecritures.creerAnnotation(inconnue, 0, "texte", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Doux") })
        assertTrue(annotationsEnAttente(c, setOf(inconnue, RADETZKY_CLARINETTE)))
    }

    /** Le nombre d'annotations dessinées par chaque calque à l'écran (un par page affichée). */
    private fun annotationsDessinees(): List<Int> =
        compose.onAllNodesWithTag("calque-annotations").fetchSemanticsNodes().map { it.config[NombreAnnotations] }.sorted()

    @Test
    fun `une page tournee arrive avec ses annotations, dans la meme image`() {
        // Sur liseuse chaque changement est un rafraîchissement (§12.9) : jamais la page nue, puis ses
        // annotations un instant après. Ici, en demi-page, l'écran coupé (bas de la page 2, haut de la
        // page 3) est fait de deux pages nouvelles, chacune avec son annotation de Camille.
        regler { it.copy(modePage = ModePage(ModePage.DEMI_PAGE)) }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        repere("p. 2/3")
        compose.waitUntil(20_000) { annotationsDessinees() == listOf(1) }
        compose.mainClock.autoAdvance = false
        compose.onNodeWithTag("pages").performTouchInput { click(Offset(width * 0.95f, height * 0.5f)) }
        var images = 0
        var coupe = false
        while (!coupe && images < 400) {
            coupe = compose.onAllNodesWithTag("poignee-coupure").fetchSemanticsNodes().isNotEmpty()
            val attendues = if (coupe) listOf(1, 1) else listOf(1)
            assertEquals("image $images (écran coupé : $coupe)", attendues, annotationsDessinees())
            Thread.sleep(5)
            compose.mainClock.advanceTimeByFrame()
            images++
        }
        compose.mainClock.autoAdvance = true
        assertTrue("la page finit par tourner", coupe)
    }

    @Test
    fun `a l'ouverture, la premiere page arrive avec ses annotations`() {
        compose.mainClock.autoAdvance = false
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur, temoin) }
            }
        }
        var images = 0
        var affichee = false
        while (!affichee && images < 2_000) {
            affichee = compose.onAllNodesWithTag("pages").fetchSemanticsNodes().isNotEmpty()
            if (affichee) assertEquals("image $images : la page 2 et le trait de Camille ensemble", listOf(1), annotationsDessinees())
            Thread.sleep(5)
            compose.mainClock.advanceTimeByFrame()
            images++
        }
        compose.mainClock.autoAdvance = true
        assertTrue("la page finit par s'afficher", affichee)
    }

    @Test
    fun `l'ecran reste allume tant qu'une partition est ouverte`() {
        var vue: View? = null
        compose.setContent {
            vue = LocalView.current
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur, temoin) }
            }
        }
        attendre(hasTestTag("pages"))
        assertTrue(vue!!.keepScreenOn)
    }
}
