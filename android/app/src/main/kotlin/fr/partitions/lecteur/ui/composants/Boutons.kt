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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

private val REMPLISSAGE = PaddingValues(horizontal = 20.dp, vertical = 12.dp)

/** L'action principale d'un écran (une seule par écran). */
@Composable
fun BoutonPrincipal(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    Button(
        onClick = onClick,
        enabled = actif,
        modifier = modifier.heightIn(min = 48.dp),
        contentPadding = REMPLISSAGE,
        shape = MaterialTheme.shapes.small,
        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp),
        border = if (estEink) BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline) else null,
    ) { Text(texte, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center) }
}

/** Une action secondaire, encadrée. */
@Composable
fun BoutonSecondaire(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    OutlinedButton(
        onClick = onClick,
        enabled = actif,
        modifier = modifier.heightIn(min = 48.dp),
        contentPadding = REMPLISSAGE,
        shape = MaterialTheme.shapes.small,
        border = BorderStroke(LocalNuancier.current.bordure, if (actif) MaterialTheme.colorScheme.outline else LocalNuancier.current.ligne),
        // Texte à l'encre de l'accent (noir en e-ink) : le gris par défaut de Material est trop pâle.
        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.primary),
    ) { Text(texte, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center) }
}

/** Une action discrète (« Plus tard », « Passer »). */
@Composable
fun BoutonTexte(texte: String, onClick: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    TextButton(onClick = onClick, enabled = actif, modifier = modifier.heightIn(min = 48.dp), contentPadding = REMPLISSAGE) {
        Text(texte, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center)
    }
}
