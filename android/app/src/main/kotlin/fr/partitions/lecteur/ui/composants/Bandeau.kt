package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/** Au-delà de ce nombre de lettres (« Synchroniser »), l'action passe sous le texte sur un écran étroit. */
private const val ACTION_COURTE = 12

/** Le ton d'un bandeau : il change la couleur, jamais la forme. */
enum class TonBandeau { INFO, SUCCES, ATTENTION, ERREUR }

/**
 * Un bandeau discret, sous la barre du haut (« Mise à jour disponible »,
 * « Le NAS ne répond pas : la synchronisation reprendra seule »). Le texte dit ce qui s'est passé puis
 * ce qu'on peut faire ; l'action est facultative. Jamais dans le lecteur en scène (voir GardienScene).
 *
 * Il est arrondi : l'appelant lui laisse une marge de 16 dp de chaque côté. Sur liseuse, sans gris derrière un texte : attention a son texte en gras, erreur est sur fond noir.
 */
@Composable
fun BandeauInfo(
    texte: String,
    modifier: Modifier = Modifier,
    ton: TonBandeau = TonBandeau.INFO,
    action: String? = null,
    surAction: () -> Unit = {},
) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val (fond, encre) = when (ton) {
        TonBandeau.INFO -> schema.surface to schema.onSurface
        TonBandeau.SUCCES -> n.succesFond to n.succes
        TonBandeau.ATTENTION -> n.attentionFond to n.attention
        TonBandeau.ERREUR -> schema.errorContainer to schema.onErrorContainer
    }
    val bouton: @Composable (Modifier) -> Unit = { m ->
        if (action != null) {
            TextButton(
                onClick = surAction,
                modifier = m.heightIn(min = 48.dp),
                colors = ButtonDefaults.textButtonColors(contentColor = if (ton == TonBandeau.INFO) schema.primary else encre),
            ) { Text(action, style = MaterialTheme.typography.labelLarge, fontWeight = Graisses.FORT) }
        }
    }
    // Sur un téléphone, une action un peu longue (« Retirer quand même… ») ne laisserait au texte qu'une
    // colonne de quelques lettres : elle passe dessous.
    val dessous = ecranEtroit && action != null && action.length > ACTION_COURTE
    Surface(
        color = fond, contentColor = encre, shape = LocalFormes.current.ligne,
        border = if (estEink) BorderStroke(n.bordure, schema.outline) else null, modifier = modifier.fillMaxWidth(),
    ) {
        Column {
            Row(
                Modifier.padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp).heightIn(min = 48.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(texte, style = MaterialTheme.typography.bodyMedium, fontWeight = if (estEink && ton == TonBandeau.ATTENTION) Graisses.FORT else null, modifier = Modifier.weight(1f).padding(vertical = 6.dp))
                if (!dessous) bouton(Modifier)
            }
            if (dessous) bouton(Modifier.align(Alignment.End).padding(end = 8.dp))
        }
    }
}
