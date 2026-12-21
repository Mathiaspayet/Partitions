package fr.partitions.lecteur.essai

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onRoot
import com.github.takahirom.roborazzi.captureRoboImage
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.theme.ThemePartitions
import org.junit.rules.RuleChain
import org.junit.rules.TestRule
import org.junit.runner.Description
import org.junit.runners.model.Statement
import org.robolectric.RuntimeEnvironment

/**
 * Les deux appareils de référence des captures d'écran (Roborazzi), pour tous les modules :
 * - TABLETTE : tablette classique 10 pouces, à l'horizontale ;
 * - LISEUSE : liseuse e-ink 10,3 pouces (type Onyx Note Air), à la verticale, profil EINK.
 * Un écran laid, tronqué, illisible ou en anglais dans l'une des deux est un défaut.
 */
enum class ProfilsCapture(val qualificatifs: String, val profil: ProfilEcran, val suffixe: String) {
    TABLETTE("w1280dp-h800dp-land-mdpi", ProfilEcran.CLASSIQUE, "tablette"),
    LISEUSE("w702dp-h936dp-port-xhdpi", ProfilEcran.EINK, "liseuse"),
    ;

    companion object {
        /** Pour `@ParameterizedRobolectricTestRunner.Parameters`. */
        @JvmStatic
        fun parametres(): List<Array<Any>> = entries.map { arrayOf(it) }
    }
}

/**
 * Règle de capture : règle la taille d'écran du profil AVANT que la règle Compose lance l'activité,
 * puis [capturer] affiche un contenu dans le thème du profil et enregistre
 * `src/test/screenshots/<nom>-<tablette|liseuse>.png`.
 *
 * Exemple (dans une classe `@RunWith(ParameterizedRobolectricTestRunner::class)`,
 * `@GraphicsMode(GraphicsMode.Mode.NATIVE)`) :
 * ```
 * @get:Rule val capture = RegleCapture(profil)
 * @Test fun bibliotheque() = capture.capturer("bibliotheque") { EcranBibliotheque(NavigateurInerte) }
 * ```
 */
class RegleCapture(val profil: ProfilsCapture) : TestRule {
    val compose: ComposeContentTestRule = createComposeRule()

    private val chaine: RuleChain = RuleChain.outerRule { base, _ ->
        object : Statement() {
            override fun evaluate() {
                RuntimeEnvironment.setQualifiers(profil.qualificatifs)
                base.evaluate()
            }
        }
    }.around(compose)

    override fun apply(base: Statement, description: Description): Statement = chaine.apply(base, description)

    /** Affiche `contenu` dans le thème du profil, sur le fond de l'appli (sans le capturer). */
    fun afficher(contenu: @Composable () -> Unit) {
        compose.setContent {
            ThemePartitions(profil.profil) {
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

    /** Capture ce qui est affiché. */
    fun photographier(nom: String) {
        compose.waitForIdle()
        compose.onRoot().captureRoboImage("src/test/screenshots/$nom-${profil.suffixe}.png")
    }
}
