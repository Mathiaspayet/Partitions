package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier

/**
 * Le champ de recherche instantanée : la liste se filtre à chaque lettre, sans réseau et sans changer d'écran. `courte` : ce
 * qui remplace l'indication quand elle ne tient pas entière (« Chercher » vaut mieux que « Chercher un mo… »).
 */
@Composable
fun ChampRecherche(texte: String, surChangement: (String) -> Unit, modifier: Modifier = Modifier, indication: String? = null, courte: String? = null) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.champ
    val focus = LocalFocusManager.current
    val cadre = cadreCommande
    val style = MaterialTheme.typography.bodyLarge.copy(lineHeight = 21.sp, color = schema.onSurface)
    val longue = indication ?: stringResource(R.string.bibliotheque_recherche_indication)
    BasicTextField(
        value = texte,
        onValueChange = surChangement,
        modifier = modifier.testTag("recherche").semantics { contentDescription = longue },
        textStyle = style,
        singleLine = true,
        cursorBrush = SolidColor(schema.primary),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { focus.clearFocus() }),
    ) { saisie ->
        Row(
            Modifier.fillMaxWidth().heightIn(min = 48.dp).background(schema.surface, forme).then(if (cadre != null) Modifier.border(n.bordure, cadre, forme) else Modifier).padding(start = 15.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Icon(painterResource(R.drawable.ic_recherche), contentDescription = null, tint = schema.onSurfaceVariant, modifier = Modifier.size(21.dp))
            BoxWithConstraints(Modifier.weight(1f)) {
                if (texte.isEmpty()) {
                    val place = constraints.maxWidth
                    val mesureur = rememberTextMeasurer()
                    val montree = remember(longue, courte, place, style) { if (courte == null || mesureur.measure(longue, style, maxLines = 1).size.width <= place) longue else courte }
                    Text(montree, style = style, color = schema.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                saisie()
            }
            if (texte.isNotEmpty()) {
                IconButton(onClick = { surChangement("") }) {
                    Icon(painterResource(R.drawable.setlists_retirer), contentDescription = stringResource(R.string.bibliotheque_recherche_effacer), tint = schema.onSurfaceVariant)
                }
            }
        }
    }
}
