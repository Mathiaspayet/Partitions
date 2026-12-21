package fr.partitions.lecteur.ui.etat

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.synchro.OrchestrateurSynchro
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.noyau.synchro.EtatSynchro
import kotlinx.coroutines.withContext
import java.time.Duration

/** Rassemble ce que le bandeau et l'écran d'état doivent savoir (des Flow de la base et de la synchro). */
@Composable
fun situationSynchro(conteneur: Conteneur): SituationSynchro {
    val etat by remember { conteneur.bibliotheque.etatSynchro() }.collectAsStateWithLifecycle(EtatSynchro())
    val dernier by conteneur.declencheursSynchro.orchestrateur.dernier.collectAsStateWithLifecycle()
    val rejets by remember { conteneur.bibliotheque.rejets() }.collectAsStateWithLifecycle(emptyList())
    val depuis = remember { conteneur.horloges.maintenant().minus(Duration.ofHours(24)) }
    val anciennes by remember { conteneur.bibliotheque.annotationsEnAttenteDepuis(depuis) }.collectAsStateWithLifecycle(0)
    val place by remember { conteneur.reglages.fluxModule(OrchestrateurSynchro.CLE_PLACE_MANQUANTE, "") }.collectAsStateWithLifecycle("")
    val jeton by produceState(true, etat) { value = withContext(conteneur.io) { conteneur.coffre.jeton() != null } }
    return SituationSynchro(
        etat = etat,
        jetonPresent = jeton,
        dernier = dernier,
        rejetsNonVus = rejets.count { it.ecarteLe == null },
        annotationsAnciennes = anciennes,
        placeManquante = place.toLongOrNull(),
    )
}

/**
 * Le bandeau discret d'état de la synchro, en haut de la bibliothèque (« Tablette déconnectée du NAS :
 * la ré-appairer », « 3 modifications refusées »…). Jamais en scène. Rien quand tout va bien.
 * `annotationsEtNas = false` : la page affiche déjà ses propres bandeaux « annotations pas encore
 * envoyées » et « NAS éteint » (bibliothèque) ; ce bandeau ne les répète pas.
 */
@Composable
fun BandeauEtat(modifier: Modifier = Modifier, annotationsEtNas: Boolean = true) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    if (enScene) return
    val message = MessagesEtat.principal(situationSynchro(conteneur), annotationsEtNas) ?: return
    BandeauInfo(
        texte = message.texte,
        ton = message.ton,
        action = message.action,
        surAction = { message.route?.let { conteneur.navigationDemandee.value = it } },
        modifier = modifier.testTag("bandeau:etat"),
    )
}
