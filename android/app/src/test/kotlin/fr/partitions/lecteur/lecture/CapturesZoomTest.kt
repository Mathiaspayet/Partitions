package fr.partitions.lecteur.lecture

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.annotations.LocalFabriqueSaisie
import fr.partitions.lecteur.annotations.SaisieFactice
import fr.partitions.lecteur.commun.MouvementPince
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.addJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/** La page agrandie, photographiée (§12.5) : téléphone tenu droit, tablette, liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesZoomTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun profils() = listOf(ProfilsCapture.TELEPHONE, ProfilsCapture.TABLETTE, ProfilsCapture.LISEUSE)
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val compose get() = capture.compose
    private lateinit var essai: ConteneurEssai
    private lateinit var saisie: SaisieFactice

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(essai.conteneur)
        runBlocking {
            // Un trait et un texte sur la page : ils doivent s'agrandir avec elle, au même endroit.
            essai.conteneur.ecritures.creerAnnotation(
                RADETZKY_CLARINETTE, 1, "trait",
                buildJsonObject {
                    put("outil", "stylo"); put("couleur", "#C1121F"); put("epaisseur", 0.004)
                    putJsonArray("points") {
                        for ((x, y) in listOf(0.40 to 0.40, 0.46 to 0.37, 0.52 to 0.37, 0.58 to 0.40)) addJsonArray { add(x); add(y); add(JsonPrimitive(1.0)) }
                    }
                },
            )
            essai.conteneur.ecritures.creerAnnotation(
                RADETZKY_CLARINETTE, 1, "texte",
                buildJsonObject { put("x", 0.42); put("y", 0.45); put("texte", "rit."); put("taille", 0.03); put("couleur", "#1D4ED8") },
            )
        }
    }

    @After
    fun fermer() = essai.fermer()

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun ouvrir() {
        capture.afficher {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalFabriqueSaisie provides { SaisieFactice().also { saisie = it } }) {
                EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), NavigateurInerte)
            }
        }
        attendre(hasTestTag("pages"))
        attendre(hasTestTag("barre-lecture"))
    }

    /** La page agrandie, une fois redessinée. */
    private fun attendreNette() {
        attendre(hasTestTag("pastille-zoom"))
        attendre(hasTestTag("pages") and SemanticsMatcher.expectValue(PagesNettes, true))
        compose.waitForIdle()
    }

    /** Deux doigts écartés au milieu de l'écran, jusqu'à deux fois. */
    private fun pincer() {
        compose.onNodeWithTag("ecran:Lecture").performTouchInput {
            val demi = Offset(width * 0.08f, width * 0.08f)
            down(0, center - demi)
            down(1, center + demi)
            for (i in 1..8) {
                updatePointerTo(0, center - demi * (1 + i / 8f))
                updatePointerTo(1, center + demi * (1 + i / 8f))
                move()
            }
            up(0)
            up(1)
        }
        attendreNette()
    }

    @Test
    fun lecture_agrandie() {
        ouvrir()
        compose.onNodeWithTag("ecran:Lecture").performTouchInput { click(center) }
        compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("barre-lecture")).fetchSemanticsNodes().isEmpty() }
        pincer()
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        capture.photographier("zoom-lecture")
    }

    @Test
    fun annotation_agrandie() {
        ouvrir()
        compose.onNodeWithText("Annoter").performClick()
        attendre(hasTestTag("calque-entree"))
        // Au doigt, la pince est reconnue par la couche de saisie, qui la donne au lecteur (SaisieAuDoigtTest).
        val centre = compose.onNodeWithTag("ecran:Lecture").fetchSemanticsNode().size.let { Offset(it.width / 2f, it.height / 2f) }
        compose.runOnUiThread {
            saisie.rappel!!.pince(MouvementPince(centre.x, centre.y, 0f, 0f, 2f))
            saisie.rappel!!.pinceFinie()
        }
        attendreNette()
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        capture.photographier("zoom-annotation")
    }

    @Test
    fun panneau_page() {
        if (profil != ProfilsCapture.TELEPHONE) return
        ouvrir()
        compose.onNodeWithText("Page").performClick()
        attendre(hasTestTag("zoom-plus"))
        repeat(2) { compose.onNodeWithTag("zoom-plus").performClick() }
        attendreNette()
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        capture.photographier("zoom-panneau-page")
    }
}
