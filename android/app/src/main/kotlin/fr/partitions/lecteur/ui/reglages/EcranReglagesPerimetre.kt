package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Ce que la tablette garde hors ligne (§7.3), avec estimation de taille et place libre.
 *
 * PROVISOIRE (socle) : le module « ui/reglages » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranReglagesPerimetre(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.reglages_titre_perimetre), navigateur = navigateur)
}
