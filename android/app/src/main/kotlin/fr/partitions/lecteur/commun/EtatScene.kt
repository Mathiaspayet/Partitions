package fr.partitions.lecteur.commun

import fr.partitions.lecteur.reglages.Reglages
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Le mode scène (§12.10), lisible partout sans attendre : `etatScene.modeScene.value`.
 *
 * Seul le module `scene` appelle [entrer] et [sortir] (avec ses effets : écran allumé, barres
 * cachées, « Ne pas déranger »). Les autres modules LISENT : la synchro ne démarre pas, le
 * [GardienScene] retient les messages, la mise à jour ne s'affiche pas…
 *
 * La valeur est en mémoire (immédiate) et recopiée dans DataStore (pour retrouver la scène après un
 * plantage). [charger] relit DataStore une fois au démarrage.
 */
class EtatScene(private val reglages: Reglages) {
    private val etat = MutableStateFlow(false)

    val modeScene: StateFlow<Boolean> = etat.asStateFlow()

    val enScene: Boolean get() = etat.value

    /** Au démarrage de l'appli : reprend l'état gardé (vrai si l'appli s'est arrêtée en scène). */
    suspend fun charger(): Boolean {
        val garde = reglages.actuels().modeScene
        etat.value = garde
        return garde
    }

    /** Entre en scène : la mémoire d'abord (effet immédiat), puis DataStore. */
    suspend fun entrer() {
        etat.value = true
        reglages.modifier { it.copy(modeScene = true) }
    }

    suspend fun sortir() {
        etat.value = false
        reglages.modifier { it.copy(modeScene = false) }
    }
}
