package fr.partitions.lecteur.aide

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteSujetAide

/**
 * L'aide intégrée : les fichiers Markdown du dossier `assets/aide` (copiés depuis aide/ du dépôt à la construction).
 *
 * PROVISOIRE (socle) : le module « aide » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranAide(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.aide_titre), navigateur = navigateur)
}

/** Un sujet d'aide (`route.sujet` = nom du fichier sans « .md »). */
@Composable
fun EcranSujetAide(route: RouteSujetAide, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.aide_titre), navigateur = navigateur)
}
