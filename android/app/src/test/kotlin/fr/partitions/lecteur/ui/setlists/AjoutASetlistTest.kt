package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertHasNoClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.captureScreenRoboImage
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.ui.bibliotheque.EcranFormation
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.bibliotheque.NavigateurEnregistreur
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.noyau.modeles.DonneesSetlist
import java.util.TimeZone
import kotlinx.coroutines.flow.first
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
import org.robolectric.annotation.GraphicsMode

/** « Setlist » dans la feuille d'un morceau et sur sa fiche (§12.11) : choisir une setlist, sans réseau, et « Annuler ». */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AjoutASetlistTest(private val profil: ProfilsCapture, private val police: Float) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1}")
        fun parametres(): List<Array<Any>> = listOf(
            arrayOf(ProfilsCapture.TELEPHONE, 1f), arrayOf(ProfilsCapture.TELEPHONE, 1.3f), arrayOf(ProfilsCapture.TELEPHONE_COUCHE, 1f),
            arrayOf(ProfilsCapture.TABLETTE, 1f), arrayOf(ProfilsCapture.LISEUSE, 1f),
        )
    }

    @get:Rule
    val regle = RegleCapture(profil, police)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val fuseau = TimeZone.getDefault()
    private val bolero = oeuvreSax("bolero")

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(conteneur)
        EssaiBibliotheque.miniatures(conteneur)
        EssaiBibliotheque.saxophones(conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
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

    private fun attendre(condition: () -> Boolean) = compose.waitUntil(20_000) {
        compose.waitForIdle()
        condition()
    }

    private fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun ecrit(texte: String) = compose.onAllNodesWithText(texte).fetchSemanticsNodes().isNotEmpty()

    private fun toucher(tag: String) = compose.onNodeWithTag(tag).performScrollTo().performClick()

    private fun lue(uuid: String): DonneesSetlist = runBlocking { conteneur.bibliotheque.setlist(uuid).first()!!.donnees }

    /** Une image de l'écran entier, feuille comprise ; pas du téléphone couché. */
    @OptIn(ExperimentalRoborazziApi::class)
    private fun image(nom: String) {
        if (profil == ProfilsCapture.TELEPHONE_COUCHE) return
        compose.waitForIdle()
        captureScreenRoboImage("src/test/screenshots/$nom${if (police == 1f) "" else "-police"}-${profil.suffixe}.png")
    }

    /** Sans poser le doigt : son onde s'efface en temps réel et resterait, plus ou moins pâle, sur la photo du message. */
    private fun ouvrirFeuille() {
        val points = compose.onNodeWithTag("actions:$bolero", useUnmergedTree = true)
        if (profil != ProfilsCapture.LISEUSE) points.performScrollTo()
        points.performSemanticsAction(SemanticsActions.OnClick)
    }

    private fun ouvrirLaListe() {
        afficher { EcranFormation(RouteFormation(HARMONIE_SAX), navigateur) }
        attendre { present("morceau:$bolero") }
        ouvrirFeuille()
        attendre { present("feuille-morceau") }
        toucher("setlist-plus:$bolero")
        attendre { present("choisir-setlist:$CONCERT_DU_JOUR") }
    }

    @Test
    fun `ajouter depuis la feuille, sans reseau, puis Annuler`() {
        val avant = lue(CONCERT_DU_JOUR)
        val version = conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale
        ouvrirLaListe()
        assertEquals("rien hors de portée du doigt", emptyList<String>(), compose.defautsDeToucher())
        assertEquals("mots coupés", emptyList<String>(), compose.motsCoupes())
        image("feuille-setlists")
        assertFalse("les passées sont repliées", present("choisir-setlist:${uuid("setlist:printemps")}"))
        toucher("choisir-setlist:$CONCERT_DU_JOUR")
        attendre { present("message-action") }
        assertFalse("la feuille se referme", present("feuille-morceau"))
        assertTrue(ecrit("Ajouté à « Concert de Noël »."))
        val apres = lue(CONCERT_DU_JOUR)
        assertEquals("à la fin, le reste intact", avant.elements, apres.elements.dropLast(1))
        assertEquals("oeuvre" to bolero, apres.elements.last().let { it.type to it.oeuvre })
        assertEquals("une nouvelle version, à envoyer au NAS", version + 1, conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale)
        assertTrue(conteneur.depot.ligne(CONCERT_DU_JOUR)!!.enAttente)
        image("feuille-setlists-message")
        compose.onNodeWithTag("message-action").performClick()
        attendre { lue(CONCERT_DU_JOUR) == avant }
        attendre { !present("message-passager") }
    }

    @Test
    fun `une setlist qui a deja le morceau le dit, les passees se deplient, et la fleche revient a la feuille`() {
        runBlocking { EnregistrementSetlist(conteneur).ajouterMorceau(CONCERT_DU_JOUR, bolero) }
        ouvrirLaListe()
        attendre { ecrit("Déjà dans la setlist") }
        compose.onNodeWithTag("choisir-setlist:$CONCERT_DU_JOUR").assertTextContains("Déjà dans la setlist").assertHasNoClickAction()
        toucher("setlists-passees")
        attendre { present("choisir-setlist:${uuid("setlist:printemps")}") }
        toucher("retour-feuille")
        attendre { present("setlist-plus:$bolero") }
        assertFalse(present("choix-setlist"))
    }

    @Test
    fun `une nouvelle setlist commence par ce morceau, pour cette formation`() {
        ouvrirLaListe()
        toucher("nouvelle-setlist")
        val route = navigateur.routes.last() as RouteEditionSetlist
        assertEquals(RouteEditionSetlist(oeuvre = bolero, ensemble = HARMONIE_SAX), route)
        attendre { !present("feuille-morceau") }
    }

    @Test
    fun `l'editeur s'ouvre avec le morceau`() {
        afficher { EcranEditionSetlist(RouteEditionSetlist(oeuvre = bolero, ensemble = HARMONIE_SAX), navigateur) }
        attendre { present("champ-titre") }
        if (present("onglet-morceaux")) compose.onNodeWithTag("onglet-morceaux").performClick()
        attendre { ecrit("Boléro") }
    }

    @Test
    fun `meme geste sur la fiche du morceau`() {
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, HARMONIE), navigateur) }
        attendre { present("ajouter-a-setlist") }
        toucher("ajouter-a-setlist")
        val jeudi = uuid("setlist:repetition-jeudi")
        attendre { present("choisir-setlist:$jeudi") }
        assertFalse("rien derrière la liste", present("retour-feuille"))
        image("oeuvre-setlists")
        toucher("choisir-setlist:$jeudi")
        attendre { present("message-action") }
        assertEquals(RADETZKY, lue(jeudi).elements.last().oeuvre)
        compose.onNodeWithTag("message-passager").assertIsDisplayed()
    }

    @Test
    fun `jamais propose en scene`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficher { EcranFormation(RouteFormation(HARMONIE_SAX), navigateur) }
        attendre { present("morceau:$bolero") }
        ouvrirFeuille()
        attendre { present("feuille-morceau") }
        compose.onNodeWithTag("toutes:$bolero").assertExists()
        assertFalse(present("setlist-plus:$bolero"))
    }

    @Test
    fun `sur la fiche en scene, rien a ajouter`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, HARMONIE), navigateur) }
        attendre { present("favori") }
        assertFalse(present("ajouter-a-setlist"))
    }
}
