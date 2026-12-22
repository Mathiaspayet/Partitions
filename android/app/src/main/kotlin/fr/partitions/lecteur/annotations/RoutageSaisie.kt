package fr.partitions.lecteur.annotations

import android.graphics.RectF
import android.view.MotionEvent
import fr.partitions.lecteur.commun.OutilEncre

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
 * À qui va un toucher quand la saisie au stylet est active (§12.8, exigence A2) :
 * - hors de la page, ou sur la barre d'outils (zones d'exclusion) : au lecteur ;
 * - le bout « gomme » du stylet gomme, la pointe écrit avec l'outil choisi ;
 * - le doigt : en « stylet seulement », il tourne les pages (il passe au lecteur) ; sinon il écrit ;
 * - la paume est ignorée : un doigt posé moins de [DELAI_PAUME_MS] après un passage du stylet (qui
 *   survole l'écran avant de le toucher), ou une très grande surface de contact, n'écrit pas et ne
 *   tourne pas la page.
 *
 * Classe pure (sans vue) : testée seule ; les saisies Onyx et Jetpack Ink s'en servent.
 */
class RoutageSaisie {
    companion object {
        const val DELAI_PAUME_MS = 600L
    }

    var zone: RectF? = null
    var exclusions: List<RectF> = emptyList()
    var outil: OutilEncre? = null
    var styletSeulement: Boolean = false
    private var dernierStylet: Long? = null

    val active: Boolean get() = zone != null && outil != null

    /** Le stylet a été vu (survol ou contact) à cet instant (ms, horloge des MotionEvent). */
    fun styletVu(tempsMs: Long) {
        dernierStylet = tempsMs
    }

    fun dansZone(x: Float, y: Float): Boolean {
        val z = zone ?: return false
        if (!z.contains(x, y)) return false
        return exclusions.none { it.contains(x, y) }
    }

    fun decider(pointeur: Pointeur, x: Float, y: Float, tempsMs: Long, grandeSurface: Boolean = false): DecisionSaisie {
        val outilCourant = outil ?: return DecisionSaisie.LaisserPasser
        if (!dansZone(x, y)) return DecisionSaisie.LaisserPasser
        return when (pointeur) {
            Pointeur.GOMME_STYLET -> DecisionSaisie.Tracer(OutilEncre.GOMME)
            Pointeur.STYLET, Pointeur.SOURIS -> DecisionSaisie.Tracer(outilCourant)
            Pointeur.DOIGT, Pointeur.INCONNU -> {
                val paume = grandeSurface || dernierStylet?.let { tempsMs - it in 0..DELAI_PAUME_MS } == true
                when {
                    paume -> DecisionSaisie.Ignorer
                    styletSeulement -> DecisionSaisie.LaisserPasser
                    else -> DecisionSaisie.Tracer(outilCourant)
                }
            }
        }
    }
}
