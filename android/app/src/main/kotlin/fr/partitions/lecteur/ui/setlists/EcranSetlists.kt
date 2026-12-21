package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.composants.LienProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist

/**
 * Les setlists, à venir d'abord (L3).
 *
 * PROVISOIRE (socle) : le module « ui/setlists » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranSetlists(navigateur: Navigateur) {
    EcranProvisoire(
        titre = stringResource(R.string.setlists_titre),
        navigateur = navigateur,
        liens = listOf(LienProvisoire("Nouvelle setlist", RouteEditionSetlist())),
    )
}
