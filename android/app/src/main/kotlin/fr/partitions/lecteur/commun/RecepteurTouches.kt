package fr.partitions.lecteur.commun

import android.view.KeyEvent

/**
 * Reçoit les touches AVANT Compose (`ActivitePrincipale.dispatchKeyEvent`, §12.7). Implémenté par le
 * module `tournepage` (pédale apprise, touches de volume, boutons de page des liseuses).
 * Renvoie vrai seulement pour une touche apprise et consommée ; toute autre touche suit son chemin.
 */
fun interface RecepteurTouches {
    fun touche(evenement: KeyEvent): Boolean
}
