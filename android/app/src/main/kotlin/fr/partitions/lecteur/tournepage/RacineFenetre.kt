package fr.partitions.lecteur.tournepage

import android.content.Context
import android.graphics.Rect
import android.view.ViewTreeObserver
import android.widget.FrameLayout

/**
 * La vue racine de l'activité (l'interface Compose est dedans) : grâce à elle, Android n'avale plus le
 * premier appui de pédale qui suit un toucher de l'écran (§12.7).
 *
 * Android distingue le « mode tactile » (dernier geste : un doigt) du mode clavier. À la première touche
 * de navigation (flèches, Entrée, Espace, Tab, Page suivante…, celles qu'envoient les pédales), il quitte
 * le mode tactile AVANT de livrer la touche : si aucune vue n'a le focus, il le propose à la fenêtre et,
 * dès qu'une vue le prend, il CONSOMME la touche. `Activity.dispatchKeyEvent` ne la voit jamais.
 *
 * Cette vue refuse donc le focus proposé à ce moment précis, et à lui seul. La touche arrive alors à
 * l'activité, donc à la pédale. Si elle n'est pas pour la pédale (flèches ou Tab d'un clavier physique
 * hors lecture), Android propose de nouveau le focus après coup, et cette fois il est accepté : la
 * navigation au clavier marche comme avant. Aucune vue ne garde un focus factice : les champs de texte,
 * leur clavier et les lecteurs d'écran ne voient aucune différence, et rien n'est redessiné.
 */
class RacineFenetre(contexte: Context) : FrameLayout(contexte), ViewTreeObserver.OnTouchModeChangeListener {
    /** Vrai entre la sortie du mode tactile et la proposition de focus qui la suit, dans le même appel d'Android. */
    private var refuserFocus = false

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        viewTreeObserver.addOnTouchModeChangeListener(this)
    }

    override fun onDetachedFromWindow() {
        viewTreeObserver.removeOnTouchModeChangeListener(this)
        super.onDetachedFromWindow()
    }

    override fun onTouchModeChanged(enModeTactile: Boolean) {
        // Une vue a déjà le focus (un champ de texte) : Android ne proposera rien et livrera la touche.
        refuserFocus = !enModeTactile && !rootView.hasFocus()
    }

    override fun requestFocus(direction: Int, zoneDuFocus: Rect?): Boolean {
        if (refuserFocus) {
            refuserFocus = false
            return false
        }
        return super.requestFocus(direction, zoneDuFocus)
    }
}
