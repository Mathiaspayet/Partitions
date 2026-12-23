package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.ui.bibliotheque.ServiceSynchroBibliotheque
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * Ce que la bibliothèque demande à la synchro (§12.11, interface `ServiceSynchroBibliotheque`),
 * branché par [DeclencheursSynchro.demarrer] avant le premier écran.
 *
 * - [nasInjoignable] : vrai quand la dernière synchro n'a pas joint le NAS (état normal le soir) ;
 * - [toutTelecharger] : une synchro tout de suite, avec les PDF de la setlist en tête des
 *   téléchargements. Rien en scène, rien avant la fin du premier lancement, rien si une synchro tourne
 *   déjà (elle téléchargera de toute façon ce qui manque). Demandé par la personne : ces PDF-là viennent
 *   aussi en données mobiles, même si elle a coupé les autres téléchargements en 4G (§12.4).
 */
class SynchroBibliotheque(
    private val conteneur: Conteneur,
    private val declencheurs: DeclencheursSynchro,
) : ServiceSynchroBibliotheque {
    override val nasInjoignable: Flow<Boolean> = declencheurs.orchestrateur.dernier
        .map { it?.issue == IssueSynchro.NAS_INJOIGNABLE }
        .distinctUntilChanged()

    override fun toutTelecharger(setlist: String): Boolean {
        // Vérifications rapides, sans lecture de la base (appelé depuis un clic, sur le fil principal).
        val reglages = conteneur.reglagesActuels.value
        val possible = reglages.premierLancementTermine && reglages.appareilUuid != null &&
            !reglages.modeScene && !conteneur.etatScene.enScene && !declencheurs.orchestrateur.occupee
        if (!possible) return false
        conteneur.portee.launch {
            if (declencheurs.permise()) declencheurs.orchestrateur.synchroniser(setlistPrioritaire = setlist)
        }
        return true
    }
}
