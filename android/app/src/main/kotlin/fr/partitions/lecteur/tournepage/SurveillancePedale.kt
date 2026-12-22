package fr.partitions.lecteur.tournepage

import android.content.Context
import android.hardware.input.InputManager
import android.os.Handler
import android.os.Looper
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Les périphériques d'entrée branchés (claviers, pédales Bluetooth), par leur identifiant stable
 * (`InputDevice.descriptor`). Une interface pour que les tests simulent un branchement.
 */
interface SourcePeripheriques {
    /** Identifiants des périphériques connectés maintenant. */
    fun connectes(): Set<String>

    /** Appelle [changement] à chaque branchement ou débranchement ; renvoie de quoi arrêter d'écouter. */
    fun ecouter(changement: () -> Unit): () -> Unit
}

/** Les vrais périphériques, lus par l'InputManager d'Android. */
class PeripheriquesAndroid(contexte: Context) : SourcePeripheriques {
    private val gestionnaire = contexte.getSystemService(InputManager::class.java)

    override fun connectes(): Set<String> {
        val ids = gestionnaire?.inputDeviceIds ?: return emptySet()
        return ids.toList().mapNotNull { gestionnaire.getInputDevice(it)?.descriptor }.toSet()
    }

    override fun ecouter(changement: () -> Unit): () -> Unit {
        val g = gestionnaire ?: return {}
        val ecouteur = object : InputManager.InputDeviceListener {
            override fun onInputDeviceAdded(deviceId: Int) = changement()
            override fun onInputDeviceRemoved(deviceId: Int) = changement()
            override fun onInputDeviceChanged(deviceId: Int) = changement()
        }
        g.registerInputDeviceListener(ecouteur, Handler(Looper.getMainLooper()))
        return { g.unregisterInputDeviceListener(ecouteur) }
    }
}

/**
 * La source des périphériques pour tout l'écran : null = les vrais (InputManager) ; les tests y
 * posent des périphériques simulés, partagés par l'indicateur et par les zones du lecteur.
 */
val LocalPeripheriques = staticCompositionLocalOf<SourcePeripheriques?> { null }

/**
 * Vrai quand une pédale a été apprise et que son périphérique n'est plus connecté (§12.7). Suit les
 * branchements en direct ; la connexion ou la déconnexion ne touche jamais à la page affichée (T2).
 */
@Composable
fun pedaleDeconnectee(source: SourcePeripheriques? = null): Boolean {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val locale = LocalPeripheriques.current
    val android = remember(contexte) { PeripheriquesAndroid(contexte) }
    val peripheriques = source ?: locale ?: android
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    var connectes by remember(peripheriques) { mutableStateOf(peripheriques.connectes()) }
    DisposableEffect(peripheriques) {
        val arreter = peripheriques.ecouter { connectes = peripheriques.connectes() }
        onDispose { arreter() }
    }
    return reglages.pedale.pedaleDeconnectee(connectes)
}

/**
 * Indicateur discret « Pédale déconnectée » (rouge ; noir sur liseuse) dans un coin du lecteur. Rien
 * n'est affiché tant que la pédale apprise est connectée, ou si aucune pédale n'a été apprise.
 */
@Composable
fun IndicateurPedale(modifier: Modifier = Modifier, source: SourcePeripheriques? = null) {
    if (!pedaleDeconnectee(source)) return
    val fond = if (estEink) Color.Black else MaterialTheme.colorScheme.error
    Text(
        stringResource(R.string.tournepage_pedale_deconnectee),
        color = Color.White,
        style = MaterialTheme.typography.labelLarge,
        fontWeight = FontWeight.SemiBold,
        modifier = modifier
            .testTag("pedale-deconnectee")
            .background(fond, MaterialTheme.shapes.small)
            .padding(horizontal = 10.dp, vertical = 4.dp),
    )
}
