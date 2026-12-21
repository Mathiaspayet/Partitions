package fr.partitions.lecteur.maj

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import fr.partitions.lecteur.AppliPartitions

/**
 * Reçoit le résultat de l'installation d'une mise à jour (PackageInstaller, §12.11) :
 * - STATUS_PENDING_USER_ACTION : Android demande une confirmation ; on ouvre son écran (EXTRA_INTENT) ;
 * - STATUS_SUCCESS : noté au journal (l'appli redémarre dans sa nouvelle version) ;
 * - un échec : noté au journal (envoyé au NAS par `POST /api/v1/journal` à la synchro suivante) et
 *   affiché sur l'écran de mise à jour.
 * Déclaré dans le manifeste (non exporté).
 */
class RecepteurInstallation : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val conteneur = (context.applicationContext as? AppliPartitions)?.conteneur
        val statut = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        val detail = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
        when (statut) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                // Jamais de fenêtre en scène (règle d'or 6) : on attendra le prochain appui sur « Installer ».
                if (conteneur?.etatScene?.enScene == true) {
                    conteneur.journal("info", "Confirmation d'installation retenue : mode scène.")
                    return
                }
                val confirmation = confirmation(intent) ?: return
                confirmation.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                runCatching { context.startActivity(confirmation) }
                    .onFailure { conteneur?.journal("erreur", "Écran de confirmation d'installation introuvable : ${it.message}") }
            }
            PackageInstaller.STATUS_SUCCESS -> conteneur?.journal("info", "Mise à jour de l'appli installée.")
            else -> {
                conteneur?.journal("erreur", "Échec de l'installation de la mise à jour (statut $statut) : $detail")
                conteneur?.declencheursSynchro?.miseAJour?.noterResultat(texteEchec(statut))
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun confirmation(intent: Intent): Intent? =
        if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
        else intent.getParcelableExtra(Intent.EXTRA_INTENT)

    companion object {
        const val ACTION = "fr.partitions.lecteur.maj.RESULTAT_INSTALLATION"

        /** Le message affiché après un échec : ce qui s'est passé, puis quoi faire. */
        fun texteEchec(statut: Int): String = when (statut) {
            PackageInstaller.STATUS_FAILURE_ABORTED -> "Installation annulée. Touchez « Installer » quand vous voulez la reprendre."
            PackageInstaller.STATUS_FAILURE_STORAGE -> "Pas assez de place pour installer la mise à jour. Libérez de la place, puis réessayez."
            PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE ->
                "Cette mise à jour ne peut pas remplacer l'appli installée. Ne désinstallez rien : signalez-le depuis la page Tablettes du site."
            else -> "L'installation n'a pas abouti. Réessayez ; si ça recommence, signalez-le depuis la page Tablettes du site."
        }
    }
}
