package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.grandTitre
import fr.partitions.lecteur.ui.theme.titrePage
import fr.partitions.lecteur.ui.theme.valeurRangee

/** La marge des cartes au bord de la page. Les titres, posés sur la table, sont 4 dp plus loin : à l'aplomb de l'arrondi. */
val margeCartes: Dp
    @Composable get() = if (ecranEtroit) 16.dp else 24.dp

/** Un titre trop long pour l'écran rétrécit jusque-là avant d'être coupé. */
private val TITRE_MINIMAL = 19.sp

/**
 * Le titre d'une page, sur une ligne, posé sur la table sans fond ni trait. Une page de la navigation l'a en grand ; une page
 * intérieure (`retour`) a une flèche devant, et un titre plus petit. `aide` : un « ? » à droite, le seul endroit où l'on
 * explique. `actions` : avant ce « ? », deux au plus. Jamais de phrase dessous ; `sousTitre` seulement pour situer (« 12 morceaux »).
 */
@Composable
fun TitrePage(
    titre: String,
    modifier: Modifier = Modifier,
    retour: (() -> Unit)? = null,
    aide: (() -> Unit)? = null,
    sousTitre: String? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Row(
        // Téléphone couché : la hauteur va à la page.
        modifier = modifier.fillMaxWidth().heightIn(min = if (ecranBas) 56.dp else 72.dp).padding(start = if (retour != null) 6.dp else margeCartes + 4.dp, end = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (retour != null) {
            IconButton(onClick = retour) {
                Icon(painterResource(R.drawable.ic_retour), contentDescription = "Retour", tint = MaterialTheme.colorScheme.onSurface)
            }
        }
        val air = if (ecranBas) 4.dp else 8.dp
        Column(Modifier.weight(1f).padding(start = if (retour != null) 4.dp else 0.dp, end = 4.dp, top = air, bottom = air)) {
            val style = if (retour != null) titrePage else grandTitre
            Text(
                titre,
                style = style,
                color = MaterialTheme.colorScheme.onSurface,
                autoSize = TextAutoSize.StepBased(minFontSize = TITRE_MINIMAL, maxFontSize = style.fontSize, stepSize = 1.sp),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.semantics { heading() },
            )
            if (sousTitre != null) {
                Text(sousTitre, style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
            actions()
            if (aide != null) IconeAide(aide)
        }
    }
}

/** Le « ? » d'une page ou d'un panneau. */
@Composable
fun IconeAide(surClic: () -> Unit, modifier: Modifier = Modifier) {
    IconButton(onClick = surClic, modifier = modifier) {
        Icon(painterResource(R.drawable.accueil_aide), contentDescription = "Aide", tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/**
 * Le gabarit d'un écran ordinaire : [TitrePage], puis le contenu, sur la table, en
 * respectant les barres du système (affichage bord à bord).
 */
@Composable
fun EcranAvecBarre(
    titre: String,
    modifier: Modifier = Modifier,
    retour: (() -> Unit)? = null,
    aide: (() -> Unit)? = null,
    sousTitre: String? = null,
    actions: @Composable RowScope.() -> Unit = {},
    contenu: @Composable () -> Unit,
) {
    Surface(color = MaterialTheme.colorScheme.background, modifier = modifier.fillMaxSize()) {
        CompositionLocalProvider(LocalSurTable provides true) {
            Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top))) {
                TitrePage(titre, retour = retour, aide = aide, sousTitre = sousTitre, actions = actions)
                Box(Modifier.fillMaxWidth().weight(1f).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) {
                    contenu()
                }
            }
        }
    }
}
