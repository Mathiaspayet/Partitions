package fr.partitions.lecteur.annotations

import android.graphics.RectF
import android.view.MotionEvent
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.SuiviPince

/** Ce qui touche l'écran. */
enum class Pointeur { DOIGT, STYLET, GOMME_STYLET, SOURIS, INCONNU;

    companion object {
        fun de(typeOutil: Int): Pointeur = when (typeOutil) {
            MotionEvent.TOOL_TYPE_FINGER -> DOIGT
            MotionEvent.TOOL_TYPE_STYLUS -> STYLET
            MotionEvent.TOOL_TYPE_ERASER -> GOMME_STYLET
            MotionEvent.TOOL_TYPE_MOUSE -> SOURIS
            else -> INCONNU
        }
    }
}

/** La décision prise au moment où un doigt ou le stylet se pose. */
sealed interface DecisionSaisie {
    /** Ce toucher n'est pas pour l'encre : il continue vers le lecteur (tourner la page, lien…). */
    data object LaisserPasser : DecisionSaisie

    /** Toucher de la paume pendant qu'on écrit : ignoré, et il ne tourne pas la page non plus. */
    data object Ignorer : DecisionSaisie

    /** On trace avec cet outil (la gomme du stylet donne GOMME). */
    data class Tracer(val outil: OutilEncre) : DecisionSaisie
}

/**
 * Un stylet sert-il sur cet appareil ? Retenu d'une page à l'autre (la saisie est recréée avec chaque
 * page) et, par [surDecouverte], d'un lancement à l'autre. Tant qu'aucun stylet n'a été vu, il n'y a pas
 * de paume à écarter : tout ce qui touche la page est un doigt qui écrit.
 */
class MemoireStylet(connu: Boolean = false, private val surDecouverte: () -> Unit = {}) {
    var connu: Boolean = connu
        private set

    /** Dernier passage du stylet (ms, horloge des MotionEvent) ; null : pas depuis le lancement. */
    var dernier: Long? = null
        private set

    fun vu(tempsMs: Long) {
        dernier = tempsMs
        if (connu) return
        connu = true
        surDecouverte()
    }

    /** Un stylet a déjà servi sur cet appareil, lors d'un lancement précédent. */
    fun retenir() {
        connu = true
    }
}

/**
 * À qui va un toucher quand la saisie au stylet est active (§12.8, exigence A2) :
 * - hors de la page, ou sur la barre d'outils (zones d'exclusion) : au lecteur ;
 * - le bout « gomme » du stylet gomme, la pointe écrit avec l'outil choisi ;
 * - le doigt : en « stylet seulement », il tourne les pages (il passe au lecteur) ; sinon il écrit ;
 * - la paume est ignorée, **si un stylet sert sur l'appareil** ([MemoireStylet]) : un doigt posé moins de
 *   [DELAI_PAUME_MS] après un passage du stylet (qui survole l'écran avant de le toucher), ou un contact
 *   d'au moins [PAUME_MM], n'écrit pas et ne tourne pas la page. [paume] est redemandé tant que le contact
 *   dure : une main s'écrase après s'être posée. Sans stylet, on n'écarte rien : un bout de doigt fait
 *   couramment 6 à 10 mm, un pouce 15 mm ou plus, et chaque trait compte.
 *
 * Classe pure (sans vue) : testée seule ; les saisies Onyx et Jetpack Ink s'en servent.
 */
class RoutageSaisie(val stylet: MemoireStylet = MemoireStylet()) {
    companion object {
        const val DELAI_PAUME_MS = 600L

        /**
         * Diamètre de contact à partir duquel ce n'est plus un bout de doigt (6 à 10 mm), quand un stylet sert :
         * mieux vaut alors un pouce à refaire qu'une main qui laisse des traces.
         */
        const val PAUME_MM = 11f
    }

    var zone: RectF? = null
    var exclusions: List<RectF> = emptyList()
    var outil: OutilEncre? = null
    var styletSeulement: Boolean = false

    val active: Boolean get() = zone != null && outil != null

    /** Le stylet a été vu (survol ou contact) à cet instant (ms, horloge des MotionEvent). */
    fun styletVu(tempsMs: Long) = stylet.vu(tempsMs)

    fun dansZone(x: Float, y: Float): Boolean {
        val z = zone ?: return false
        if (!z.contains(x, y)) return false
        return exclusions.none { it.contains(x, y) }
    }

    /**
     * Ce contact est-il une paume, à cet instant ? `contactMm` : son diamètre (0 ou absurde : l'appareil ne le
     * mesure pas). Toujours faux tant qu'aucun stylet ne sert.
     */
    fun paume(tempsMs: Long, contactMm: Float): Boolean = styletVientDePasser(tempsMs) || large(contactMm)

    /** Le stylet était là il y a un instant : un doigt posé maintenant est la main qui le tient. */
    fun styletVientDePasser(tempsMs: Long): Boolean = stylet.dernier?.let { tempsMs - it in 0..DELAI_PAUME_MS } == true

    /**
     * Trop large pour écrire, sur un appareil où un stylet sert. Ce peut être la paume, ou un pouce : deux
     * doigts qui pincent la page le comptent quand même ([SuiviPince]), et aucun des deux n'écrit.
     */
    fun large(contactMm: Float): Boolean =
        (stylet.connu || styletSeulement) && contactMm >= PAUME_MM && contactMm < SuiviPince.CONTACT_IMPOSSIBLE_MM

    fun decider(pointeur: Pointeur, x: Float, y: Float, tempsMs: Long, contactMm: Float = 0f): DecisionSaisie {
        val outilCourant = outil ?: return DecisionSaisie.LaisserPasser
        if (!dansZone(x, y)) return DecisionSaisie.LaisserPasser
        return when (pointeur) {
            Pointeur.GOMME_STYLET -> DecisionSaisie.Tracer(OutilEncre.GOMME)
            Pointeur.STYLET, Pointeur.SOURIS -> DecisionSaisie.Tracer(outilCourant)
            Pointeur.DOIGT, Pointeur.INCONNU -> when {
                paume(tempsMs, contactMm) -> DecisionSaisie.Ignorer
                styletSeulement -> DecisionSaisie.LaisserPasser
                else -> DecisionSaisie.Tracer(outilCourant)
            }
        }
    }
}
