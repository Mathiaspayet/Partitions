package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.navigation.Navigateur

/** Un bouton vers un autre écran, sur un écran provisoire. */
data class LienProvisoire(val texte: String, val route: Any)

/**
 * L'écran d'attente d'un module pas encore écrit : son titre, « Bientôt disponible », et des liens
 * vers les autres écrans pour que l'appli reste navigable. Chaque module remplace son écran
 * provisoire par le vrai (dans son propre fichier).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun EcranProvisoire(
    titre: String,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
    avecRetour: Boolean = true,
    explication: String = "Cet écran arrive avec une prochaine version de l'appli. " +
        "Vos partitions et vos annotations restent gardées sur la tablette.",
    liens: List<LienProvisoire> = emptyList(),
) {
    EcranAvecBarre(titre = titre, retour = if (avecRetour) navigateur::retour else null, modifier = modifier.testTag("ecran:$titre")) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(32.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Bientôt disponible", style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
            Text(
                explication,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
                modifier = Modifier.widthIn(max = 560.dp),
            )
            if (liens.isNotEmpty()) {
                FlowRow(
                    modifier = Modifier.widthIn(max = 640.dp).padding(top = 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    for (lien in liens) BoutonSecondaire(lien.texte, { navigateur.aller(lien.route) })
                }
            }
        }
    }
}
