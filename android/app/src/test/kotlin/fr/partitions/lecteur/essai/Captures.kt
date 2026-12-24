package fr.partitions.lecteur.essai

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onRoot
import com.github.takahirom.roborazzi.captureRoboImage
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.theme.ThemePartitions
import org.junit.Assert.assertEquals
import org.junit.rules.RuleChain
import org.junit.rules.TestRule
import org.junit.runner.Description
import org.junit.runners.model.Statement
import org.robolectric.RuntimeEnvironment

/**
 * Les appareils de référence des captures d'écran (Roborazzi). Pour tous les modules ([parametres]) :
 * - TABLETTE : tablette classique 10 pouces, à l'horizontale ;
 * - LISEUSE : liseuse e-ink 10,3 pouces (type Onyx Note Air), à la verticale, profil EINK.
 * Un écran laid, tronqué, illisible ou en anglais dans l'une des deux est un défaut.
 *
 * Pour les écrans qui changent le plus sur un téléphone (`CapturesTelephoneTest` seulement, afin de ne
 * pas doubler la durée de la CI) : TELEPHONE, tenu droit, et TELEPHONE_COUCHE. Ce sont les plus petits
 * téléphones courants : ce qui y tient tient sur les autres.
 */
enum class ProfilsCapture(val qualificatifs: String, val profil: ProfilEcran, val suffixe: String) {
    TABLETTE("w1280dp-h800dp-land-mdpi", ProfilEcran.CLASSIQUE, "tablette"),
    LISEUSE("w702dp-h936dp-port-xhdpi", ProfilEcran.EINK, "liseuse"),
    TELEPHONE("w360dp-h780dp-port-hdpi", ProfilEcran.CLASSIQUE, "telephone"),
    TELEPHONE_COUCHE("w780dp-h360dp-land-hdpi", ProfilEcran.CLASSIQUE, "telephone-couche"),
    ;

    companion object {
        /** Pour `@ParameterizedRobolectricTestRunner.Parameters` : la tablette et la liseuse. */
        @JvmStatic
        fun parametres(): List<Array<Any>> = listOf(TABLETTE, LISEUSE).map { arrayOf(it) }

        /** Les deux tenues du téléphone. */
        @JvmStatic
        fun telephones(): List<Array<Any>> = listOf(TELEPHONE, TELEPHONE_COUCHE).map { arrayOf(it) }
    }
}

/**
 * Règle de capture : règle la taille d'écran du profil AVANT que la règle Compose lance l'activité,
 * puis [capturer] affiche un contenu dans le thème du profil et enregistre
 * `src/test/screenshots/<nom>-<suffixe du profil>.png`. `police` : taille de texte choisie dans Android ;
 * `qualificatifs` : un autre écran que celui du profil (sans capture).
 *
 * Exemple (dans une classe `@RunWith(ParameterizedRobolectricTestRunner::class)`,
 * `@GraphicsMode(GraphicsMode.Mode.NATIVE)`) :
 * ```
 * @get:Rule val capture = RegleCapture(profil)
 * @Test fun bibliotheque() = capture.capturer("bibliotheque") { EcranBibliotheque(NavigateurInerte) }
 * ```
 */
class RegleCapture(val profil: ProfilsCapture, private val police: Float = 1f, private val qualificatifs: String = profil.qualificatifs) : TestRule {
    val compose: ComposeContentTestRule = createComposeRule()

    /** L'appli en sombre ; peut changer en cours de test. Sans effet sur la liseuse. */
    var sombre by mutableStateOf(false)

    private val chaine: RuleChain = RuleChain.outerRule { base, _ ->
        object : Statement() {
            override fun evaluate() {
                RuntimeEnvironment.setQualifiers(qualificatifs)
                RuntimeEnvironment.setFontScale(police)
                base.evaluate()
            }
        }
    }.around(compose)

    override fun apply(base: Statement, description: Description): Statement = chaine.apply(base, description)

    /** Affiche `contenu` dans le thème du profil, sur le fond de l'appli (sans le capturer). */
    fun afficher(contenu: @Composable () -> Unit) {
        compose.setContent {
            ThemePartitions(profil.profil, sombre) {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { contenu() }
            }
        }
        compose.waitForIdle()
    }

    /** Affiche puis capture. */
    fun capturer(nom: String, contenu: @Composable () -> Unit) {
        afficher(contenu)
        photographier(nom)
    }

    /** Capture ce qui est affiché, après l'avoir contrôlé : chaque écran photographié se touche, se lit et se dit. */
    fun photographier(nom: String) {
        compose.waitForIdle()
        assertEquals("$nom : hors de portée du doigt", emptyList<String>(), compose.defautsDeToucher())
        assertEquals("$nom : mots coupés", emptyList<String>(), compose.motsCoupes())
        assertEquals("$nom : boutons sans nom pour TalkBack", emptyList<String>(), compose.boutonsMuets())
        compose.onRoot().captureRoboImage("src/test/screenshots/$nom-${profil.suffixe}.png")
    }
}
