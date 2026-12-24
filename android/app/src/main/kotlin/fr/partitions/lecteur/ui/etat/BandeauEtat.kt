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
import fr.partitions.lecteur.ui.composants.instantDuJour
import fr.partitions.noyau.synchro.EtatSynchro
import kotlinx.coroutines.withContext
import java.time.Duration

/** L'état de la synchro et la présence du jeton, lus l'un après l'autre et montrés ensemble. */
private data class EtatEtJeton(val etat: EtatSynchro, val jeton: Boolean)

/**
 * Rassemble ce que le bandeau et l'écran d'état doivent savoir (des Flow de la base et de la synchro).
 * Null : tout n'est pas encore lu (quelques ms). Rien ne s'affiche alors : sans cela, une tablette dont
 * le jeton est perdu dirait d'abord « pas encore reliée », et le bandeau arriverait après le reste.
 */
@Composable
fun situationSynchro(conteneur: Conteneur): SituationSynchro? {
    val etat by remember { conteneur.bibliotheque.etatSynchro() }.collectAsStateWithLifecycle(null)
    val dernier by conteneur.declencheursSynchro.orchestrateur.dernier.collectAsStateWithLifecycle()
    val rejets by remember { conteneur.bibliotheque.rejets() }.collectAsStateWithLifecycle(null)
    val depuis = instantDuJour().minus(Duration.ofHours(24))
    val anciennes by remember(depuis) { conteneur.bibliotheque.annotationsEnAttenteDepuis(depuis) }.collectAsStateWithLifecycle(null)
    val place by remember { conteneur.reglages.fluxModule(OrchestrateurSynchro.CLE_PLACE_MANQUANTE, "") }.collectAsStateWithLifecycle(null)
    val relie by produceState<EtatEtJeton?>(null, etat) {
        etat?.let { e -> value = EtatEtJeton(e, withContext(conteneur.io) { conteneur.coffre.jeton() != null }) }
    }
    return SituationSynchro(
        etat = relie?.etat ?: return null,
        jetonPresent = relie?.jeton ?: return null,
        dernier = dernier,
        rejetsNonVus = (rejets ?: return null).count { it.ecarteLe == null },
        annotationsAnciennes = anciennes ?: return null,
        placeManquante = (place ?: return null).toLongOrNull(),
    )
}

/**
 * Le bandeau discret d'état de la synchro, en haut de la bibliothèque (« Tablette déconnectée du NAS :
 * reliez-la de nouveau », « 3 modifications refusées »…). Jamais en scène. Rien quand tout va bien.
 * `annotationsEtNas = false` : la page affiche déjà ses propres bandeaux « annotations pas encore
 * envoyées » et « NAS éteint » (bibliothèque) ; ce bandeau ne les répète pas. `situation` : déjà lue par
 * la page, qui l'a attendue pour s'afficher d'un coup (§12.9).
 */
@Composable
fun BandeauEtat(
    modifier: Modifier = Modifier,
    annotationsEtNas: Boolean = true,
    situation: SituationSynchro? = situationSynchro(LocalConteneur.current),
) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    if (enScene) return
    val message = situation?.let { MessagesEtat.principal(it, annotationsEtNas) } ?: return
    BandeauInfo(
        texte = message.texte,
        ton = message.ton,
        action = message.action,
        surAction = { message.route?.let { conteneur.navigationDemandee.value = it } },
        modifier = modifier.testTag("bandeau:etat"),
    )
}
