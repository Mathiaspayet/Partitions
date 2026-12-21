package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.navigation.Navigateur

/**
 * La rubrique « Affichage » en écran à part (route `RouteReglagesAffichage`, utile depuis le lecteur) :
 * profil d'écran (classique ou liseuse), thème de lecture, mode de page, nettoyage e-ink.
 */
@Composable
fun EcranReglagesAffichage(navigateur: Navigateur) {
    val titre = stringResource(R.string.reglages_titre_affichage)
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        ContenuAffichage()
    }
}
