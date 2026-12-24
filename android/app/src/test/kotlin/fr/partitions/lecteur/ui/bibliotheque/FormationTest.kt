package fr.partitions.lecteur.ui.bibliotheque

import android.graphics.Color
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertContentDescriptionEquals
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.FANFARE
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreFanfare
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.partieFanfare
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.partieSax
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.noyau.perimetre.Familles
import fr.partitions.noyau.regles.Identifiants
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * La page d'une formation, en vignettes (comme elle s'ouvre) et en liste : les autres parties, la feuille d'un morceau, le
 * sélecteur, archiver et remettre en cours sans réseau.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class FormationTest(private val profil: ProfilsCapture, police: Float, private val enListe: Boolean) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1} liste {2}")
        fun parametres(): List<Array<Any>> = listOf(
            arrayOf(ProfilsCapture.TABLETTE, 1f, false), arrayOf(ProfilsCapture.TELEPHONE, 1f, false), arrayOf(ProfilsCapture.LISEUSE, 1f, false),
            arrayOf(ProfilsCapture.TABLETTE, 1f, true), arrayOf(ProfilsCapture.TELEPHONE, 1f, true), arrayOf(ProfilsCapture.LISEUSE, 1.3f, true),
        )
    }

    @get:Rule
    val regle = RegleCapture(profil, police)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val liseuse get() = profil == ProfilsCapture.LISEUSE

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(conteneur)
        EssaiBibliotheque.saxophones(conteneur)
        if (enListe) runBlocking { conteneur.reglages.ecrireModule("formation.affichage", "liste") }
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
    }

    private fun afficher(contenu: @Composable () -> Unit) = regle.afficher {
        montage.Contenu {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                Box(Modifier.fillMaxSize()) {
                    contenu()
                    MessagesPassagers(Modifier.align(Alignment.BottomCenter))
                }
            }
        }
    }

    private fun afficherFormation() {
        afficher { EcranFormation(RouteFormation(HARMONIE_SAX), navigateur) }
        attendre { present("morceau:${oeuvreSax("bolero")}") }
    }

    private fun attendre(condition: () -> Boolean) = compose.waitUntil(10_000) {
        compose.waitForIdle()
        condition()
    }

    private fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun tag(tag: String): SemanticsNodeInteraction = compose.onNodeWithTag(tag, useUnmergedTree = true)

    /** Va jusqu'à ce morceau : en faisant défiler, ou page après page sur la liseuse. */
    private fun allerA(tag: String): SemanticsNodeInteraction {
        if (liseuse) {
            while (!present(tag)) compose.onNodeWithText("Suivante").performClick()
        } else {
            compose.onNodeWithTag("repertoire").performScrollToNode(hasTestTag(tag))
        }
        return tag(tag)
    }

    private fun archive(cle: String, ensemble: String = HARMONIE_SAX) = conteneur.depot.ligne(Identifiants.morceauArchive(CAMILLE, ensemble, oeuvreSax(cle)))

    /** Touche la page du morceau, en haut à gauche : le milieu peut tomber sur le bouton d'une autre partie. */
    private fun toucherMorceau(cle: String) = tag("oeuvre:${oeuvreSax(cle)}").performTouchInput { click(Offset(24.dp.toPx(), 24.dp.toPx())) }

    /** Ouvre la feuille du morceau par « ⋮ », puis y touche une action. */
    private fun agir(cle: String, action: String) {
        ouvrirFeuille(cle)
        tag("$action:${oeuvreSax(cle)}").performScrollTo().performClick()
        attendre { !present("feuille-morceau") }
    }

    private fun ouvrirFeuille(cle: String) {
        allerA("actions:${oeuvreSax(cle)}").performClick()
        attendre { present("feuille-morceau") }
    }

    @Test
    fun `toucher le morceau ouvre ma partie, un autre bouton la sienne, et la feuille mene a la fiche`() {
        afficherFormation()
        toucherMorceau("bolero")
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-1")), navigateur.routes.last())
        tag("bouton-partie:${partieSax("bolero", "alto-2")}").performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-2")), navigateur.routes.last())
        assertFalse("ma partie n'a pas de bouton : la page l'ouvre", present("bouton-partie:${partieSax("bolero", "alto-1")}"))
        agir("bolero", "toutes")
        assertEquals("la fiche garde la formation", RouteOeuvre(oeuvreSax("bolero"), HARMONIE_SAX), navigateur.routes.last())
    }

    /** Les points sombres (titre, notes, portées) du haut de la page de ce morceau, à l'écran. */
    private fun encreDeLaPage(cle: String): Int {
        val image = tag("oeuvre:${oeuvreSax(cle)}").captureToImage().asAndroidBitmap()
        // Sans le titre du morceau : il est à côté de la page dans une liste, plus bas en vignettes.
        val (l, h) = with(compose.density) { (if (enListe) 90.dp.roundToPx() else image.width) to 44.dp.roundToPx() }
        return (0 until l).sumOf { x -> (0 until h).count { y -> Color.luminance(image.getPixel(x, y)) < 0.6f } }
    }

    @Test
    fun `les morceaux arrivent avec leur page, jamais une feuille blanche remplie un instant apres`() {
        // La première image montrait des feuilles vides : les miniatures étaient lues après, une à une.
        EssaiBibliotheque.miniatures(conteneur)
        compose.mainClock.autoAdvance = false
        try {
            afficher { EcranFormation(RouteFormation(HARMONIE_SAX), navigateur) }
            val fin = System.currentTimeMillis() + 10_000
            while (!present("oeuvre:${oeuvreSax("bolero")}")) {
                assertTrue("aucun morceau affiché", System.currentTimeMillis() < fin)
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(2)
            }
            val premiere = encreDeLaPage("bolero")
            assertTrue("la page est blanche à la première image", premiere > 0)
            compose.mainClock.autoAdvance = true
            compose.waitForIdle()
            assertEquals("la page change encore après la première image", encreDeLaPage("bolero"), premiere)
        } finally {
            compose.mainClock.autoAdvance = true
        }
    }

    @Test
    fun `une partie pas encore copiee le dit, et n'ouvre rien a sa place`() {
        afficherFormation()
        val avant = navigateur.routes.size
        val tenor = "bouton-partie:${partieSax("carmen", "tenor-1")}"
        if (present(tenor)) {
            tag(tenor).assertContentDescriptionEquals("Ténor 1, pas encore sur cet appareil").performClick()
        } else {
            // Derrière « +n » : la même, dans la feuille.
            ouvrirFeuille("carmen")
            tag("partie:${partieSax("carmen", "tenor-1")}").performScrollTo().performClick()
        }
        attendre { present("message-passager") }
        compose.onNodeWithText("« Ténor 1 » n'est pas encore sur cet appareil.", substring = true).assertIsDisplayed()
        assertEquals("rien ne s'est ouvert", avant, navigateur.routes.size)
        // Rien de copié : ni pastille ni « +n », une phrase, et toucher la ligne mène à la fiche qui l'explique.
        allerA("morceau:${oeuvreSax("espana")}")
        assertFalse(present("bouton-partie:${partieSax("espana", "alto-2")}"))
        assertFalse(present("plus:${oeuvreSax("espana")}"))
        toucherMorceau("espana")
        assertEquals(RouteOeuvre(oeuvreSax("espana"), HARMONIE_SAX), navigateur.routes.last())
    }

    @Test
    fun `la feuille montre toutes les parties, la mienne d'abord, et le favori`() {
        afficherFormation()
        ouvrirFeuille("bolero")
        for (cle in listOf("alto-1", "alto-2", "tenor-1", "tenor-2", "baryton", "soprano")) tag("partie:${partieSax("bolero", cle)}").assertExists()
        // Modèle « Cartes » : ma partie est le bouton plein, et « Toutes les parties » n'écrit que leur nombre (dit en entier à TalkBack).
        compose.onNodeWithTag("partie:${partieSax("bolero", "alto-1")}").assertTextContains("Ouvrir ma partie")
        compose.onNodeWithTag("toutes:${oeuvreSax("bolero")}").assertTextContains("13").assertContentDescriptionEquals("Les 13 parties et la fiche du morceau")
        tag("partie:${partieSax("bolero", "soprano")}").performScrollTo().performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "soprano")), navigateur.routes.last())
        attendre { !present("feuille-morceau") }
        compose.onAllNodesWithContentDescription("Favori", useUnmergedTree = true).assertCountEquals(1) // Carmen
        agir("bolero", "favori")
        attendre { compose.onAllNodesWithContentDescription("Favori", useUnmergedTree = true).fetchSemanticsNodes().size == 2 }
        ouvrirFeuille("bolero")
        // Le geste s'appelle toujours « Favori » (l'étoile est pleine) : ce qu'il fera est dit à TalkBack.
        tag("favori:${oeuvreSax("bolero")}").assert(SemanticsMatcher("retire des favoris") { it.config.getOrNull(SemanticsActions.OnClick)?.label == "Retirer des favoris" })
    }

    @Test
    fun `un appui long ouvre la meme feuille`() {
        afficherFormation()
        tag("oeuvre:${oeuvreSax("bolero")}").performTouchInput { longClick(Offset(24.dp.toPx(), 24.dp.toPx())) }
        attendre { present("feuille-morceau") }
        assertTrue("rien ne s'est ouvert", navigateur.routes.isEmpty())
        tag("toutes:${oeuvreSax("bolero")}").assertExists()
    }

    @Test
    fun `archiver sans reseau, puis Annuler - une seule ligne, sans second message`() {
        afficherFormation()
        agir("bolero", "archiver")
        attendre { present("message-action") }
        compose.onNodeWithText("« Boléro » est archivé pour Harmonie d'essai. Vous le retrouvez tout en bas.").assertIsDisplayed()
        attendre { !enCours("bolero") }
        // La liste n'a pas sauté jusqu'au morceau archivé : le suivant a pris sa place.
        tag("morceau:${oeuvreSax("carmen")}").assertIsDisplayed()
        assertFalse(archive("bolero")!!.supprime)
        assertTrue("à envoyer au NAS plus tard", conteneur.depot.lignesEnAttente().any { it.type == "morceau_archive" })
        tag("message-action").performClick()
        attendre { enCours("bolero") }
        assertTrue(archive("bolero")!!.supprime)
        assertFalse(present("message-passager"))
    }

    /** En cours : devant Carmen, tout en haut. */
    private fun enCours(cle: String): Boolean {
        val place = compose.onAllNodesWithTag("morceau:${oeuvreSax(cle)}", useUnmergedTree = true).fetchSemanticsNodes().firstOrNull()?.positionInRoot ?: return false
        val carmen = tag("morceau:${oeuvreSax("carmen")}").fetchSemanticsNode().positionInRoot
        return place.y < carmen.y || (place.y == carmen.y && place.x < carmen.x)
    }

    @Test
    fun `les archives sont sous un bandeau, et se remettent en cours`() {
        afficherFormation()
        allerA("archives")
        compose.onNodeWithText("Archivés").assertIsDisplayed()
        compose.onNodeWithText("pour moi seulement").assertIsDisplayed()
        agir("ode", "remettre")
        attendre { archive("ode")!!.supprime }
        attendre { compose.onAllNodesWithText("« Ode à la joie » est de nouveau en cours pour Harmonie d'essai.").fetchSemanticsNodes().isNotEmpty() }
        assertFalse("les autres n'ont pas bougé", archive("sylvia")!!.supprime)
    }

    @Test
    fun `en scene, rien a archiver, et les parties s'ouvrent toujours`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficherFormation()
        attendre { conteneur.etatScene.enScene }
        ouvrirFeuille("bolero")
        assertFalse(present("archiver:${oeuvreSax("bolero")}"))
        tag("toutes:${oeuvreSax("bolero")}").assertExists()
        tag("partie:${partieSax("bolero", "alto-2")}").performScrollTo().performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-2")), navigateur.routes.last())
        attendre { !present("feuille-morceau") }
        ouvrirFeuille("moldau")
        assertFalse(present("remettre:${oeuvreSax("moldau")}"))
    }

    @Test
    fun `le choix des instruments vaut pour cette formation, et il est retenu`() {
        afficherFormation()
        tag("instruments").assertContentDescriptionEquals("Instruments montrés : Saxophones. Changer").performClick()
        compose.onNodeWithText("Mes instruments", useUnmergedTree = true).assertIsDisplayed()
        tag("instruments:Clarinettes").performClick()
        attendre { present("bouton-partie:${partieSax("bolero", "clarinette-1")}") }
        assertFalse(present("bouton-partie:${partieSax("bolero", "alto-2")}"))
        compose.onNode(hasTestTag("oeuvre:${oeuvreSax("bolero")}") and hasText("alto 1 · Maurice Ravel", substring = true, ignoreCase = true)).assertExists() // ma partie, toujours
        attendre { !present("choix-instruments") }
        runBlocking {
            assertEquals("Clarinettes", ReglageInstruments.flux(conteneur, HARMONIE_SAX).first())
            assertEquals(Familles.MES_INSTRUMENTS, ReglageInstruments.flux(conteneur, BIG_BAND).first())
        }
        tag("instruments").performClick()
        tag("instruments:${Familles.MES_INSTRUMENTS}").performClick()
        attendre { present("bouton-partie:${partieSax("bolero", "alto-2")}") }
    }

    @Test
    fun `chercher dans la formation trouve des la premiere lettre, et aussi un morceau archive`() {
        afficherFormation()
        tag("recherche").performTextInput("j")
        attendre { !present("morceau:${oeuvreSax("bolero")}") }
        assertTrue(present("morceau:${oeuvreSax("jupiter")}"))
        tag("recherche").performTextReplacement("ode")
        attendre { present("morceau:${oeuvreSax("ode")}") }
        assertTrue(present("archives"))
        compose.onNodeWithText("Aucun morceau en cours ne correspond ; en voici parmi vos archivés.").assertIsDisplayed()
        tag("recherche").performTextReplacement("introuvable")
        attendre { compose.onAllNodesWithText("Rien ne correspond à « introuvable »").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription("Effacer la recherche").performClick()
        attendre { present("morceau:${oeuvreSax("bolero")}") }
    }

    @Test
    fun `vignettes d'abord, la liste a un toucher - le choix est retenu pour toutes les formations`() {
        afficherFormation()
        fun montrees() = runBlocking { ReglageAffichage.vignettes(conteneur).first() }
        assertEquals(!enListe, montrees())
        tag(if (enListe) "affichage:vignettes" else "affichage:liste").performClick()
        attendre { montrees() == enListe }
        attendre { present("actions:${oeuvreSax("bolero")}") }
        toucherMorceau("bolero")
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-1")), navigateur.routes.last())
        agir("bolero", "archiver")
        attendre { archive("bolero")?.supprime == false }
        tag(if (enListe) "affichage:liste" else "affichage:vignettes").performClick()
        attendre { montrees() == !enListe }
    }

    @Test
    fun `une seule partie par morceau - ni pastille ni selecteur, et chaque cas se lit`() {
        EssaiBibliotheque.fanfare(conteneur)
        afficher { EcranFormation(RouteFormation(FANFARE), navigateur) }
        attendre { present("morceau:${oeuvreFanfare(0)}") }
        assertFalse(present("instruments"))
        compose.onNodeWithText("34 morceaux · 4 archivés", substring = true).assertIsDisplayed()
        // Ma partie n'est pas répétée à chaque ligne ; ce qui empêche de l'ouvrir est dit.
        compose.onNode(hasTestTag("oeuvre:${oeuvreFanfare(0)}") and hasText("Samuel Barber")).assertExists()
        compose.onNode(hasTestTag("oeuvre:${oeuvreFanfare(2)}") and hasText(if (enListe) "Clarinette · à copier · Maurice Ravel" else "À copier · Maurice Ravel")).assertExists()
        compose.onNode(hasTestTag("oeuvre:${oeuvreFanfare(3)}") and hasText(if (enListe) "Je ne joue pas ce morceau · Traditionnel" else "Je ne joue pas")).assertExists()
        tag("actions:${oeuvreFanfare(0)}").performClick()
        attendre { present("feuille-morceau") }
        compose.onNodeWithText("Fiche du morceau", useUnmergedTree = true).assertExists()
        assertFalse("rien à choisir", present("partie:${partieFanfare(0)}"))
    }

    @Test
    fun `fiche - archiver pour une formation ne touche pas l'autre`() {
        EssaiBibliotheque.auBigBand(conteneur, "bolero")
        afficher { EcranOeuvre(RouteOeuvre(oeuvreSax("bolero"), HARMONIE_SAX), navigateur) }
        attendre { present("archiver:$BIG_BAND") }
        tag("archiver:$HARMONIE_SAX").performClick()
        attendre { present("remettre:$HARMONIE_SAX") }
        compose.onNodeWithText("Archivé pour vous").assertIsDisplayed()
        tag("archiver:$BIG_BAND").assertIsDisplayed()
        assertNull(archive("bolero", BIG_BAND))
        tag("message-action").performClick()
        attendre { present("archiver:$HARMONIE_SAX") }
        runBlocking { conteneur.etatScene.entrer() }
        attendre { !present("archiver:$HARMONIE_SAX") }
        tag("repertoire:$HARMONIE_SAX").assertIsDisplayed()
    }

    @Test
    fun `une formation sans familles d'instruments s'affiche comme avant`() {
        // Un NAS pas encore à jour n'envoie pas de groupe : chaque instrument est sa propre famille.
        afficher { EcranFormation(RouteFormation(BIG_BAND), navigateur) }
        val rag = uuid("oeuvre:maple-leaf")
        attendre { present("morceau:$rag") }
        tag("actions:$rag").performClick()
        tag("toutes:$rag").assertExists()
        assertFalse(present("archives"))
    }
}
