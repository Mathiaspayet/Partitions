package fr.partitions.lecteur.premierlancement

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.composants.LienProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteBibliotheque

/**
 * Premier lancement (§12.11) : bienvenue, appairage, « Est-ce une liseuse ? », périmètre, « Ne pas
 * déranger », batterie, pédale, première synchronisation. À la fin : `premierLancementTermine = true`
 * dans les réglages, puis `navigateur.remplacerTout(RouteBibliotheque)`.
 *
 * PROVISOIRE (socle) : le module « premierlancement » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranPremierLancement(navigateur: Navigateur) {
    EcranProvisoire(
        titre = stringResource(R.string.premierlancement_titre),
        navigateur = navigateur,
        avecRetour = false,
        liens = listOf(
            LienProvisoire("Relier la tablette au NAS", RouteAppairage()),
            LienProvisoire("Voir la bibliothèque", RouteBibliotheque),
        ),
    )
}
