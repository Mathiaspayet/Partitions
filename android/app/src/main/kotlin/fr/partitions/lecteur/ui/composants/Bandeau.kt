package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/** Le ton d'un bandeau : il change la couleur, jamais la forme. */
enum class TonBandeau { INFO, SUCCES, ATTENTION, ERREUR }

/**
 * Un bandeau discret, sur toute la largeur, sous la barre du haut (« Mise à jour disponible »,
 * « Le NAS ne répond pas : la synchronisation reprendra seule »). Le texte dit ce qui s'est passé puis
 * ce qu'on peut faire ; l'action est facultative. Jamais dans le lecteur en scène (voir GardienScene).
 *
 * En e-ink, les tons se distinguent par le fond : blanc (info, succès), gris (attention), noir (erreur).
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
        TonBandeau.INFO -> n.accentFond to schema.primary
        TonBandeau.SUCCES -> n.accentFond to n.succes
        TonBandeau.ATTENTION -> n.attentionFond to n.attention
        TonBandeau.ERREUR -> schema.errorContainer to schema.onErrorContainer
    }
    Surface(color = fond, contentColor = encre, modifier = modifier.fillMaxWidth()) {
        Column {
            Row(
                Modifier.padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp).heightIn(min = 48.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(texte, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f).padding(vertical = 6.dp))
                if (action != null) {
                    TextButton(
                        onClick = surAction,
                        modifier = Modifier.heightIn(min = 48.dp),
                        colors = ButtonDefaults.textButtonColors(contentColor = encre),
                    ) { Text(action, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold) }
                }
            }
            HorizontalDivider(thickness = n.bordure, color = if (estEink) schema.outline else n.ligne)
        }
    }
}
