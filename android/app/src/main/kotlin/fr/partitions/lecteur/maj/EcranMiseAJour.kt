package fr.partitions.lecteur.maj

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Mise à jour de l'appli (§12.11) : version disponible, envoi de la file d'abord, installation.
 *
 * PROVISOIRE (socle) : le module « maj » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranMiseAJour(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.maj_titre), navigateur = navigateur)
}
