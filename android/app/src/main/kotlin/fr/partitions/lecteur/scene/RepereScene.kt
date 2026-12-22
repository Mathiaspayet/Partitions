package fr.partitions.lecteur.scene

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Le repère « Mode scène » hors du lecteur (bibliothèque, setlists, setlist) : on peut s'y retrouver en
 * pleine scène (relance de l'appli dans les 6 h, « Revenir » depuis une partie illisible). Il dit que
 * la scène continue (ni synchronisation ni message) et porte la même sortie que le lecteur : l'icône
 * « Quitter la scène », à maintenir 2 secondes (§12.10). Rien hors scène.
 *
 * Avec un `navigateur`, et si une place lue en scène a été gardée ([ControleurScene.place]) : le
 * bouton « Reprendre : Concert de Noël – 3/5 Carmen, p. 2 » rouvre le lecteur au même endroit. Le
 * lecteur ne se rouvre jamais tout seul au lancement : une page qui ferait planter l'appli la ferait
 * replanter à chaque fois, en plein concert. Le bouton arrive avec le repère, d'un coup, et l'écran
 * place le repère hors de ce qui attend la base (§12.9) : ils servent tout de suite.
 */
@Composable
fun RepereScene(navigateur: Navigateur? = null, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    // Pas encore relue (jamais dans l'appli, qui la relit au lancement) : rien, plutôt qu'un repère qui
    // grandirait ensuite et pousserait l'écran sous le doigt.
    val gardee = conteneur.scene.place.collectAsStateWithLifecycle().value
    if (!enScene || gardee == null) return
    val n = LocalNuancier.current
    Surface(color = n.accentFond, contentColor = MaterialTheme.colorScheme.onSurface, modifier = modifier.fillMaxWidth().testTag("repere-scene")) {
        Column {
            Row(
                Modifier.padding(start = 8.dp, end = 16.dp, top = 4.dp, bottom = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                BoutonQuitterScene()
                Column(Modifier.weight(1f).padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(stringResource(R.string.scene_repere_titre), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                    Text(stringResource(R.string.scene_repere_explication), style = MaterialTheme.typography.bodyMedium)
                    val p = gardee.place
                    if (navigateur != null && p != null) {
                        BoutonPrincipal(
                            stringResource(R.string.scene_reprendre, p.description()),
                            { navigateur.aller(p.route()) },
                            modifier = Modifier.padding(top = 6.dp).testTag("reprendre-scene"),
                        )
                    }
                }
            }
            HorizontalDivider(thickness = n.bordure, color = if (estEink) MaterialTheme.colorScheme.outline else n.ligne)
        }
    }
}
