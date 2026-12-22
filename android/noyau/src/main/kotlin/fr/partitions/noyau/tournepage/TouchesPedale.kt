package fr.partitions.noyau.tournepage

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Correspondance des touches de pédale (T2, T3, architecture §12.7). L'activité Android appelle
 * [TouchesPedale.recevoir] depuis `dispatchKeyEvent`, avant Compose, et renvoie `consommer` ; elle
 * exécute `action` si elle n'est pas nulle. Les codes sont ceux de `android.view.KeyEvent`.
 */
@Serializable
enum class ActionPedale(val libelle: String) {
    @SerialName("suivante") SUIVANTE("Page suivante"),
    @SerialName("precedente") PRECEDENTE("Page précédente"),
    @SerialName("morceau_suivant") MORCEAU_SUIVANT("Morceau suivant"),
    @SerialName("morceau_precedent") MORCEAU_PRECEDENT("Morceau précédent"),
    @SerialName("retour") RETOUR("Retour de lien"),
}

/** Codes Android utiles (android.view.KeyEvent), recopiés pour que le noyau reste sans Android. */
object CodesTouches {
    const val HOME = 3
    const val BACK = 4
    const val VOLUME_UP = 24
    const val VOLUME_DOWN = 25
    const val POWER = 26
    const val PAGE_UP = 92
    const val PAGE_DOWN = 93
    const val VOLUME_MUTE = 164
    const val APP_SWITCH = 187

    val VOLUME = setOf(VOLUME_UP, VOLUME_DOWN, VOLUME_MUTE)

    /** Touches système qui ne s'apprennent jamais : la tablette doit rester utilisable. */
    val INTERDITES = setOf(HOME, BACK, POWER, APP_SWITCH)
}

/**
 * Réglages de la pédale, propres à l'appareil (jamais synchronisés, §12.4).
 * affectations : code de touche → action ; volume : T3 activé (boutons de volume = tourne-page) ;
 * appareil : descripteur du périphérique sur lequel la pédale a été apprise (indicateur « pédale
 * déconnectée »).
 */
@Serializable
data class ReglagesPedale(
    val affectations: Map<Int, ActionPedale> = emptyMap(),
    @SerialName("anti_rebond_ms") val antiRebondMs: Long = ANTI_REBOND_MS,
    val volume: Boolean = false,
    val appareil: String? = null,
) {
    companion object {
        const val ANTI_REBOND_MS = 300L

        /** Avec T3 : volume bas = page suivante, volume haut = page précédente (sauf touche apprise autrement). */
        val VOLUME_PAR_DEFAUT = mapOf(CodesTouches.VOLUME_DOWN to ActionPedale.SUIVANTE, CodesTouches.VOLUME_UP to ActionPedale.PRECEDENTE)
    }

    /** Peut-on apprendre cette touche ? Ni les touches système, ni le volume (qui passe par T3). */
    fun peutApprendre(code: Int) = code !in CodesTouches.INTERDITES && code !in CodesTouches.VOLUME

    /**
     * Apprend une touche pour une action : la touche quitte son ancienne action et l'action peut avoir
     * plusieurs touches (deux pédales, ou les boutons de la liseuse en plus de la pédale).
     */
    fun apprendre(code: Int, action: ActionPedale, appareil: String? = this.appareil): ReglagesPedale {
        require(peutApprendre(code)) { "Cette touche ne peut pas servir de pédale." }
        return copy(affectations = affectations + (code to action), appareil = appareil)
    }

    fun oublier(code: Int) = copy(affectations = affectations - code)

    /** L'action d'une touche, ou null si elle n'est pas à nous (volume compris quand T3 est coupé). */
    fun action(code: Int): ActionPedale? = when {
        code in CodesTouches.VOLUME -> if (volume) affectations[code] ?: VOLUME_PAR_DEFAUT[code] else null
        else -> affectations[code]
    }

    /** Indicateur rouge « pédale déconnectée » : une pédale a été apprise et son appareil n'est plus là. */
    fun pedaleDeconnectee(appareilsConnectes: Collection<String>): Boolean = appareil != null && appareil !in appareilsConnectes
}

/** Ce que l'activité doit faire d'un évènement de touche. */
data class Reaction(val consommer: Boolean, val action: ActionPedale? = null) {
    companion object {
        val IGNOREE = Reaction(false)
        val AVALEE = Reaction(true)
    }
}

/**
 * Filtre des évènements de touche : seul un appui (ACTION_DOWN) sans répétition déclenche une action,
 * et pas deux fois la même touche en moins de `antiRebondMs` (une pédale qui « rebondit » tournerait
 * deux pages). Une touche apprise est toujours consommée (appui, relâchement, répétitions), pour
 * qu'Android n'en fasse rien d'autre ; une touche inconnue n'est jamais consommée.
 */
class TouchesPedale(reglages: ReglagesPedale = ReglagesPedale()) {
    @Volatile
    var reglages: ReglagesPedale = reglages

    private val dernierAppui = HashMap<Int, Long>()

    /**
     * appui : `event.action == ACTION_DOWN` ; repetition : `event.repeatCount` ; t : `event.eventTime`
     * (ms, horloge monotone).
     */
    @Synchronized
    fun recevoir(code: Int, appui: Boolean, repetition: Int, t: Long): Reaction {
        val action = reglages.action(code) ?: return Reaction.IGNOREE
        if (!appui || repetition != 0) return Reaction.AVALEE
        val precedent = dernierAppui[code]
        if (precedent != null && t - precedent in 0 until reglages.antiRebondMs) return Reaction.AVALEE
        dernierAppui[code] = t
        return Reaction(true, action)
    }

    /** À appeler quand les réglages changent ou au retour dans le lecteur. */
    @Synchronized
    fun oublierAppuis() = dernierAppui.clear()
}

/**
 * Apprentissage d'une touche : l'écran « Pédale » attend un appui ; la première touche acceptable
 * pressée est renvoyée (les touches système passent leur chemin).
 */
class ApprentissagePedale(private val action: ActionPedale) {
    var resultat: ReglagesPedale? = null
        private set

    /** Renvoie vrai si l'évènement a été pris par l'apprentissage (l'activité le consomme alors). */
    fun recevoir(reglages: ReglagesPedale, code: Int, appui: Boolean, repetition: Int, appareil: String?): Boolean {
        if (!reglages.peutApprendre(code)) return false
        if (appui && repetition == 0 && resultat == null) resultat = reglages.apprendre(code, action, appareil ?: reglages.appareil)
        return true
    }
}
