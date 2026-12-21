package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.EcranProvisoire
import fr.partitions.lecteur.ui.composants.LienProvisoire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteRecherche
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteReglages
import fr.partitions.lecteur.ui.navigation.RouteSetlists

/**
 * L'écran d'accueil : formations, favoris, récents, setlists à venir, partitions reçues (L1, L2).
 *
 * PROVISOIRE (socle) : le module « ui/bibliotheque » remplace ce corps par le vrai écran, dans ce fichier.
 */
@Composable
fun EcranBibliotheque(navigateur: Navigateur) {
    EcranProvisoire(
        titre = stringResource(R.string.bibliotheque_titre),
        navigateur = navigateur,
        avecRetour = false,
        liens = listOf(
            LienProvisoire("Setlists", RouteSetlists),
            LienProvisoire("Partitions reçues", RouteRecues),
            LienProvisoire("Rechercher", RouteRecherche),
            LienProvisoire("Synchronisation", RouteEtatSynchro),
            LienProvisoire("Réglages", RouteReglages),
            LienProvisoire("Aide", RouteAide),
        ),
    )
}
