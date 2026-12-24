package fr.partitions.lecteur.ui.composants

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.bibliotheque.LARGEUR_COLONNE_DP
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Sur un grand écran, plus large, un interrupteur serait trop loin de ce qu'il règle. Tenu debout, les cartes vont d'une marge à
 * l'autre : un peu plus courtes, elles auraient l'air mal alignées.
 */
val largeurCartes: Dp
    @Composable get() = if (LocalConfiguration.current.screenWidthDp >= LARGEUR_COLONNE_DP) 688.dp else Dp.Unspecified

/** Une page de réglages : des [CartePage] l'une sous l'autre, sous la barre du haut. Elle défile (sans élan sur liseuse). */
@Composable
fun PageCartes(modifier: Modifier = Modifier, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxSize().then(defilementVertical())) {
        Column(Modifier.widthIn(max = largeurCartes).fillMaxWidth().padding(top = 4.dp, bottom = 24.dp).margeBasse(), content = contenu)
    }
}

/** Une [Carte] à la marge de la page. */
@Composable
fun CartePage(modifier: Modifier = Modifier, contenu: @Composable () -> Unit) = Carte(modifier.padding(horizontal = margeCartes), contenu = contenu)

/**
 * Une carte qui dit une seule chose : son dessin, un titre, une ou deux phrases, puis ce qu'on peut faire. Pour les étapes du
 * premier lancement, une synchronisation, une mise à jour.
 */
@Composable
fun CarteMessage(titre: String, modifier: Modifier = Modifier, @DrawableRes icone: Int? = null, texte: String? = null, attention: Boolean = false, contenu: (@Composable ColumnScope.() -> Unit)? = null) = CartePage(modifier) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (icone != null) {
            val forme = LocalFormes.current.bouton
            val fond = if (estEink) Modifier.border(n.bordure, n.cadre, forme) else Modifier.background(if (attention) n.attentionFond else schema.primaryContainer, forme)
            Box(Modifier.size(48.dp).then(fond), contentAlignment = Alignment.Center) {
                Icon(painterResource(icone), contentDescription = null, tint = if (estEink) schema.onSurface else if (attention) n.attention else schema.onPrimaryContainer, modifier = Modifier.size(25.dp))
            }
        }
        Text(titre, style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(top = 4.dp).semantics { heading() })
        if (texte != null) Text(texte, style = MaterialTheme.typography.bodyLarge, color = schema.onSurfaceVariant)
        contenu?.invoke(this)
    }
}

/** Les boutons d'une page de cartes, côte à côte tant qu'ils tiennent. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun BoutonsCartes(modifier: Modifier = Modifier, contenu: @Composable () -> Unit) = FlowRow(
    modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically,
) { contenu() }
