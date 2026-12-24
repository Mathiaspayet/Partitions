package fr.partitions.lecteur.ui.theme

import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.LocalOverscrollFactory
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.LocalRippleConfiguration
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.reglages.ProfilEcran

/** Le profil d'écran en cours : `LocalProfilEcran.current == ProfilEcran.EINK` → pas d'animation. */
val LocalProfilEcran = staticCompositionLocalOf { ProfilEcran.CLASSIQUE }

/** Vrai sur liseuse e-ink (raccourci pour les écrans). */
val estEink: Boolean
    @Composable get() = LocalProfilEcran.current == ProfilEcran.EINK

/** Aucun retour visuel au toucher (e-ink : chaque effet coûterait un rafraîchissement d'écran). */
private object SansIndication : IndicationNodeFactory {
    override fun create(interactionSource: InteractionSource): DelegatableNode = object : Modifier.Node() {}
    override fun equals(other: Any?): Boolean = other === this
    override fun hashCode(): Int = 0
}

private val TYPOGRAPHIE = typographie(eink = false)
private val TYPOGRAPHIE_EINK = typographie(eink = true)

/**
 * Le thème de l'appli : couleurs ([Nuancier]), arrondis ([Formes]), police ([InstrumentSans]). `sombre` : voir [apparenceSombre] ;
 * sans effet sur liseuse.
 *
 * Profil EINK (§12.9) : 4 gris, pas d'ombre, bordures de 2 dp, pas de ripple, pas d'effet de fin de liste, cibles tactiles de
 * 56 dp. Les animations sont coupées par chaque écran (`if (estEink)`) et par la navigation.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ThemePartitions(profil: ProfilEcran = ProfilEcran.CLASSIQUE, sombre: Boolean = false, contenu: @Composable () -> Unit) {
    if (profil == ProfilEcran.EINK) {
        MaterialTheme(SCHEMA_EINK, shapes = formesMaterial(FORMES_EINK), typography = TYPOGRAPHIE_EINK) {
            CompositionLocalProvider(
                LocalProfilEcran provides profil,
                LocalNuancier provides NUANCIER_EINK,
                LocalFormes provides FORMES_EINK,
                LocalRippleConfiguration provides null,
                LocalIndication provides SansIndication,
                LocalOverscrollFactory provides null,
                LocalMinimumInteractiveComponentSize provides 56.dp,
                content = contenu,
            )
        }
    } else {
        MaterialTheme(if (sombre) SCHEMA_SOMBRE else SCHEMA_CLAIR, shapes = formesMaterial(FORMES_CLASSIQUES), typography = TYPOGRAPHIE) {
            CompositionLocalProvider(
                LocalProfilEcran provides profil,
                LocalNuancier provides if (sombre) NUANCIER_SOMBRE else NUANCIER_CLAIR,
                LocalFormes provides FORMES_CLASSIQUES,
                content = contenu,
            )
        }
    }
}
