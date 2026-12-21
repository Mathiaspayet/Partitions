package fr.partitions.lecteur.commun

import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/**
 * Le canal des commandes de lecture : le tourne-page (pédale, zones, geste, minutage) ÉMET, le
 * lecteur ÉCOUTE (`bus.commandes.collect { ... }` dans l'écran de lecture).
 *
 * Une commande émise quand aucun lecteur n'écoute est perdue (c'est voulu : une pédale appuyée dans
 * la bibliothèque ne doit pas tourner une page plus tard). [emettre] ne bloque jamais (fil principal).
 */
class BusCommandes {
    private val flux = MutableSharedFlow<CommandeLecture>(extraBufferCapacity = 16, onBufferOverflow = BufferOverflow.DROP_OLDEST)

    val commandes: SharedFlow<CommandeLecture> = flux.asSharedFlow()

    /** Vrai si un lecteur écoute (la touche peut alors être consommée). */
    val ecoute: Boolean get() = flux.subscriptionCount.value > 0

    /** Envoie une commande ; renvoie faux si personne n'écoute. */
    fun emettre(commande: CommandeLecture): Boolean {
        if (!ecoute) return false
        return flux.tryEmit(commande)
    }
}
