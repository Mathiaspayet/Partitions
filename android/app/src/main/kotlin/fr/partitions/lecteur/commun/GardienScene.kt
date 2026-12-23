package fr.partitions.lecteur.commun

import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/** Un message pour la personne : ce qui s'est passé, puis ce qu'elle peut faire (`action` : « Annuler »). */
data class Signalement(val texte: String, val grave: Boolean = false, val action: ActionSignalement? = null)

/** Le bouton d'un message. `agir` est appelé une seule fois, puis le message disparaît. */
class ActionSignalement(val libelle: String, val agir: () -> Unit)

/**
 * « Sur scène, rien ne doit surprendre » (§12.10, règle d'or 6). Avant d'afficher un Toast, une
 * Snackbar, un dialogue ou de demander une autorisation, un module demande [peutInterrompre] ; pour
 * un simple message, il appelle [signaler] : hors scène, le message est montré dans le bandeau
 * discret de l'appli ; en scène, il part seulement au journal.
 */
class GardienScene(
    private val etatScene: EtatScene,
    private val journal: (niveau: String, message: String) -> Unit,
) {
    private val flux = MutableSharedFlow<Signalement>(replay = 0, extraBufferCapacity = 8, onBufferOverflow = BufferOverflow.DROP_OLDEST)

    /** Les messages à montrer (écoutés par le bandeau d'information de l'écran principal). */
    val signalements: SharedFlow<Signalement> = flux.asSharedFlow()

    /** Faux en scène : ni fenêtre, ni message, ni demande d'autorisation. */
    fun peutInterrompre(): Boolean = !etatScene.enScene

    /** Montre un message hors scène ; en scène, le note seulement au journal. */
    fun signaler(signalement: Signalement) {
        if (etatScene.enScene) {
            journal(if (signalement.grave) "erreur" else "info", "En scène, message retenu : ${signalement.texte}")
        } else {
            flux.tryEmit(signalement)
        }
    }
}
