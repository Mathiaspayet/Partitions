package fr.partitions.lecteur.scene

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.estEink
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlinx.coroutines.delay

/** Charge de la batterie (en %) et branchement. */
data class EtatBatterie(val pourcent: Int, val enCharge: Boolean)

/** Lit la batterie (diffusion « collante » d'Android, sans s'abonner). null si inconnue. */
fun lireBatterie(contexte: Context): EtatBatterie? {
    val intent: Intent = try {
        contexte.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    } catch (e: Exception) {
        null
    } ?: return null
    val niveau = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
    val echelle = intent.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
    if (niveau < 0 || echelle <= 0) return null
    val etat = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
    val enCharge = etat == BatteryManager.BATTERY_STATUS_CHARGING || etat == BatteryManager.BATTERY_STATUS_FULL
    return EtatBatterie((niveau * 100 / echelle).coerceIn(0, 100), enCharge)
}

/** Le texte affiché : « 21:43 · 78 % » (heure au format 24 h). */
fun texteHeureBatterie(contexte: Context, instant: Instant, zone: ZoneId, batterie: EtatBatterie?): String {
    val heure = DateTimeFormatter.ofPattern("HH:mm", Locale.FRANCE).format(instant.atZone(zone))
    if (batterie == null) return heure
    val charge = if (batterie.enCharge) {
        contexte.getString(R.string.scene_batterie_charge, batterie.pourcent)
    } else {
        contexte.getString(R.string.scene_batterie, batterie.pourcent)
    }
    return "$heure · $charge"
}

/** Millisecondes jusqu'au début de la minute suivante (l'heure change une fois par minute, pas plus). */
fun jusquALaMinute(instant: Instant): Long = 60_000L - Math.floorMod(instant.toEpochMilli(), 60_000L)

/**
 * L'heure et la batterie, discrètes, dans un coin du lecteur en scène (§12.10). Mises à jour une fois
 * par minute, au changement de minute (une seule image redessinée par minute sur liseuse).
 * Batterie faible (moins de 15 %) : texte plus marqué.
 */
@Composable
fun HeureBatterie(
    modifier: Modifier = Modifier,
    horloge: (() -> Instant)? = null,
    zone: ZoneId = ZoneId.systemDefault(),
    batterie: (() -> EtatBatterie?)? = null,
) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val maintenant by rememberUpdatedState(horloge ?: { conteneur.horloges.maintenant() })
    val lecture by rememberUpdatedState(batterie ?: { lireBatterie(contexte) })
    var instant by remember { mutableStateOf(maintenant()) }
    var etat by remember { mutableStateOf(lecture()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(jusquALaMinute(instant) + 50)
            instant = maintenant()
            etat = lecture()
        }
    }
    val faible = etat?.let { it.pourcent < 15 && !it.enCharge } == true
    Text(
        texteHeureBatterie(contexte, instant, zone, etat),
        style = MaterialTheme.typography.bodyMedium.chiffres,
        fontWeight = if (faible) Graisses.ACTIF else Graisses.CHOIX,
        color = if (faible) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier
            .testTag("heure-batterie")
            .background(MaterialTheme.colorScheme.surface.copy(alpha = if (estEink) 1f else 0.85f), MaterialTheme.shapes.small)
            .padding(horizontal = 8.dp, vertical = 2.dp),
    )
}
