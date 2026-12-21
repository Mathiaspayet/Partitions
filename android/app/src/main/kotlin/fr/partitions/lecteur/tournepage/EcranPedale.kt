package fr.partitions.lecteur.tournepage

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Réglages du tourne-page (T1 à T5) : apprendre la pédale, zones tactiles, geste de tête, minuté.
 *
 * PROVISOIRE (socle) : le module « tournepage » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranPedale(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.tournepage_titre), navigateur = navigateur)
}
