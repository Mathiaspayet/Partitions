package fr.partitions.lecteur.tournepage

import android.view.KeyEvent
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.RecepteurTouches

/**
 * Touches de la pédale et des boutons de page (§12.7), captées avant Compose.
 *
 * PROVISOIRE (socle) : ne consomme aucune touche. Le module `tournepage` remplace ce corps :
 * touches apprises (conteneur.reglages, ReglagesPedale), anti-rebond, puis
 * `conteneur.bus.emettre(CommandeLecture.depuis(action))`.
 */
class RecepteurPedale(@Suppress("unused") private val conteneur: Conteneur) : RecepteurTouches {
    override fun touche(evenement: KeyEvent): Boolean = false
}
