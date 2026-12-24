package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical

/** Plus large, un interrupteur serait trop loin de ce qu'il règle. */
val LARGEUR_CARTES = 688.dp

/** Une page de réglages : des [CartePage] l'une sous l'autre, sous la barre du haut. Elle défile (sans élan sur liseuse). */
@Composable
fun PageCartes(modifier: Modifier = Modifier, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxSize().then(defilementVertical())) {
        Column(Modifier.widthIn(max = LARGEUR_CARTES).fillMaxWidth().padding(top = 4.dp, bottom = 24.dp).margeBasse(), content = contenu)
    }
}

/** Une [Carte] à la marge de la page. */
@Composable
fun CartePage(modifier: Modifier = Modifier, contenu: @Composable () -> Unit) = Carte(modifier.padding(horizontal = margeCartes), contenu)
