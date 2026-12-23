package fr.partitions.lecteur.annotations

import android.graphics.Rect
import android.graphics.RectF
import com.onyx.android.sdk.api.device.epd.EpdController
import com.onyx.android.sdk.data.note.TouchPoint
import com.onyx.android.sdk.pen.RawInputCallback
import com.onyx.android.sdk.pen.TouchHelper
import com.onyx.android.sdk.pen.data.TouchPointList
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PointEcran

/**
 * Saisie au stylet des liseuses Onyx Boox (§12.8) : le SDK Onyx (`TouchHelper`, mode « raw drawing »)
 * dessine le trait directement sur l'écran e-ink, sans attendre Android : c'est la seule façon d'écrire
 * sans latence sur e-ink.
 *
 * Règles :
 * - le raw drawing n'est actif que quand un outil d'écriture (stylo, surligneur) est choisi ;
 * - il est coupé ([desactiver] → `setRawDrawingEnabled(false)`) avant tout tourne-page, menu ou
 *   dialogue ; la barre d'outils est déclarée en zone d'exclusion ;
 * - le bout « gomme » du stylet gomme (rappel `onRawErasing…`) ;
 * - le doigt passe par la couche commune (il tourne les pages en « stylet seulement »).
 *
 * Cette classe n'est créée que sur un appareil Onyx (voir [Fabriques]) et JAMAIS dans un test
 * Robolectric : le SDK appelle des API cachées d'Android.
 */
class SaisieOnyx(
    styletSeulement: () -> Boolean,
    style: (OutilEncre) -> StyleEncre,
    stylet: MemoireStylet = MemoireStylet(),
) : SaisieSimple(styletSeulement, style, stylet) {
    private var aide: TouchHelper? = null
    private var ouvert = false
    private var outilActif: OutilEncre? = null

    private val pressionMax: Float by lazy { runCatching { EpdController.getMaxTouchPressure() }.getOrDefault(0f).takeIf { it > 0f } ?: 4096f }

    private val rappelOnyx = object : RawInputCallback() {
        override fun onBeginRawDrawing(b: Boolean, p: TouchPoint) = Unit
        override fun onEndRawDrawing(b: Boolean, p: TouchPoint) = Unit
        override fun onRawDrawingTouchPointMoveReceived(p: TouchPoint) = Unit
        override fun onRawDrawingTouchPointListReceived(liste: TouchPointList) {
            val outil = outilActif ?: return
            livrerOnyx(liste, outil)
        }
        override fun onBeginRawErasing(b: Boolean, p: TouchPoint) = Unit
        override fun onEndRawErasing(b: Boolean, p: TouchPoint) = Unit
        override fun onRawErasingTouchPointMoveReceived(p: TouchPoint) = Unit
        override fun onRawErasingTouchPointListReceived(liste: TouchPointList) = livrerOnyx(liste, OutilEncre.GOMME)
    }

    /** Points Onyx (pixels de la couche) → points de la vue hôte, pression ramenée de 0 à 1. */
    private fun livrerOnyx(liste: TouchPointList, outil: OutilEncre) {
        val d = decalage()
        val points = liste.points.orEmpty().map { p ->
            PointEcran(p.x + d[0], p.y + d[1], (p.pressure / pressionMax).coerceIn(0f, 1f).takeIf { it > 0f } ?: 1f, p.timestamp)
        }
        // Le rappel part sur le fil principal (le SDK appelle depuis son propre fil).
        couche?.post {
            livrer(points, outil)
            rafraichirTrace()
        } ?: livrer(points, outil)
    }

    /** Le calque va redessiner le trait : on efface la couche « raw » du SDK pour éviter un double trait. */
    private fun rafraichirTrace() {
        val h = aide ?: return
        if (outilActif == null) return
        runCatching {
            h.setRawDrawingEnabled(false)
            h.setRawDrawingEnabled(true)
        }
    }

    override fun apresAttache(couche: CoucheSaisie) {
        aide = runCatching { TouchHelper.create(couche, rappelOnyx) }.getOrNull()
    }

    override fun avantDetache(couche: CoucheSaisie) {
        runCatching {
            aide?.setRawDrawingEnabled(false)
            if (ouvert) aide?.closeRawDrawing()
        }
        ouvert = false
        aide = null
        outilActif = null
    }

    /** Rectangle de la vue hôte → rectangle entier de la couche (repère du SDK). */
    private fun versCouche(r: RectF): Rect {
        val d = decalage()
        return Rect((r.left - d[0]).toInt(), (r.top - d[1]).toInt(), (r.right - d[0]).toInt(), (r.bottom - d[1]).toInt())
    }

    override fun apresActivation(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) {
        val h = aide ?: return
        if (outil == OutilEncre.GOMME) {
            // Outil gomme : pas d'encre ; le calque gère lui-même la gomme.
            runCatching { h.setRawDrawingEnabled(false) }
            outilActif = null
            return
        }
        val s = style(outil)
        runCatching {
            h.setStrokeWidth(s.largeurPx.coerceAtLeast(1f))
            h.setStrokeColor(s.couleur)
            h.setStrokeStyle(if (outil == OutilEncre.SURLIGNEUR) TouchHelper.STROKE_STYLE_MARKER else TouchHelper.STROKE_STYLE_PENCIL)
            h.setLimitRect(versCouche(zone), exclusions.map { versCouche(it) })
            if (!ouvert) {
                h.openRawDrawing()
                ouvert = true
            }
            h.setRawDrawingEnabled(true)
        }
        outilActif = outil
    }

    override fun apresDesactivation() {
        outilActif = null
        runCatching { aide?.setRawDrawingEnabled(false) }
    }

    /** Le stylet est rendu et rapporté par le SDK : la couche ne fait que l'empêcher d'atteindre le lecteur. */
    override fun rapporteParCouche(outil: OutilEncre, pointeur: Pointeur): Boolean {
        val stylet = pointeur == Pointeur.STYLET || pointeur == Pointeur.GOMME_STYLET
        return !(stylet && aide != null && outilActif != null)
    }
}
