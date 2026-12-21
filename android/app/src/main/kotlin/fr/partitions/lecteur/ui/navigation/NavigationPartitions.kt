package fr.partitions.lecteur.ui.navigation

import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.aide.EcranAide
import fr.partitions.lecteur.aide.EcranSujetAide
import fr.partitions.lecteur.appairage.EcranAppairage
import fr.partitions.lecteur.imports.EcranRecues
import fr.partitions.lecteur.lecture.EcranLecture
import fr.partitions.lecteur.maj.EcranMiseAJour
import fr.partitions.lecteur.premierlancement.EcranPremierLancement
import fr.partitions.lecteur.scene.EcranReglagesScene
import fr.partitions.lecteur.synchro.EcranPremiereSynchro
import fr.partitions.lecteur.tournepage.EcranPedale
import fr.partitions.lecteur.ui.bibliotheque.EcranBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.EcranFormation
import fr.partitions.lecteur.ui.bibliotheque.EcranRecherche
import fr.partitions.lecteur.ui.etat.EcranEtatSynchro
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.reglages.EcranReglages
import fr.partitions.lecteur.ui.reglages.EcranReglagesAffichage
import fr.partitions.lecteur.ui.reglages.EcranReglagesPerimetre
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.lecteur.ui.theme.estEink

/** Fondu court entre deux écrans sur tablette classique ; rien du tout en e-ink (§12.9). */
private const val FONDU_MS = 150

/**
 * Tous les écrans de l'appli. Ajouter un écran : une route dans Routes.kt, une ligne ici, l'écran
 * dans le paquet de son module.
 *
 * `depart` : la première route (RoutePremierLancement tant que le premier lancement n'est pas fini).
 */
@Composable
fun NavigationPartitions(
    depart: Any,
    modifier: Modifier = Modifier,
    controleur: NavHostController = rememberNavController(),
) {
    val navigateur = remember(controleur) { NavigateurCompose(controleur) }
    val sansAnimation = estEink
    val conteneur = LocalConteneur.current

    // Écran demandé de l'extérieur (lien d'appairage, fichiers partagés vers l'appli).
    LaunchedEffect(conteneur, navigateur) {
        conteneur.navigationDemandee.collect { route ->
            if (route != null) {
                navigateur.aller(route)
                conteneur.navigationDemandee.value = null
            }
        }
    }

    NavHost(
        navController = controleur,
        startDestination = depart,
        modifier = modifier,
        enterTransition = { if (sansAnimation) EnterTransition.None else fadeIn(tween(FONDU_MS)) },
        exitTransition = { if (sansAnimation) ExitTransition.None else fadeOut(tween(FONDU_MS)) },
        popEnterTransition = { if (sansAnimation) EnterTransition.None else fadeIn(tween(FONDU_MS)) },
        popExitTransition = { if (sansAnimation) ExitTransition.None else fadeOut(tween(FONDU_MS)) },
    ) {
        composable<RoutePremierLancement> { EcranPremierLancement(navigateur) }
        composable<RouteAppairage> { EcranAppairage(it.toRoute(), navigateur) }
        composable<RoutePremiereSynchro> { EcranPremiereSynchro(navigateur) }
        composable<RouteBibliotheque> { EcranBibliotheque(navigateur) }
        composable<RouteFormation> { EcranFormation(it.toRoute(), navigateur) }
        composable<RouteRecherche> { EcranRecherche(navigateur) }
        composable<RouteOeuvre> { EcranOeuvre(it.toRoute(), navigateur) }
        composable<RouteSetlists> { EcranSetlists(navigateur) }
        composable<RouteSetlist> { EcranSetlist(it.toRoute(), navigateur) }
        composable<RouteEditionSetlist> { EcranEditionSetlist(it.toRoute(), navigateur) }
        composable<RouteLecture> { EcranLecture(it.toRoute(), navigateur) }
        composable<RouteRecues> { EcranRecues(navigateur) }
        composable<RoutePedale> { EcranPedale(navigateur) }
        composable<RouteReglagesScene> { EcranReglagesScene(navigateur) }
        composable<RouteReglages> { EcranReglages(navigateur) }
        composable<RouteReglagesAffichage> { EcranReglagesAffichage(navigateur) }
        composable<RouteReglagesPerimetre> { EcranReglagesPerimetre(navigateur) }
        composable<RouteEtatSynchro> { EcranEtatSynchro(navigateur) }
        composable<RouteMiseAJour> { EcranMiseAJour(navigateur) }
        composable<RouteAide> { EcranAide(navigateur) }
        composable<RouteSujetAide> { EcranSujetAide(it.toRoute(), navigateur) }
    }
}
