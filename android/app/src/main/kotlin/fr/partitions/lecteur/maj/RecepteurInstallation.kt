package fr.partitions.lecteur.maj

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Reçoit le résultat de l'installation d'une mise à jour (PackageInstaller, §12.11) :
 * STATUS_PENDING_USER_ACTION, STATUS_SUCCESS ou un échec.
 *
 * PROVISOIRE (socle) : déclaré dans le manifeste, ne fait rien. Le module `maj` remplace ce corps.
 */
class RecepteurInstallation : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Unit
}
