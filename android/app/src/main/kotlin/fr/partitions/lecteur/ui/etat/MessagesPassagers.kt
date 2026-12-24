package fr.partitions.lecteur.ui.etat

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest

/** Le temps de lire deux phrases ; un message grave, ou qui propose « Annuler », reste plus longtemps. */
private const val DUREE_MS = 6_000L
private const val DUREE_LONGUE_MS = 12_000L

/**
 * La place prise en bas de la fenêtre par la barre de navigation : les messages passagers s'affichent au-dessus,
 * elle reste utilisable. Fournie par la racine de l'appli ; absente (écran seul), rien n'est réservé.
 */
val LocalPlaceDesMessages = staticCompositionLocalOf<MutableState<Dp>?> { null }

/** Réserve `hauteur` en bas de la fenêtre (barres du système comprises) tant que l'écran qui l'appelle est là. */
@Composable
fun PlaceDesMessages(hauteur: Dp) {
    val place = LocalPlaceDesMessages.current ?: return
    DisposableEffect(place, hauteur) {
        place.value = hauteur
        onDispose { place.value = 0.dp }
    }
}

/**
 * Les messages de l'appli ([fr.partitions.lecteur.commun.GardienScene.signaler]), en bas de l'écran,
 * quelques secondes (toucher le message le retire) : ils ne prennent pas la main et n'empêchent rien.
 * Jamais en mode scène : le gardien les retient, et un message encore affiché à l'entrée en scène disparaît.
 */
@Composable
fun MessagesPassagers(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    var message by remember { mutableStateOf<Signalement?>(null) }
    LaunchedEffect(conteneur) {
        conteneur.gardien.signalements.collectLatest {
            message = it
            delay(if (it.grave || it.action != null) DUREE_LONGUE_MS else DUREE_MS)
            message = null
        }
    }
    val m = message
    if (m == null || enScene) return
    val schema = MaterialTheme.colorScheme
    Surface(
        modifier = modifier
            .windowInsetsPadding(WindowInsets.safeDrawing.union(WindowInsets(bottom = LocalPlaceDesMessages.current?.value ?: 0.dp)))
            .padding(16.dp)
            .widthIn(max = 600.dp)
            .testTag("message-passager")
            .semantics { liveRegion = LiveRegionMode.Polite },
        shape = LocalFormes.current.menu,
        color = if (m.grave) schema.errorContainer else schema.surface,
        contentColor = if (m.grave) schema.onErrorContainer else schema.onSurface,
        border = BorderStroke(LocalNuancier.current.bordure, if (m.grave) schema.error else LocalNuancier.current.bordFort),
    ) {
        Row(Modifier.clickable { message = null }, verticalAlignment = Alignment.CenterVertically) {
            Text(m.texte, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f, fill = false).padding(horizontal = 16.dp, vertical = 12.dp))
            m.action?.let { action ->
                BoutonTexte(
                    action.libelle,
                    {
                        message = null
                        action.agir()
                    },
                    Modifier.testTag("message-action"),
                )
            }
        }
    }
}
