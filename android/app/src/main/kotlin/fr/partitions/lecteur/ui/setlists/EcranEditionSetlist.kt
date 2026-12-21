package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist

/**
 * Créer ou modifier une setlist hors ligne (§12.11), par conteneur.ecritures.
 *
 * PROVISOIRE (socle) : le module « ui/setlists » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranEditionSetlist(route: RouteEditionSetlist, navigateur: Navigateur) {
    val titre = if (route.setlist == null) R.string.setlists_titre_nouvelle else R.string.setlists_titre_modifier
    EcranProvisoire(titre = stringResource(titre), navigateur = navigateur)
}
