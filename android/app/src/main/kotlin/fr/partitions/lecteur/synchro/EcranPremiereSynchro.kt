package fr.partitions.lecteur.synchro

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Première synchronisation, avec sa progression (§12.11).
 *
 * PROVISOIRE (socle) : le module « synchro » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranPremiereSynchro(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.synchro_titre_premiere), navigateur = navigateur)
}
