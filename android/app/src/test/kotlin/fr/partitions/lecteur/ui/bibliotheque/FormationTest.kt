package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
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

/** La liste d'une formation : les parties en boutons, le sélecteur, archiver et remettre en cours sans réseau. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class FormationTest(private val profil: ProfilsCapture, police: Float) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1}")
        fun parametres(): List<Array<Any>> = listOf(arrayOf(ProfilsCapture.TABLETTE, 1f), arrayOf(ProfilsCapture.LISEUSE, 1f), arrayOf(ProfilsCapture.LISEUSE, 1.3f))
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

    @Test
    fun `toucher le titre ouvre ma partie, un bouton la sienne, et le dernier la fiche`() {
        afficherFormation()
        tag("oeuvre:${oeuvreSax("bolero")}").performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-1")), navigateur.routes.last())
        tag("bouton-partie:${partieSax("bolero", "alto-2")}").performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-2")), navigateur.routes.last())
        tag("toutes:${oeuvreSax("bolero")}").performClick()
        assertEquals("la fiche garde la formation", RouteOeuvre(oeuvreSax("bolero"), HARMONIE_SAX), navigateur.routes.last())
        // Pas sur la tablette : le bouton le dit, et ne promet rien.
        tag("bouton-partie:${partieSax("carmen", "tenor-1")}").assertIsNotEnabled()
        compose.onNodeWithText("Ténor 1 · pas ici").assertIsDisplayed()
    }

    @Test
    fun `archiver sans reseau, puis Annuler - une seule ligne, sans second message`() {
        afficherFormation()
        tag("archiver:${oeuvreSax("bolero")}").performClick()
        attendre { present("message-action") }
        compose.onNodeWithText("« Boléro » est archivé pour Harmonie d'essai. Vous le retrouvez en bas de la liste.").assertIsDisplayed()
        attendre { !present("archiver:${oeuvreSax("bolero")}") }
        // La liste n'a pas sauté jusqu'au morceau archivé : le suivant a pris sa place.
        tag("morceau:${oeuvreSax("carmen")}").assertIsDisplayed()
        assertFalse(archive("bolero")!!.supprime)
        assertTrue("à envoyer au NAS plus tard", conteneur.depot.lignesEnAttente().any { it.type == "morceau_archive" })
        tag("message-action").performClick()
        attendre { present("archiver:${oeuvreSax("bolero")}") }
        assertTrue(archive("bolero")!!.supprime)
        assertFalse(present("message-passager"))
    }

    @Test
    fun `les archives sont sous un separateur, et se remettent en cours`() {
        afficherFormation()
        allerA("archives")
        compose.onNodeWithText("Archivés (3)").assertIsDisplayed()
        allerA("remettre:${oeuvreSax("ode")}").performClick()
        attendre { archive("ode")!!.supprime }
        attendre { compose.onAllNodesWithText("« Ode à la joie » est de nouveau en cours pour Harmonie d'essai.").fetchSemanticsNodes().isNotEmpty() }
        assertFalse("les autres n'ont pas bougé", archive("sylvia")!!.supprime)
    }

    @Test
    fun `en scene, rien a archiver, et les parties s'ouvrent toujours`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficherFormation()
        attendre { !present("archiver:${oeuvreSax("bolero")}") }
        tag("bouton-partie:${partieSax("bolero", "alto-2")}").performClick()
        assertEquals(RouteLecture(partie = partieSax("bolero", "alto-2")), navigateur.routes.last())
        allerA("archives")
        assertFalse(present("remettre:${oeuvreSax("moldau")}"))
    }

    @Test
    fun `le choix des instruments vaut pour cette formation, et il est retenu`() {
        afficherFormation()
        tag("instruments").performClick()
        compose.onNodeWithText("Mes instruments (Saxophones)").assertIsDisplayed()
        tag("instruments:Clarinettes").performClick()
        attendre { present("bouton-partie:${partieSax("bolero", "clarinette-1")}") }
        assertFalse(present("bouton-partie:${partieSax("bolero", "alto-2")}"))
        tag("bouton-partie:${partieSax("bolero", "alto-1")}").assertIsDisplayed() // ma partie, toujours
        assertFalse("le panneau s'est refermé", present("choix-instruments"))
        runBlocking {
            assertEquals("Clarinettes", ReglageInstruments.flux(conteneur, HARMONIE_SAX).first())
            assertEquals(Familles.MES_INSTRUMENTS, ReglageInstruments.flux(conteneur, BIG_BAND).first())
        }
        tag("instruments").performClick()
        tag("instruments:${Familles.MES_INSTRUMENTS}").performClick()
        attendre { present("bouton-partie:${partieSax("bolero", "alto-2")}") }
    }

    @Test
    fun `chercher dans la formation trouve aussi un morceau archive`() {
        afficherFormation()
        tag("recherche").performTextInput("ode")
        attendre { present("remettre:${oeuvreSax("ode")}") }
        compose.onNodeWithText("Archivés (1)").assertIsDisplayed()
        compose.onNodeWithText("Aucun morceau en cours ne correspond ; en voici parmi vos archivés.").assertIsDisplayed()
    }

    @Test
    fun `liseuse - aucune ligne ne deborde sur les boutons des pages`() {
        if (!liseuse) return
        EssaiBibliotheque.nombreuses(conteneur)
        afficherFormation()
        while (true) {
            val bas = compose.onNodeWithText("Précédente").fetchSemanticsNode().boundsInRoot.top
            val lignes = compose.onAllNodes(SemanticsMatcher("un morceau") { n ->
                n.config.getOrNull(SemanticsProperties.TestTag)?.startsWith("morceau:") == true
            }, useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue("page vide", lignes.isNotEmpty())
            for (l in lignes) {
                assertTrue("coupée : ${l.boundsInRoot} sous $bas", l.boundsInRoot.bottom <= bas)
                assertEquals("à sa hauteur", l.size.height.toFloat(), l.boundsInRoot.height, 1f)
            }
            val suivante = compose.onNodeWithText("Suivante")
            if (suivante.fetchSemanticsNode().config.contains(SemanticsProperties.Disabled)) break
            suivante.performClick()
            compose.waitForIdle()
        }
    }

    @Test
    fun `fiche - archiver pour une formation ne touche pas l'autre`() {
        EssaiBibliotheque.auBigBand(conteneur, "bolero")
        afficher { EcranOeuvre(RouteOeuvre(oeuvreSax("bolero"), HARMONIE_SAX), navigateur) }
        attendre { present("archiver:$BIG_BAND") }
        tag("archiver:$HARMONIE_SAX").performClick()
        attendre { present("remettre:$HARMONIE_SAX") }
        compose.onNodeWithText("Archivé, pour vous seulement").assertIsDisplayed()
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
        tag("bouton-partie:${uuid("partie:maple-leaf:saxophone-alto")}").assertIsDisplayed()
        tag("toutes:$rag").assertIsDisplayed()
        compose.onNodeWithText("Archivés", substring = true).assertDoesNotExist()
    }
}
