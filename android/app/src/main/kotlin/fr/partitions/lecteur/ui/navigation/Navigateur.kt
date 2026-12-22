package fr.partitions.lecteur.ui.navigation

import androidx.navigation.NavHostController

/** Ce qu'un écran peut demander à la navigation (sans connaître le NavController). */
interface Navigateur {
    /** Ouvre un écran (une route de Routes.kt). */
    fun aller(route: Any)

    /** Revient à l'écran précédent (rien s'il n'y en a pas). */
    fun retour()

    /** Ouvre un écran en oubliant tous les précédents (fin du premier lancement, ré-appairage…). */
    fun remplacerTout(route: Any)
}

/** Le Navigateur de l'appli, branché sur Navigation Compose. */
class NavigateurCompose(private val controleur: NavHostController) : Navigateur {
    override fun aller(route: Any) = controleur.navigate(route) { launchSingleTop = true }

    override fun retour() {
        controleur.popBackStack()
    }

    override fun remplacerTout(route: Any) = controleur.navigate(route) {
        popUpTo(0) { inclusive = true }
        launchSingleTop = true
    }
}

/** Navigateur qui ne fait rien (aperçus, captures d'un écran seul). */
object NavigateurInerte : Navigateur {
    override fun aller(route: Any) = Unit
    override fun retour() = Unit
    override fun remplacerTout(route: Any) = Unit
}
