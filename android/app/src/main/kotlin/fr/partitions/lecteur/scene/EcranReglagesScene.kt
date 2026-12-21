package fr.partitions.lecteur.scene

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Réglages du mode scène (§12.10) : « Ne pas déranger », épinglage d'écran, pédale seulement.
 *
 * PROVISOIRE (socle) : le module « scene » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranReglagesScene(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.scene_titre_reglages), navigateur = navigateur)
}
