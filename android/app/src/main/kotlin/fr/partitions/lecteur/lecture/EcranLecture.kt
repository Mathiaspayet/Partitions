package fr.partitions.lecteur.lecture

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture

/**
 * Le lecteur (L4 à L11, §12.5, §12.6) : rendu par conteneur.moteurPdf, navigation du noyau, commandes
 * de conteneur.bus, calque `CalqueAnnotations(PageAffichee)` par-dessus chaque page.
 *
 * PROVISOIRE (socle) : le module « lecture » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranLecture(route: RouteLecture, navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.lecture_titre), navigateur = navigateur)
}
