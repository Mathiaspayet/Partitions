package fr.partitions.lecteur.ui.etat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.synchro.GardeFou
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.launch

/** Où en est le garde-fou dans l'écran. */
enum class EtapeGardeFou { BANDEAU, CONFIRMATION, EN_COURS }

/**
 * Le garde-fou des 50 % dans l'écran d'état de la synchro, branché sur la base de la tablette et sur
 * le moteur ([GardeFou]). Hors scène seulement.
 */
@Composable
fun BandeauGardeFouBranche(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val gardeFou = remember(conteneur) { GardeFou(conteneur) }
    val leve by remember(gardeFou) { gardeFou.leve() }.collectAsStateWithLifecycle(false)
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    BandeauGardeFou(leve = leve, enScene = enScene, confirmer = gardeFou::confirmer, modifier = modifier)
}

/**
 * Le bandeau du garde-fou (§6.3 étape 5) : [MoteurSynchro.TEXTE_GARDE_FOU] et le bouton « Retirer
 * quand même… ». La question est posée DANS l'écran (jamais une fenêtre surgissante) ; « Retirer »
 * appelle [confirmer] une seule fois, puis le résultat s'affiche en clair. Rien en scène.
 */
@Composable
fun BandeauGardeFou(
    leve: Boolean,
    enScene: Boolean,
    confirmer: suspend () -> BilanSynchro,
    modifier: Modifier = Modifier,
    etapeInitiale: EtapeGardeFou = EtapeGardeFou.BANDEAU,
) {
    if (enScene) return
    val portee = rememberCoroutineScope()
    var etape by remember { mutableStateOf(etapeInitiale) }
    var resultat by remember { mutableStateOf<Pair<String, TonBandeau>?>(null) }
    Column(modifier.fillMaxWidth()) {
        resultat?.let { (texte, ton) ->
            BandeauInfo(texte, ton = ton, action = "J'ai compris", surAction = { resultat = null }, modifier = Modifier.testTag("garde-fou:resultat"))
        }
        if (!leve) return@Column
        when (etape) {
            EtapeGardeFou.BANDEAU -> BandeauInfo(
                MoteurSynchro.TEXTE_GARDE_FOU,
                ton = TonBandeau.ATTENTION,
                action = "Retirer quand même…",
                surAction = { etape = EtapeGardeFou.CONFIRMATION },
                modifier = Modifier.testTag("garde-fou:bandeau"),
            )
            EtapeGardeFou.CONFIRMATION, EtapeGardeFou.EN_COURS -> QuestionGardeFou(
                enCours = etape == EtapeGardeFou.EN_COURS,
                surAnnuler = { etape = EtapeGardeFou.BANDEAU },
                surRetirer = {
                    if (etape == EtapeGardeFou.CONFIRMATION) {
                        etape = EtapeGardeFou.EN_COURS
                        portee.launch {
                            val bilan = try {
                                confirmer()
                            } catch (e: Exception) {
                                if (e is kotlinx.coroutines.CancellationException) throw e
                                BilanSynchro(IssueSynchro.ERREUR, message = "La tablette n'a pas pu terminer le retrait.")
                            }
                            resultat = GardeFou.message(bilan) to if (bilan.issue == IssueSynchro.TERMINEE) TonBandeau.SUCCES else TonBandeau.ATTENTION
                            etape = EtapeGardeFou.BANDEAU
                        }
                    }
                },
            )
        }
    }
}

/** La question, dans l'écran, avec ce qui va se passer et deux boutons. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun QuestionGardeFou(enCours: Boolean, surAnnuler: () -> Unit, surRetirer: () -> Unit) {
    val n = LocalNuancier.current
    Surface(color = n.attentionFond, contentColor = MaterialTheme.colorScheme.onSurface, modifier = Modifier.fillMaxWidth().testTag("garde-fou:question")) {
        Column {
            Column(Modifier.padding(16.dp).widthIn(max = 720.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Retirer de la tablette ce qui n'est plus sur le NAS ?",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    "Faites-le seulement si ces partitions ont vraiment été supprimées de la bibliothèque sur le site. " +
                        "Les changements pas encore envoyés partent d'abord au NAS et ne sont jamais retirés.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                if (enCours) Text("Retrait en cours…", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.testTag("garde-fou:en-cours"))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    BoutonPrincipal("Retirer de la tablette", surRetirer, actif = !enCours, modifier = Modifier.testTag("garde-fou:retirer"))
                    BoutonSecondaire("Annuler", surAnnuler, actif = !enCours, modifier = Modifier.testTag("garde-fou:annuler"))
                }
            }
            HorizontalDivider(thickness = n.bordure, color = if (estEink) MaterialTheme.colorScheme.outline else n.ligne)
        }
    }
}
