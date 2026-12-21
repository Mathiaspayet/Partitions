package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteFormation

/**
 * Les œuvres du répertoire d'une formation, avec « ma partie » de cette formation.
 *
 * PROVISOIRE (socle) : le module « ui/bibliotheque » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranFormation(route: RouteFormation, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.bibliotheque_titre_formation), navigateur = navigateur)
}
