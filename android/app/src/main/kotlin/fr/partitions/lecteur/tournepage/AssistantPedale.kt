package fr.partitions.lecteur.tournepage

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Le récepteur de touches de l'appli, vu comme [RecepteurPedale] (toujours le cas dans l'appli). */
@Composable
internal fun recepteurPedale(): RecepteurPedale? = LocalConteneur.current.recepteurTouches as? RecepteurPedale

/** Le libellé d'une commande de lecture (pour l'essai de la pédale). */
fun libelleAction(action: ActionLecture): String = when (action) {
    ActionLecture.SUIVANTE -> ActionPedale.SUIVANTE.libelle
    ActionLecture.PRECEDENTE -> ActionPedale.PRECEDENTE.libelle
    ActionLecture.MORCEAU_SUIVANT -> ActionPedale.MORCEAU_SUIVANT.libelle
    ActionLecture.MORCEAU_PRECEDENT -> ActionPedale.MORCEAU_PRECEDENT.libelle
    ActionLecture.RETOUR -> ActionPedale.RETOUR.libelle
}

private val AUCUN_APPRENTISSAGE: StateFlow<EtatApprentissage?> = MutableStateFlow(null)

/**
 * Apprentissage de la pédale pas à pas (T2), PASSABLE : utilisé par le premier lancement (§12.11) et
 * par les réglages. Deux étapes (page suivante, page précédente), puis un bilan où l'on peut ajouter
 * une 3e ou 4e touche (morceau suivant, morceau précédent, retour de lien) et essayer la pédale.
 *
 * - `surTermine` : bouton « Terminer » du bilan ;
 * - `surPasser` : bouton « Plus tard », visible à chaque étape (null : pas de bouton) ;
 * - chaque touche apprise est enregistrée aussitôt (rien à valider) ; une même touche ne peut pas
 *   servir à deux actions de l'assistant.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AssistantPedale(
    surTermine: () -> Unit,
    modifier: Modifier = Modifier,
    surPasser: (() -> Unit)? = surTermine,
    texteTerminer: String = stringResource(R.string.tournepage_assistant_terminer),
) {
    val conteneur = LocalConteneur.current
    val recepteur = recepteurPedale()
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val apprentissage by (recepteur?.apprentissageEnCours ?: AUCUN_APPRENTISSAGE).collectAsStateWithLifecycle()
    // L'étape : SUIVANTE, PRECEDENTE, puis le bilan (null). Une action de plus se lance du bilan.
    var etape by rememberSaveable { mutableStateOf<ActionPedale?>(ActionPedale.SUIVANTE) }
    var enPlus by remember { mutableStateOf<ActionPedale?>(null) }
    val apprises = remember { mutableStateMapOf<ActionPedale, Int>() }
    val enAttente = etape ?: enPlus

    // L'action attendue est confiée au récepteur ; une touche déjà prise par une autre action de
    // l'assistant est refusée.
    LaunchedEffect(recepteur, enAttente) {
        val action = enAttente
        if (recepteur == null) return@LaunchedEffect
        if (action == null) {
            recepteur.arreterApprentissage()
        } else {
            recepteur.commencerApprentissage(action) { code -> apprises.any { (autre, c) -> autre != action && c == code } }
        }
    }
    DisposableEffect(recepteur) { onDispose { recepteur?.arreterApprentissage() } }

    // Une touche retenue : on passe à la suite.
    LaunchedEffect(apprentissage?.apprise) {
        val apprise = apprentissage?.apprise ?: return@LaunchedEffect
        apprises[apprise.action] = apprise.code
        when (etape) {
            ActionPedale.SUIVANTE -> etape = ActionPedale.PRECEDENTE
            ActionPedale.PRECEDENTE -> etape = null
            else -> enPlus = null
        }
    }

    Column(
        modifier.fillMaxWidth().widthIn(max = 720.dp).testTag("assistant-pedale"),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text(stringResource(R.string.tournepage_assistant_titre), style = MaterialTheme.typography.headlineSmall)
        // Rappel de ce qui est déjà appris pendant l'assistant.
        for ((action, code) in apprises.entries.sortedBy { it.key.ordinal }.map { it.key to it.value }) {
            Text(
                stringResource(R.string.tournepage_assistant_retenue, action.libelle, NomsTouches.nom(code)),
                style = MaterialTheme.typography.bodyLarge,
                color = LocalNuancier.current.succes,
                fontWeight = FontWeight.SemiBold,
            )
        }
        val action = enAttente
        if (action != null) {
            if (etape != null) {
                Text(
                    stringResource(R.string.tournepage_assistant_etape, if (action == ActionPedale.SUIVANTE) 1 else 2),
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(action.libelle, style = MaterialTheme.typography.titleLarge)
            Text(
                when (action) {
                    ActionPedale.SUIVANTE -> stringResource(R.string.tournepage_assistant_suivante)
                    ActionPedale.PRECEDENTE -> stringResource(R.string.tournepage_assistant_precedente)
                    else -> stringResource(R.string.tournepage_assistant_autre, action.libelle)
                },
                style = MaterialTheme.typography.bodyLarge,
            )
            val refusee = apprentissage?.refusee
            val autre = refusee?.let { code -> apprises.entries.firstOrNull { it.value == code && it.key != action }?.key }
            Text(
                if (refusee != null && autre != null) {
                    stringResource(R.string.tournepage_assistant_deja_prise, NomsTouches.nom(refusee), autre.libelle)
                } else {
                    stringResource(R.string.tournepage_assistant_attente)
                },
                style = MaterialTheme.typography.bodyLarge,
                color = if (refusee != null) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.testTag("assistant-attente"),
            )
            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                if (etape != null) {
                    BoutonSecondaire(stringResource(R.string.tournepage_assistant_passer_etape), {
                        etape = if (etape == ActionPedale.SUIVANTE) ActionPedale.PRECEDENTE else null
                    })
                    if (surPasser != null) BoutonTexte(stringResource(R.string.tournepage_assistant_plus_tard), surPasser)
                } else {
                    BoutonSecondaire(stringResource(R.string.tournepage_assistant_annuler), { enPlus = null })
                }
            }
            Text(stringResource(R.string.tournepage_assistant_aide), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            // Bilan.
            val suivantes = reglages.pedale.affectations.filterValues { it == ActionPedale.SUIVANTE }
            Text(
                stringResource(if (apprises.isEmpty() && suivantes.isEmpty()) R.string.tournepage_assistant_rien else R.string.tournepage_assistant_pret),
                style = MaterialTheme.typography.titleMedium,
            )
            Text(stringResource(R.string.tournepage_assistant_autres), style = MaterialTheme.typography.bodyLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (a in listOf(ActionPedale.MORCEAU_SUIVANT, ActionPedale.MORCEAU_PRECEDENT, ActionPedale.RETOUR)) {
                    BoutonSecondaire(a.libelle, { enPlus = a })
                }
            }
            EssaiPedale()
            BoutonPrincipal(texteTerminer, surTermine, Modifier.padding(top = 8.dp))
        }
    }
}

/**
 * Zone d'essai : tant qu'elle est affichée, elle écoute le bus comme le ferait le lecteur et affiche
 * l'action reçue (« Reçu : Page suivante »).
 */
@Composable
fun EssaiPedale(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    var recue by remember { mutableStateOf<CommandeLecture?>(null) }
    LaunchedEffect(conteneur) { conteneur.bus.commandes.collect { recue = it } }
    CarteReglages(stringResource(R.string.tournepage_essai_titre), modifier.testTag("essai-pedale")) {
        val c = recue
        Text(
            if (c == null) stringResource(R.string.tournepage_essai_attente) else stringResource(R.string.tournepage_essai_recu, libelleAction(c.action)),
            style = MaterialTheme.typography.bodyLarge,
            fontWeight = if (c != null) FontWeight.SemiBold else null,
        )
    }
}
