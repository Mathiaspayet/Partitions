package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Recherche dans les données locales (titre, compositeur…), sans réseau.
 *
 * PROVISOIRE (socle) : le module « ui/bibliotheque » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranRecherche(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.bibliotheque_titre_recherche), navigateur = navigateur)
}
