package fr.partitions.lecteur.annotations

import android.graphics.Canvas
import android.graphics.Matrix
import android.view.MotionEvent
import android.view.ViewGroup
import androidx.ink.authoring.InProgressStrokeId
import androidx.ink.authoring.InProgressStrokesFinishedListener
import androidx.ink.authoring.InProgressStrokesView
import androidx.ink.brush.Brush
import androidx.ink.brush.StockBrushes
import androidx.ink.strokes.Stroke
import fr.partitions.lecteur.commun.OutilEncre

/**
 * Saisie au stylet des tablettes classiques (§12.8) : `androidx.ink` (InProgressStrokesView) affiche
 * le trait en cours avec une latence minimale (rendu « front buffer »), pinceaux `StockBrushes`.
 * Le trait terminé est rendu au calque d'annotations (qui le lisse, l'enregistre et le redessine) puis
 * retiré de la vue d'encre.
 *
 * Si Jetpack Ink ne peut pas démarrer sur l'appareil, la couche dessine elle-même le trait
 * ([SaisieSimple]) : on peut toujours annoter.
 */
class SaisieJetpackInk(
    styletSeulement: () -> Boolean,
    style: (OutilEncre) -> StyleEncre,
    /** Faux : jamais Jetpack Ink (tests Robolectric, où son rendu natif n'existe pas). */
    private val utiliserInk: Boolean = true,
    stylet: MemoireStylet = MemoireStylet(),
) : SaisieSimple(styletSeulement, style, stylet) {
    private var encre: InProgressStrokesView? = null
    private var traitEnCours: InProgressStrokeId? = null
    private val fini = object : InProgressStrokesFinishedListener {
        override fun onStrokesFinished(strokes: Map<InProgressStrokeId, Stroke>) {
            // Le calque a déjà reçu les points et dessine le trait : on laisse une image de
            // recouvrement, puis on retire le trait d'encre.
            val vue = encre ?: return
            vue.postDelayed({ runCatching { vue.removeFinishedStrokes(strokes.keys) } }, 120)
        }
    }

    /** Vrai si Jetpack Ink affiche le trait (sinon, dessin de secours par la couche). */
    val inkActif: Boolean get() = encre != null

    override fun apresAttache(couche: CoucheSaisie) {
        if (!utiliserInk) return
        encre = runCatching {
            InProgressStrokesView(couche.context).also { vue ->
                vue.addFinishedStrokesListener(fini)
                couche.addView(vue, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            }
        }.getOrNull()
    }

    override fun avantDetache(couche: CoucheSaisie) {
        encre?.let { vue ->
            runCatching {
                vue.cancelUnfinishedStrokes()
                vue.clearFinishedStrokesListeners()
            }
            couche.removeView(vue)
        }
        encre = null
        traitEnCours = null
    }

    private fun pinceau(outil: OutilEncre): Brush {
        val s = style(outil)
        val famille = if (outil == OutilEncre.SURLIGNEUR) StockBrushes.highlighter() else StockBrushes.pressurePen()
        val couleur = (s.couleur and 0x00FFFFFF) or ((255 * s.opacite).toInt().coerceIn(0, 255) shl 24)
        return Brush.createWithColorIntArgb(famille, couleur, s.largeurPx.coerceAtLeast(1f), 0.1f)
    }

    override fun debutTrait(ev: MotionEvent, index: Int, outil: OutilEncre) {
        val vue = encre
        if (vue == null || outil == OutilEncre.GOMME) {
            super.debutTrait(ev, index, outil)
            return
        }
        traitEnCours = runCatching { vue.startStroke(ev, ev.getPointerId(index), pinceau(outil), Matrix()) }.getOrNull()
    }

    override fun suiteTrait(ev: MotionEvent, index: Int) {
        val vue = encre
        val id = traitEnCours
        if (vue == null || id == null) {
            super.suiteTrait(ev, index)
            return
        }
        runCatching { vue.addToStroke(ev, ev.getPointerId(index), id) }
    }

    override fun finTrait(ev: MotionEvent, index: Int) {
        val vue = encre
        val id = traitEnCours
        traitEnCours = null
        if (vue == null || id == null) return
        runCatching { vue.finishStroke(ev, ev.getPointerId(index), id) }
    }

    override fun annulationTrait(ev: MotionEvent?) {
        val vue = encre
        val id = traitEnCours
        traitEnCours = null
        if (vue != null && id != null) runCatching { vue.cancelStroke(id, ev) }
    }

    override fun dessinerCouche(canvas: Canvas) {
        // Ink affiche lui-même le trait ; la gomme ne dessine rien.
        if (encre != null) return
        super.dessinerCouche(canvas)
    }
}
