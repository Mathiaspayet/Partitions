package fr.partitions.lecteur.ui.theme

import android.app.UiModeManager
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Build
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.LocalActivity
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.toArgb
import fr.partitions.lecteur.reglages.Apparence
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil

/** L'appli est-elle en sombre ? `appareilSombre` : le réglage d'Android. Une liseuse est toujours claire (§12.9). */
fun apparenceSombre(apparence: Apparence, profil: ProfilEcran, appareilSombre: Boolean): Boolean = profil != ProfilEcran.EINK && when (apparence) {
    Apparence.APPAREIL -> appareilSombre
    Apparence.CLAIRE -> false
    Apparence.SOMBRE -> true
}

/**
 * La même, suivie en direct ; figée en scène : un Android qui passe en sombre à la tombée de la nuit ne change rien sous les
 * yeux du musicien.
 */
@Composable
fun apparenceSombre(reglages: ReglagesAppareil, enScene: Boolean): Boolean {
    val voulue = apparenceSombre(reglages.apparence, reglages.profilEcran, isSystemInDarkTheme())
    val gardee = remember { booleanArrayOf(voulue) }
    if (!enScene) gardee[0] = voulue
    return gardee[0]
}

// Les voiles d'androidx derrière les trois boutons d'Android, là où il ne sait pas en mettre un lui-même.
private val VOILE_CLAIR = Color.argb(0xE6, 0xFF, 0xFF, 0xFF)
private val VOILE_SOMBRE = Color.argb(0x80, 0x1B, 0x1B, 0x1B)

/**
 * Accorde la fenêtre au thème : l'heure et les boutons d'Android lisibles, et le fond qu'on aperçoit avant la première image.
 * Le choix est aussi confié à Android (12 et plus) : son écran de lancement prend la même apparence, sans éclair blanc la nuit.
 * Avant Android 12, il suit l'appareil.
 */
@Composable
fun FenetreAccordee(sombre: Boolean, reglages: ReglagesAppareil) {
    val activite = LocalActivity.current as? ComponentActivity ?: return
    val fond = MaterialTheme.colorScheme.background.toArgb()
    DisposableEffect(activite, sombre, fond) {
        activite.enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { sombre },
            navigationBarStyle = SystemBarStyle.auto(VOILE_CLAIR, VOILE_SOMBRE) { sombre },
        )
        activite.window.setBackgroundDrawable(ColorDrawable(fond))
        onDispose {}
    }
    val apparence = if (reglages.profilEcran == ProfilEcran.EINK) Apparence.CLAIRE else reglages.apparence
    DisposableEffect(activite, apparence) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            activite.getSystemService(UiModeManager::class.java)?.setApplicationNightMode(
                when (apparence) {
                    Apparence.APPAREIL -> UiModeManager.MODE_NIGHT_AUTO
                    Apparence.CLAIRE -> UiModeManager.MODE_NIGHT_NO
                    Apparence.SOMBRE -> UiModeManager.MODE_NIGHT_YES
                },
            )
        }
        onDispose {}
    }
}
