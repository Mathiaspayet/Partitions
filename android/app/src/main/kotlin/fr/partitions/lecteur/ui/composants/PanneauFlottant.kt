package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.flottant

/** Un panneau posé sur l'écran, comme les menus de l'appli : une surface arrondie et une ombre douce ; un cadre noir sur liseuse. */
@Composable
fun PanneauFlottant(modifier: Modifier = Modifier, contenu: @Composable BoxScope.() -> Unit) {
    CompositionLocalProvider(LocalSurTable provides false, LocalContentColor provides MaterialTheme.colorScheme.onSurface) {
        // Il garde pour lui les touchers entre ses commandes : la page dessous ne tourne pas.
        Box(modifier.flottant(LocalFormes.current.menu).pointerInput(Unit) {}, content = contenu)
    }
}
