package fr.partitions.lecteur.tournepage

import android.os.Build
import android.view.KeyEvent
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.RecepteurTouches
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ApprentissagePedale
import fr.partitions.noyau.tournepage.TouchesPedale
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** Une touche que l'apprentissage vient de retenir pour une action. */
data class ToucheApprise(val code: Int, val action: ActionPedale, val appareil: String?)

/**
 * Où en est l'apprentissage de la pédale : on attend une touche pour [action] ; [apprise] se remplit
 * dès qu'elle arrive (les réglages sont alors déjà en cours d'écriture) ; [refusee] : la dernière
 * touche écartée par l'écran (déjà prise par une autre action de l'assistant, par exemple).
 */
data class EtatApprentissage(val action: ActionPedale, val apprise: ToucheApprise? = null, val refusee: Int? = null)

/**
 * Les touches de la pédale et des boutons de page des liseuses (§12.7, T2, T3), reçues AVANT Compose
 * par `ActivitePrincipale.dispatchKeyEvent`.
 *
 * Les règles sont celles du noyau ([TouchesPedale]) : seul l'appui initial (ACTION_DOWN, sans
 * répétition) déclenche une action ; anti-rebond par touche (300 ms par défaut, réglable) ; une touche
 * apprise est consommée (appui, relâchement, répétitions), une touche inconnue suit son chemin ; le
 * volume n'est pris que si T3 est activé.
 *
 * En plus :
 * - une touche n'est prise que si un lecteur écoute le [fr.partitions.lecteur.commun.BusCommandes] :
 *   ailleurs (bibliothèque, réglages…), les flèches d'une pédale gardent leur rôle habituel ;
 * - pendant l'apprentissage ([commencerApprentissage]), la première touche acceptable est retenue pour
 *   l'action demandée et écrite dans les réglages ; les touches système (Retour, Accueil…) et le
 *   volume ne s'apprennent jamais.
 */
class RecepteurPedale(private val conteneur: Conteneur) : RecepteurTouches {
    private val touches = TouchesPedale()
    private val etatApprentissage = MutableStateFlow<EtatApprentissage?>(null)
    private var apprentissage: ApprentissagePedale? = null
    private var refuser: (Int) -> Boolean = { false }

    /** Dernière touche apprise et son heure (pour ne pas réapprendre un rebond de la pédale). */
    private var derniereApprise: Pair<Int, Long>? = null

    /** L'apprentissage en cours (null : aucun). L'écran « Pédale » l'observe. */
    val apprentissageEnCours: StateFlow<EtatApprentissage?> = etatApprentissage.asStateFlow()

    /**
     * Attend la prochaine touche pour [action]. Remplace un apprentissage en cours. `refuser` : les
     * touches à écarter (avalées sans rien apprendre ; [EtatApprentissage.refusee] le dit à l'écran).
     */
    fun commencerApprentissage(action: ActionPedale, refuser: (Int) -> Boolean = { false }) {
        apprentissage = ApprentissagePedale(action)
        this.refuser = refuser
        etatApprentissage.value = EtatApprentissage(action)
    }

    /** Fin de l'apprentissage : les touches reprennent leur rôle normal. */
    fun arreterApprentissage() {
        apprentissage = null
        refuser = { false }
        etatApprentissage.value = null
    }

    override fun touche(evenement: KeyEvent): Boolean =
        recevoir(evenement.keyCode, evenement.action == KeyEvent.ACTION_DOWN, evenement.repeatCount, evenement.eventTime, appareilDe(evenement))

    /**
     * Le cœur de [touche], sans objet Android (testé directement) : renvoie vrai si la touche est
     * consommée. `t` : horodatage monotone de l'évènement en ms (`KeyEvent.eventTime`).
     */
    fun recevoir(code: Int, appui: Boolean, repetition: Int, t: Long, appareil: String? = null): Boolean {
        val pedale = conteneur.reglagesActuels.value.pedale
        val enCours = apprentissage
        if (enCours != null) return apprendre(enCours, code, appui, repetition, t, appareil)

        // Hors d'un écran de lecture, la touche suit son chemin (et rien n'est gardé pour plus tard).
        if (!conteneur.bus.ecoute) return false
        if (touches.reglages != pedale) touches.reglages = pedale
        val reaction = touches.recevoir(code, appui, repetition, t)
        reaction.action?.let { action ->
            if (!conteneur.bus.emettre(CommandeLecture.depuis(action))) {
                conteneur.journal("info", "Pédale : commande « ${action.libelle} » perdue (aucun lecteur ouvert).")
            }
        }
        return reaction.consommer
    }

    private fun apprendre(enCours: ApprentissagePedale, code: Int, appui: Boolean, repetition: Int, t: Long, appareil: String?): Boolean {
        val pedale = conteneur.reglagesActuels.value.pedale
        if (!pedale.peutApprendre(code)) return false
        // Un rebond de la touche qu'on vient d'apprendre (pour l'action précédente) n'est pas une
        // nouvelle touche : on l'avale sans rien apprendre.
        val precedente = derniereApprise
        if (appui && precedente != null && precedente.first == code && t - precedente.second in 0 until pedale.antiRebondMs) return true
        val dejaApprise = enCours.resultat != null
        if (!dejaApprise && refuser(code)) {
            if (appui && repetition == 0) etatApprentissage.value = etatApprentissage.value?.copy(refusee = code)
            return true
        }
        val pris = enCours.recevoir(pedale, code, appui, repetition, appareil)
        if (pris && !dejaApprise && enCours.resultat != null) {
            val action = etatApprentissage.value?.action ?: return true
            derniereApprise = code to t
            etatApprentissage.value = EtatApprentissage(action, ToucheApprise(code, action, appareil))
            // Écriture atomique dans DataStore, à partir des réglages les plus récents (deux touches
            // apprises coup sur coup ne s'écrasent pas).
            conteneur.portee.launch {
                conteneur.reglages.modifier { r -> r.copy(pedale = r.pedale.apprendre(code, action, appareil ?: r.pedale.appareil)) }
            }
        }
        return pris
    }

    companion object {
        /**
         * L'identifiant stable du périphérique d'une touche (pour l'indicateur « pédale déconnectée ») :
         * seulement pour un périphérique externe (une pédale Bluetooth), jamais pour les boutons
         * intégrés d'une liseuse ni pour un clavier virtuel.
         */
        fun appareilDe(evenement: KeyEvent): String? {
            val appareil = evenement.device ?: return null
            if (appareil.isVirtual) return null
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && !appareil.isExternal) return null
            return appareil.descriptor
        }
    }
}
