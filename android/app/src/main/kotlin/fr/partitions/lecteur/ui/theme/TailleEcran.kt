package fr.partitions.lecteur.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.platform.LocalConfiguration

/**
 * Les deux limites qui séparent un téléphone d'une tablette (architecture §12.1). Elles se lisent sur
 * la fenêtre de l'appli, pas sur l'appareil : une tablette en écran partagé en profite aussi, et un
 * téléphone tourné passe de « étroit » à « bas ».
 */
object TailleEcran {
    /** En dessous de cette largeur (dp), ce qui était côte à côte passe l'un sous l'autre. */
    const val LARGEUR_ETROITE_DP = 600

    /** En dessous de cette hauteur (dp), une page entière de partition est illisible. */
    const val HAUTEUR_BASSE_DP = 480
}

/** Écran étroit : un téléphone tenu droit. */
val ecranEtroit: Boolean
    @Composable @ReadOnlyComposable
    get() = LocalConfiguration.current.screenWidthDp < TailleEcran.LARGEUR_ETROITE_DP

/** Écran bas : un téléphone couché. */
val ecranBas: Boolean
    @Composable @ReadOnlyComposable
    get() = LocalConfiguration.current.screenHeightDp < TailleEcran.HAUTEUR_BASSE_DP
