package fr.partitions.lecteur.ui.oeuvre

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteOeuvre

/**
 * La fiche d'une œuvre : ma partie, les autres parties, choisir « ma partie » ou tacet, favori.
 *
 * PROVISOIRE (socle) : le module « ui/oeuvre » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranOeuvre(route: RouteOeuvre, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.oeuvre_titre), navigateur = navigateur)
}
