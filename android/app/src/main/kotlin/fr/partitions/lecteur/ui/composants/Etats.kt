package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Un écran « vide » qui explique et propose quoi faire (« Aucune setlist pour l'instant » +
 * « Créer une setlist »). Jamais un écran blanc sans explication.
 */
@Composable
fun EcranVide(
    titre: String,
    message: String,
    modifier: Modifier = Modifier,
    action: String? = null,
    surAction: () -> Unit = {},
    actionSecondaire: String? = null,
    surActionSecondaire: () -> Unit = {},
) {
    // Sur un téléphone couché, le bouton « quoi faire » serait sous le bord : l'écran vide défile.
    val defile = if (ecranBas || ecranEtroit) Modifier.verticalScroll(rememberScrollState()) else Modifier
    Column(
        modifier.fillMaxSize().then(defile).margeBasse().padding(if (ecranBas) 16.dp else 32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            Modifier.widthIn(max = 520.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(titre, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
            Text(
                message,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            if (action != null) BoutonPrincipal(action, surAction, Modifier.padding(top = 12.dp))
            if (actionSecondaire != null) BoutonTexte(actionSecondaire, surActionSecondaire)
        }
    }
}

/**
 * « Chargement… » : une roue sur tablette classique, un texte fixe en e-ink (pas d'animation).
 */
@Composable
fun Chargement(modifier: Modifier = Modifier, texte: String = "Chargement…") {
    Column(
        modifier.fillMaxSize().margeBasse().padding(32.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (!estEink) CircularProgressIndicator()
        Text(texte, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
