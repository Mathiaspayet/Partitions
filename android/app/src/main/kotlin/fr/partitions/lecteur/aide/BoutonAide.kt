package fr.partitions.lecteur.aide

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.theme.LocalNuancier

/**
 * Le petit bouton « ? » discret, à poser dans la barre du haut d'un écran : il ouvre l'aide sur le
 * sujet donné (nom du fichier d'aide sans « .md », par exemple « pedale »), ou la liste des sujets.
 * Utilisable par tous les modules (jamais dans le lecteur en scène).
 */
@Composable
fun BoutonAide(navigateur: Navigateur, sujet: String? = null, modifier: Modifier = Modifier) {
    val couleur = MaterialTheme.colorScheme.primary
    IconButton(
        onClick = { navigateur.aller(if (sujet != null) RouteSujetAide(sujet) else RouteAide) },
        modifier = modifier.semantics { contentDescription = "Aide" },
    ) {
        Box(
            Modifier.size(30.dp).border(LocalNuancier.current.bordure.coerceAtLeast(1.5.dp), couleur, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Text("?", color = couleur, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        }
    }
}
