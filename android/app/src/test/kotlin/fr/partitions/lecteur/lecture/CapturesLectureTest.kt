package fr.partitions.lecteur.lecture

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_TROMPETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.noyau.navigation.ModePage
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Captures du lecteur sur la tablette classique et sur la liseuse e-ink, avec les PDF de
 * contrats/pdf rendus par MoteurPdfImages : une page, deux pages, demi-page, setlist (tacet, pause,
 * bandeau « Ensuite »), thèmes contraste élevé et noir, partie illisible, barre et panneaux, rognage.
 * Enregistrer : `gradle-verrou.sh :app:recordRoborazziDebug` ; les PNG sont dans src/test/screenshots/.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesLectureTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val compose get() = capture.compose
    private lateinit var essai: ConteneurEssai

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun regler(changement: (ReglagesAppareil) -> ReglagesAppareil) = runBlocking {
        val voulu = essai.conteneur.reglages.modifier(changement)
        withTimeout(5_000) { essai.conteneur.reglagesActuels.first { it == voulu } }
    }

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun attendreAbsent(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isEmpty() }

    /** Ouvre le lecteur et attend ce qui doit être affiché (les pages par défaut). */
    private fun ouvrir(route: RouteLecture, attendu: SemanticsMatcher = hasTestTag("pages")) {
        capture.afficher {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranLecture(route, NavigateurInerte) }
        }
        attendre(attendu)
    }

    private fun toucher(fractionX: Float) {
        compose.onNodeWithTag("ecran:Lecture").performTouchInput { click(Offset(width * fractionX, height * 0.5f)) }
        compose.waitForIdle()
    }

    /** Un toucher au milieu cache la barre d'outils (montrée à l'ouverture en répétition). */
    private fun cacherBarre() {
        toucher(0.5f)
        attendreAbsent(hasTestTag("barre-lecture"))
    }

    @Test
    fun une_page_et_barre() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        attendre(hasTestTag("barre-lecture"))
        capture.photographier("lecture-barre")
        cacherBarre()
        capture.photographier("lecture-une-page")
    }

    @Test
    fun panneau_affichage() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        compose.onNodeWithText("Affichage").performClick()
        attendre(hasTestTag("panneau-affichage"))
        capture.photographier("lecture-panneau-affichage")
    }

    @Test
    fun deux_pages() {
        // Sur la liseuse (à la verticale), « deux pages » revient à une page par écran (§12.6).
        regler { it.copy(modePage = ModePage(ModePage.DEUX_PAGES, 2)) }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        cacherBarre()
        capture.photographier("lecture-deux-pages")
    }

    @Test
    fun demi_page() {
        regler { it.copy(modePage = ModePage(ModePage.DEMI_PAGE)) }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        // Page tournée : le haut de la page 3 et le bas de la page 2, la ligne et sa poignée.
        toucher(0.95f)
        attendre(hasTestTag("poignee-coupure"))
        capture.photographier("lecture-demi-page")
    }

    @Test
    fun setlist_tacet() {
        ouvrir(RouteLecture(setlist = uuid("setlist:fete-musique"), element = "e3"), hasTestTag("page-speciale"))
        cacherBarre()
        capture.photographier("lecture-setlist-tacet")
    }

    @Test
    fun setlist_pause() {
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e3"), hasTestTag("page-speciale"))
        cacherBarre()
        capture.photographier("lecture-setlist-pause")
    }

    @Test
    fun setlist_bandeau_et_proposition_de_scene() {
        // Concert daté d'aujourd'hui : la proposition d'entrer en scène, sous la barre, à l'ouverture.
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR))
        attendre(hasTestTag("proposition-scene"))
        capture.photographier("lecture-proposition-scene")
        // Elle s'efface avec la barre dès la première page tournée.
        toucher(0.95f)
        attendre(hasTestTag("repere") and hasText("1/5 · p. 2/3"))
        toucher(0.95f)
        attendre(hasTestTag("bandeau-ensuite"))
        attendreAbsent(hasTestTag("proposition-scene"))
        capture.photographier("lecture-setlist-bandeau")
    }

    @Test
    fun setlist_aller_a() {
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e2"))
        compose.onNodeWithText("Aller à").performClick()
        attendre(hasTestTag("panneau-aller_a"))
        capture.photographier("lecture-panneau-aller-a")
    }

    @Test
    fun panneau_parties() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        compose.onNodeWithText("Parties").performClick()
        attendre(hasText("Trompette", substring = true))
        capture.photographier("lecture-panneau-parties")
    }

    @Test
    fun theme_contraste() {
        regler { it.copy(themeLecture = ThemeLecture.CONTRASTE) }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        cacherBarre()
        capture.photographier("lecture-theme-contraste")
    }

    @Test
    fun theme_noir() {
        regler { it.copy(themeLecture = ThemeLecture.NOIR) }
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        cacherBarre()
        capture.photographier("lecture-theme-noir")
    }

    @Test
    fun partie_illisible() {
        // Le PDF de la trompette abîmé sur la tablette : un message, pas un plantage.
        essai.conteneur.dossiers.pdf(DonneesEssai.PDF.getValue("tailles-mixtes.pdf")).writeText("pas un PDF")
        ouvrir(RouteLecture(partie = RADETZKY_TROMPETTE), hasTestTag("probleme-lecture"))
        capture.photographier("lecture-partie-illisible")
    }

    @Test
    fun editeur_rognage() {
        ouvrir(RouteLecture(partie = RADETZKY_CLARINETTE))
        compose.onNodeWithText("Page").performClick()
        compose.onNodeWithText("Rogner cette page…").performClick()
        attendre(hasTestTag("image-a-rogner"))
        capture.photographier("lecture-editeur-rognage")
    }
}
