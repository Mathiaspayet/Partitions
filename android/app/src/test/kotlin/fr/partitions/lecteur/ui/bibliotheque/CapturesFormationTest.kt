package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.captureScreenRoboImage
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.FANFARE
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreFanfare
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteFormation
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * La page d'une formation sur chaque appareil : plusieurs saxophones par morceau, une seule partie par morceau, en
 * vignettes et en liste, et la feuille d'un morceau. Aussi avec un texte agrandi (1,3) et sur un petit téléphone (320 dp) : partout,
 * tout reste à portée du doigt et aucun mot n'est coupé.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesFormationTest(private val profil: ProfilsCapture, private val police: Float, private val variante: String) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1} {2}")
        fun parametres(): List<Array<Any>> = listOf(
            Triple(ProfilsCapture.TELEPHONE, 1f, ""), Triple(ProfilsCapture.TELEPHONE, 1.3f, ""), Triple(ProfilsCapture.TELEPHONE_COUCHE, 1f, ""),
            Triple(ProfilsCapture.TELEPHONE, 1f, "320"), Triple(ProfilsCapture.TELEPHONE, 1.3f, "320"),
            Triple(ProfilsCapture.TABLETTE, 1f, ""), Triple(ProfilsCapture.TABLETTE, 1.3f, ""), Triple(ProfilsCapture.TABLETTE, 1f, "portrait"),
            Triple(ProfilsCapture.LISEUSE, 1f, ""), Triple(ProfilsCapture.LISEUSE, 1.3f, ""),
        ).map { (profil, police, variante) -> arrayOf<Any>(profil, police, variante) }

        /** Un petit téléphone, et une tablette tenue droite sur le pupitre. */
        private val ECRANS = mapOf("320" to "w320dp-h568dp-port-hdpi", "portrait" to "w800dp-h1280dp-port-mdpi")

        /** Les deux écrans photographiés aussi dans les cas serrés. */
        private val SERRES = setOf("formation-saxophones", "formation-fanfare")
    }

    @get:Rule
    val capture = RegleCapture(profil, police, ECRANS[variante] ?: profil.qualificatifs)

    private val compose get() = capture.compose
    private lateinit var essai: ConteneurEssai
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(essai.conteneur)
        EssaiBibliotheque.miniatures(essai.conteneur)
        EssaiBibliotheque.saxophones(essai.conteneur)
        EssaiBibliotheque.fanfare(essai.conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
    }

    private fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun attendre(tag: String) = compose.waitUntil(20_000) {
        compose.waitForIdle()
        present(tag)
    }

    private fun afficher(ensemble: String, premier: String) {
        capture.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranFormation(RouteFormation(ensemble), NavigateurInerte) } } }
        attendre("morceau:$premier")
    }

    /** Tout à portée du doigt, aucun mot coupé ; une image aux tailles ordinaires, et pour les cas serrés de [SERRES]. */
    private fun controler(nom: String) {
        val cas = "$nom ($profil, police $police, $variante)"
        assertEquals(cas, emptyList<String>(), compose.defautsDeToucher())
        assertEquals("$cas : mots coupés", emptyList<String>(), compose.motsCoupes())
        image(nom) { capture.photographier(it) }
    }

    private fun image(nom: String, photographier: (String) -> Unit) = when {
        police != 1f && variante.isNotEmpty() -> Unit
        nom in SERRES -> photographier(listOfNotNull(nom, variante.ifEmpty { null }, if (police != 1f) "police" else null).joinToString("-"))
        police == 1f && variante.isEmpty() && profil != ProfilsCapture.TELEPHONE_COUCHE -> photographier(nom)
        else -> Unit
    }

    /** L'écran entier, fenêtre de la feuille comprise. */
    @OptIn(ExperimentalRoborazziApi::class)
    private fun imageEcran(nom: String) {
        compose.waitForIdle()
        image(nom) { captureScreenRoboImage("src/test/screenshots/$it-${profil.suffixe}.png") }
    }

    private fun allerAuxArchives(morceau: String) {
        if (profil == ProfilsCapture.LISEUSE) {
            while (!present("archives")) compose.onNodeWithText("Suivante").performClick()
        } else {
            compose.onNodeWithTag("repertoire").performScrollToNode(hasTestTag("morceau:$morceau"))
        }
    }

    private fun enListe() = runBlocking { essai.conteneur.reglages.ecrireModule("formation.affichage", "liste") }

    /** « L'onglet de l'harmonie », comme il s'ouvre : en vignettes, les autres saxophones au pied des pages, puis les archivés. */
    @Test
    fun saxophones() {
        afficher(HARMONIE_SAX, oeuvreSax("bolero"))
        controler("formation-saxophones")
        allerAuxArchives(oeuvreSax("sylvia"))
        controler("formation-archives")
    }

    @Test
    fun uneSeulePartie() {
        afficher(FANFARE, oeuvreFanfare(0))
        controler("formation-fanfare")
        allerAuxArchives(oeuvreFanfare(37))
        controler("formation-fanfare-archives")
    }

    /** Un répertoire court : moins de colonnes, et des pages plus hautes. */
    @Test
    fun repertoireCourt() {
        afficher(DonneesEssai.GROUPE_POP, DonneesEssai.uuid("oeuvre:greensleeves"))
        controler("formation-courte")
    }

    /** En liste : ma partie avant le compositeur, les autres saxophones en pastilles. */
    @Test
    fun saxophonesEnListe() {
        enListe()
        afficher(HARMONIE_SAX, oeuvreSax("bolero"))
        controler("formation-liste-saxophones")
        allerAuxArchives(oeuvreSax("sylvia"))
        controler("formation-liste-archives")
    }

    @Test
    fun uneSeulePartieEnListe() {
        enListe()
        afficher(FANFARE, oeuvreFanfare(0))
        controler("formation-liste-fanfare")
        allerAuxArchives(oeuvreFanfare(37))
        controler("formation-liste-fanfare-archives")
    }

    @Test
    fun feuilleDuMorceau() {
        afficher(HARMONIE_SAX, oeuvreSax("bolero"))
        compose.onNodeWithTag("actions:${oeuvreSax("carmen")}").performClick()
        attendre("feuille-morceau")
        imageEcran("formation-feuille")
    }

    @Test
    fun choixDesInstruments() {
        afficher(HARMONIE_SAX, oeuvreSax("bolero"))
        compose.onNodeWithTag("instruments").performClick()
        attendre("choix-instruments")
        imageEcran("formation-instruments")
    }
}
