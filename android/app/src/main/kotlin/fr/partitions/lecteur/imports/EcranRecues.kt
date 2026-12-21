package fr.partitions.lecteur.imports

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * Les partitions reçues sur la tablette, pas encore rangées (§12.11) : importer des fichiers, scanner,
 * lire, supprimer. Les partages reçus attendent dans conteneur.partages.
 *
 * PROVISOIRE (socle) : le module « imports » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranRecues(navigateur: Navigateur) {
    EcranProvisoire(titre = stringResource(R.string.imports_titre), navigateur = navigateur)
}
