package fr.partitions.lecteur.aide

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.ui.composants.IconeAide
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteSujetAide

/**
 * Le petit bouton « ? » discret, à poser dans la barre du haut d'un écran : il ouvre l'aide sur le
 * sujet donné (nom du fichier d'aide sans « .md », par exemple « pedale »), ou la liste des sujets.
 * Utilisable par tous les modules (jamais dans le lecteur en scène).
 */
@Composable
fun BoutonAide(navigateur: Navigateur, sujet: String? = null, modifier: Modifier = Modifier) {
    IconeAide({ navigateur.aller(if (sujet != null) RouteSujetAide(sujet) else RouteAide) }, modifier)
}
