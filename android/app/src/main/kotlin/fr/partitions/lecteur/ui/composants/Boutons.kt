package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.texteBouton

private val REMPLISSAGE = PaddingValues(horizontal = 20.dp, vertical = 12.dp)
private val REMPLISSAGE_SERRE = PaddingValues(horizontal = 12.dp, vertical = 12.dp)

/** L'action principale d'un écran (une seule par écran). */
@Composable
fun BoutonPrincipal(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    Button(
        onClick = onClick,
        enabled = actif,
        modifier = modifier.heightIn(min = 50.dp),
        contentPadding = REMPLISSAGE,
        shape = LocalFormes.current.principal,
        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp),
        colors = if (estEink) ButtonDefaults.buttonColors(disabledContainerColor = MaterialTheme.colorScheme.surface, disabledContentColor = MaterialTheme.colorScheme.onSurfaceVariant) else ButtonDefaults.buttonColors(),
        // Éteint sur liseuse : cerné de gris, le texte en gris foncé ; un gris pâle ne s'y lit pas.
        border = if (estEink) BorderStroke(LocalNuancier.current.bordure, if (actif) MaterialTheme.colorScheme.outline else LocalNuancier.current.ligne) else null,
    ) { Text(texte, style = texteBouton, fontWeight = Graisses.FORT, textAlign = TextAlign.Center) }
}

/** L'action principale quand elle efface : en rouge, et nulle part ailleurs. Noire sur liseuse, comme les autres. */
@Composable
fun BoutonDanger(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    val schema = MaterialTheme.colorScheme
    MaterialTheme(colorScheme = schema.copy(primary = schema.error, onPrimary = schema.onError)) { BoutonPrincipal(texte, onClick, modifier, actif) }
}

/** Une action secondaire : une surface (cernée hors de la table, [LocalSurTable]), le texte à l'encre. L'accent est pour la principale. `serre` : quatre mots courts sur une ligne de téléphone. */
@Composable
fun BoutonSecondaire(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true, serre: Boolean = false) {
    val n = LocalNuancier.current
    OutlinedButton(
        onClick = onClick,
        enabled = actif,
        // La même hauteur que le principal : ils sont souvent côte à côte.
        modifier = modifier.heightIn(min = 50.dp),
        contentPadding = if (serre) REMPLISSAGE_SERRE else REMPLISSAGE,
        shape = LocalFormes.current.principal,
        border = cadreCommande?.let { BorderStroke(n.bordure, if (actif) it else n.ligne) },
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = MaterialTheme.colorScheme.surface,
            contentColor = MaterialTheme.colorScheme.onSurface,
            disabledContentColor = if (estEink) MaterialTheme.colorScheme.onSurfaceVariant else Color.Unspecified,
        ),
    ) { Text(texte, style = texteBouton, textAlign = TextAlign.Center) }
}

/** Une action discrète (« Plus tard », « Passer »). */
@Composable
fun BoutonTexte(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    TextButton(onClick = onClick, enabled = actif, modifier = modifier.heightIn(min = 48.dp), contentPadding = REMPLISSAGE, shape = MaterialTheme.shapes.small) {
        Text(texte, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center)
    }
}
