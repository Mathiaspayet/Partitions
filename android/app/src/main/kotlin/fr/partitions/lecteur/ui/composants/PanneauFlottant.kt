package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier

/** Un panneau posé sur l'écran, comme les menus de l'appli : une surface arrondie, un trait franc, pas d'ombre. */
@Composable
fun PanneauFlottant(modifier: Modifier = Modifier, contenu: @Composable () -> Unit) {
    val n = LocalNuancier.current
    Surface(
        modifier = modifier,
        shape = LocalFormes.current.menu,
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.onSurface,
        border = BorderStroke(n.bordure, n.bordFort),
    ) { CompositionLocalProvider(LocalSurTable provides false, content = contenu) }
}
