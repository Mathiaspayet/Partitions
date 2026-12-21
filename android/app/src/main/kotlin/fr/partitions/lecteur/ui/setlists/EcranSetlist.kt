package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteSetlist

/**
 * Une setlist : ses éléments, son état hors ligne (« Prête hors ligne » ou « N problèmes »), lancer
 * la lecture, entrer en scène (§12.11).
 *
 * PROVISOIRE (socle) : le module « ui/setlists » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranSetlist(route: RouteSetlist, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.setlists_titre_setlist), navigateur = navigateur)
}
