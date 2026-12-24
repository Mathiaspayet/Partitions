package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Ce qui s'ouvre au-dessus de la page, toujours parce qu'on l'a demandé : une feuille basse sur un téléphone, un menu
 * près du doigt sur une tablette, un panneau bordé posé d'un coup sur une liseuse (ni voile, ni glissement, ni
 * animation : chaque image intermédiaire y laisserait une trace). À appeler dans la boîte du bouton qui l'ouvre : le menu
 * s'y accroche. `page` : quand le contenu est remplacé par un autre, il se lit depuis le haut.
 */
@Composable
fun Feuille(surFermer: () -> Unit, modifier: Modifier = Modifier, largeur: Dp = 360.dp, page: Any? = null, contenu: @Composable () -> Unit) {
    CompositionLocalProvider(LocalSurTable provides false, LocalMargeBasse provides 0.dp) { FeuilleSelonEcran(surFermer, modifier, largeur, page, contenu) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FeuilleSelonEcran(surFermer: () -> Unit, modifier: Modifier, largeur: Dp, page: Any?, contenu: @Composable () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    when {
        estEink -> Dialog(onDismissRequest = surFermer, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
            val fenetre = (LocalView.current.parent as? DialogWindowProvider)?.window
            SideEffect {
                fenetre?.setWindowAnimations(0)
                fenetre?.setDimAmount(0f)
            }
            Box(
                Modifier.fillMaxSize().clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = stringResource(R.string.bibliotheque_fermer), onClick = surFermer)
                    .windowInsetsPadding(WindowInsets.safeDrawing).padding(16.dp),
                // Au milieu : en bas, il cacherait la moitié de la barre de navigation.
                contentAlignment = Alignment.Center,
            ) {
                Surface(
                    // Toucher le panneau entre deux boutons ne le ferme pas.
                    onClick = {},
                    interactionSource = remember { MutableInteractionSource() },
                    modifier = modifier.widthIn(max = 560.dp).fillMaxWidth(),
                    color = schema.surface, shape = LocalFormes.current.menu, border = BorderStroke(n.bordure, n.cadre),
                ) { key(page) { Column(defilementVertical()) { contenu() } } }
            }
        }
        ecranEtroit -> ModalBottomSheet(
            onDismissRequest = surFermer,
            modifier = modifier,
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            shape = LocalFormes.current.feuille,
            containerColor = schema.surface,
            contentColor = schema.onSurface,
            scrimColor = n.voile,
            dragHandle = { Poignee(Modifier.padding(top = 8.dp, bottom = 5.dp)) },
        ) { key(page) { Column(defilementVertical()) { contenu() } } }
        else -> DropdownMenu(
            expanded = true, onDismissRequest = surFermer, modifier = modifier.width(largeur), scrollState = key(page) { rememberScrollState() },
            shape = LocalFormes.current.menu, containerColor = schema.surface, border = BorderStroke(0.75.dp, n.cadre),
        ) { contenu() }
    }
}

/** Le petit trait en haut d'une feuille : elle se tire vers le bas. */
@Composable
fun Poignee(modifier: Modifier = Modifier) =
    Box(modifier.size(36.dp, 5.dp).background(LocalNuancier.current.bordFort, LocalFormes.current.puce))
