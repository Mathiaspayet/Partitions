package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.composants.LienProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RoutePedale
import fr.partitions.lecteur.ui.navigation.RouteReglagesAffichage
import fr.partitions.lecteur.ui.navigation.RouteReglagesPerimetre
import fr.partitions.lecteur.ui.navigation.RouteReglagesScene

/**
 * Les réglages de la tablette (§12.4) : chaque étape du premier lancement s'y retrouve.
 *
 * PROVISOIRE (socle) : le module « ui/reglages » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranReglages(navigateur: Navigateur) {
    EcranProvisoire(
        titre = stringResource(R.string.reglages_titre),
        navigateur = navigateur,
        liens = listOf(
            LienProvisoire("Affichage", RouteReglagesAffichage),
            LienProvisoire("Pédale et tourne-page", RoutePedale),
            LienProvisoire("Mode scène", RouteReglagesScene),
            LienProvisoire("Partitions gardées", RouteReglagesPerimetre),
            LienProvisoire("Relier au NAS", RouteAppairage()),
            LienProvisoire("Mise à jour", RouteMiseAJour),
            LienProvisoire("Aide", RouteAide),
        ),
    )
}
