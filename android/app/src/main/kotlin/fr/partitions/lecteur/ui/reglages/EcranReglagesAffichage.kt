package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Profil d'écran (classique ou liseuse), thème de lecture, mode de page, stylet seulement, nettoyage e-ink.
 *
 * PROVISOIRE (socle) : le module « ui/reglages » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranReglagesAffichage(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.reglages_titre_affichage), navigateur = navigateur)
}
