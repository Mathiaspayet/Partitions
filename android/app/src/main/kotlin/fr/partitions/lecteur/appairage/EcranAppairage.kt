package fr.partitions.lecteur.appairage

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage

/**
 * Appairage (§6.6, §12.11) : adresse du NAS et code, ou QR code ; `route.lien` pré-remplit l'écran
 * quand on arrive par un lien `partitions://appairer?…`.
 *
 * PROVISOIRE (socle) : le module « appairage » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranAppairage(route: RouteAppairage, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.appairage_titre), navigateur = navigateur)
}
