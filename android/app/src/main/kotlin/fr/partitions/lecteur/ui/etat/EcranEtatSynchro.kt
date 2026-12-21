package fr.partitions.lecteur.ui.etat

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * L'état de la synchronisation : dernière synchro, en attente, rejets, fichiers manquants, bouton
 * « Synchroniser maintenant ».
 *
 * PROVISOIRE (socle) : le module « ui/etat » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranEtatSynchro(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.etat_titre), navigateur = navigateur)
}
