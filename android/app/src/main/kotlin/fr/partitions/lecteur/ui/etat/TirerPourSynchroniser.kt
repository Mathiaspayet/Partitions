package fr.partitions.lecteur.ui.etat

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.rememberScrollableState
import androidx.compose.foundation.gestures.scrollable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshState
import androidx.compose.material3.pulltorefresh.pullToRefresh
import androidx.compose.material3.pulltorefresh.rememberPullToRefreshState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.synchro.EtapeSynchro
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.Progression
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.launch

/** Le repère reste au moins ce temps : on voit que le geste a été compris, même si tout était à jour. */
private const val DUREE_MIN_MS = 700L

/**
 * Tirer l'écran vers le bas lance une synchronisation (§12.3), comme on relève une boîte mail. Posé
 * autour du contenu des écrans de la bibliothèque (sous la barre du haut).
 *
 * - Rien en mode scène ni avant que la tablette soit reliée : le geste ne fait alors rien du tout.
 * - Le geste marche aussi sur un écran vide ou une liste trop courte pour défiler.
 * - Le repère s'efface dès que les fiches et les setlists sont là : le téléchargement des partitions peut
 *   durer des minutes, il continue tout seul et un message le dit.
 * - Sur liseuse, le repère est un texte fixe : aucune animation (§12.9).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TirerPourSynchroniser(modifier: Modifier = Modifier, contenu: @Composable () -> Unit) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val portee = rememberCoroutineScope()
    val etat = rememberPullToRefreshState()
    var enCours by remember { mutableStateOf(false) }
    val actif = !enScene && !reglages.modeScene && reglages.premierLancementTermine && reglages.appareilUuid != null
    Box(
        modifier
            .testTag("tirer")
            .pullToRefresh(isRefreshing = enCours, state = etat, enabled = actif) {
                if (!enCours) {
                    enCours = true
                    portee.launch {
                        try {
                            synchroniserParGeste(conteneur)
                        } finally {
                            enCours = false
                        }
                    }
                }
            }
            // Ne défile pas lui-même : il transmet le geste au repère quand le contenu ne défile pas.
            .scrollable(rememberScrollableState { 0f }, Orientation.Vertical, enabled = actif),
    ) {
        contenu()
        if (actif) Repere(etat, enCours, Modifier.align(Alignment.TopCenter))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Repere(etat: PullToRefreshState, enCours: Boolean, modifier: Modifier) {
    if (estEink) {
        // Deux textes fixes seulement : un seul rafraîchissement de l'écran à chaque changement.
        val assezTire by remember(etat) { derivedStateOf { etat.distanceFraction >= 1f } }
        if (!enCours && !assezTire) return
        Surface(
            modifier = modifier.padding(top = 8.dp).testTag("tirer:repere"),
            shape = LocalFormes.current.menu,
            border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
        ) {
            Text(
                stringResource(if (enCours) R.string.tirer_en_cours else R.string.tirer_relacher),
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 12.dp),
            )
        }
    } else {
        val visible by remember(etat) { derivedStateOf { etat.distanceFraction > 0f } }
        if (enCours || visible) {
            PullToRefreshDefaults.Indicator(state = etat, isRefreshing = enCours, modifier = modifier.testTag("tirer:repere"))
        }
    }
}

/**
 * La synchronisation demandée par le geste. Elle tourne sur la portée de l'appli : changer d'écran ne
 * l'arrête pas. Rend la main à la fin, ou dès que les partitions commencent à se télécharger.
 */
private suspend fun synchroniserParGeste(conteneur: Conteneur) {
    val declencheurs = conteneur.declencheursSynchro
    val progression = declencheurs.orchestrateur.progression
    val synchro = conteneur.portee.async { declencheurs.synchroniserMaintenant() }
    delay(DUREE_MIN_MS)
    // Une synchro automatique tournait déjà : c'est elle qu'on attend.
    val fin = flow<Progression?> {
        if (synchro.await().issue == IssueSynchro.DEJA_EN_COURS) progression.first { !it.enCours }
        emit(null)
    }
    val fichiers = flow<Progression?> { emit(progression.first { it.etape == EtapeSynchro.FICHIERS && it.total > it.faits }) }
    val telechargement = merge(fin, fichiers).first()
    val message = if (telechargement != null) {
        conteneur.contexte.getString(R.string.tirer_telechargement, Formats.nombre((telechargement.total - telechargement.faits).toInt(), "partition"))
    } else {
        // Tout va bien : rien à dire. Sinon, ce qui s'est passé et ce qu'on peut faire.
        synchro.await().message
    }
    if (message != null) conteneur.gardien.signaler(Signalement(message))
}
