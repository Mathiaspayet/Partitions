package fr.partitions.lecteur.annotations

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.SaisieEncre
import kotlin.math.hypot

/** L'aspect du trait pendant qu'on écrit (avant qu'il soit enregistré puis redessiné par le calque). */
data class StyleEncre(val couleur: Int, val largeurPx: Float, val opacite: Float)

/**
 * Base des saisies au stylet (§12.8) : une couche transparente posée PAR-DESSUS l'écran (dans le
 * `android.R.id.content` de l'activité). Elle ne prend un toucher que s'il est pour l'encre (voir
 * [RoutageSaisie]) ; sinon elle le laisse passer à la vue Compose du dessous (le lecteur tourne la
 * page, ouvre un lien…). Les points sont rendus en pixels de la vue « hôte » (celle donnée à
 * [attacher], la vue Compose de l'écran) : c'est le repère de [activer] et de [SaisieEncre.Rappel].
 *
 * Les sous-classes n'ont qu'à afficher le trait en cours (Jetpack Ink, ou rien sur Onyx dont le SDK
 * dessine lui-même sur l'écran e-ink).
 */
abstract class SaisieParCouche(
    /** Lu à chaque activation : réglage « stylet seulement » (A2). */
    private val styletSeulement: () -> Boolean,
    /** L'aspect du trait d'un outil (couleur, largeur à l'échelle de la page affichée). */
    protected val style: (OutilEncre) -> StyleEncre,
    /** Un stylet sert-il sur cet appareil ? Sans lui, aucun doigt n'est pris pour une paume. */
    stylet: MemoireStylet = MemoireStylet(),
) : SaisieEncre {
    protected var hote: View? = null
        private set
    protected var couche: CoucheSaisie? = null
        private set
    private var rappel: SaisieEncre.Rappel? = null
    val routage = RoutageSaisie(stylet)

    // --- Le trait en cours ---
    private var pointeurId = -1
    private var outilEnCours: OutilEncre? = null
    private var ignorer = false
    private var rapporter = true
    /** Le trait en cours a quitté son point de départ (sinon : un point, ou une main posée). */
    private var bouge = false
    private var pointeur = Pointeur.INCONNU
    private val points = ArrayList<PointEcran>()

    /** Le trait en cours, en pixels de la vue hôte (pour un éventuel dessin de secours). */
    protected val pointsEnCours: List<PointEcran> get() = points
    protected val outilCourant: OutilEncre? get() = outilEnCours

    /** Faux quand le trait en cours est déjà rendu et rapporté par un autre moyen (SDK Onyx). */
    protected val traitRapporteParCouche: Boolean get() = rapporter

    override val estActive: Boolean get() = routage.active

    override fun attacher(vue: View, rappel: SaisieEncre.Rappel) {
        detacher()
        val parent = vue.rootView?.findViewById<ViewGroup>(android.R.id.content) ?: vue.parent as? ViewGroup ?: return
        hote = vue
        this.rappel = rappel
        val c = CoucheSaisie(vue.context, this)
        parent.addView(c, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        couche = c
        apresAttache(c)
    }

    override fun detacher() {
        desactiver()
        couche?.let { c ->
            avantDetache(c)
            (c.parent as? ViewGroup)?.removeView(c)
        }
        couche = null
        hote = null
        rappel = null
    }

    override fun activer(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) {
        routage.zone = RectF(zone)
        routage.exclusions = exclusions.map { RectF(it) }
        routage.outil = outil
        routage.styletSeulement = styletSeulement()
        apresActivation(zone, exclusions, outil)
    }

    override fun desactiver() {
        // Page tournée, menu ouvert… au milieu d'un trait : ce qui est déjà écrit est gardé.
        if (outilEnCours != null) if (bouge && rapporter) garderTrait(null) else annulerTrait(null)
        val etaitActive = routage.active
        routage.zone = null
        routage.outil = null
        if (etaitActive) apresDesactivation()
    }

    /** Décalage (pixels) entre la couche et la vue hôte : point hôte = point couche + décalage. */
    protected fun decalage(): FloatArray {
        val c = couche ?: return floatArrayOf(0f, 0f)
        val h = hote ?: return floatArrayOf(0f, 0f)
        val a = IntArray(2)
        val b = IntArray(2)
        c.getLocationInWindow(a)
        h.getLocationInWindow(b)
        return floatArrayOf((a[0] - b[0]).toFloat(), (a[1] - b[1]).toFloat())
    }

    private fun pression(ev: MotionEvent, index: Int, historique: Int = -1): Float {
        val type = Pointeur.de(ev.getToolType(index))
        if (type == Pointeur.DOIGT) return 1f // la pression d'un doigt ne veut rien dire
        val p = if (historique >= 0) ev.getHistoricalPressure(index, historique) else ev.getPressure(index)
        return if (p.isNaN()) 1f else p.coerceIn(0f, 1f)
    }

    /** Diamètre de contact d'un doigt, en millimètres (0 si l'appareil ne le mesure pas). */
    private fun contactMm(ev: MotionEvent, index: Int): Float {
        val densite = couche?.resources?.displayMetrics?.density ?: 1f
        return ev.getTouchMajor(index) * 25.4f / (160f * densite)
    }

    private fun ajouterPoints(ev: MotionEvent, index: Int) {
        val d = decalage()
        for (h in 0 until ev.historySize) {
            points.add(PointEcran(ev.getHistoricalX(index, h) + d[0], ev.getHistoricalY(index, h) + d[1], pression(ev, index, h), ev.getHistoricalEventTime(h)))
        }
        points.add(PointEcran(ev.getX(index) + d[0], ev.getY(index) + d[1], pression(ev, index), ev.eventTime))
        if (!bouge) {
            val seuil = IMMOBILE_DP * (couche?.resources?.displayMetrics?.density ?: 1f)
            val depart = points.first()
            bouge = points.any { hypot(it.x - depart.x, it.y - depart.y) > seuil }
        }
    }

    /** Un passage du stylet au-dessus de l'écran (survol) : sert au rejet de la paume. */
    internal fun survol(ev: MotionEvent) {
        val type = Pointeur.de(ev.getToolType(0))
        if (type == Pointeur.STYLET || type == Pointeur.GOMME_STYLET) routage.styletVu(ev.eventTime)
    }

    /** Tous les touchers arrivent ici (couche) ; vrai = le geste est pris par l'encre. */
    internal fun toucher(ev: MotionEvent): Boolean {
        when (ev.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                reinitialiser()
                return routage.active && poser(ev, 0)
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                // Un autre doigt est déjà posé. S'il écrit, on le laisse finir ; s'il ne bouge pas (le pouce
                // qui tient le téléphone, une main posée), c'est le nouveau venu qui écrit.
                if (routage.active && (outilEnCours == null || !bouge)) poser(ev, ev.actionIndex)
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                if (ignorer) return true
                val index = ev.findPointerIndex(pointeurId)
                if (outilEnCours == null || index < 0) return true
                val type = Pointeur.de(ev.getToolType(index))
                if (type == Pointeur.STYLET || type == Pointeur.GOMME_STYLET) routage.styletVu(ev.eventTime)
                ajouterPoints(ev, index)
                suiteTrait(ev, index)
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {
                if (ignorer) {
                    if (ev.actionMasked == MotionEvent.ACTION_UP) reinitialiser()
                    return true
                }
                val index = ev.actionIndex
                if (outilEnCours == null || ev.getPointerId(index) != pointeurId) return true
                if (ev.flags and MotionEvent.FLAG_CANCELED != 0) {
                    interrompre(ev)
                    return true
                }
                ajouterPoints(ev, index)
                finTrait(ev, index)
                val outil = outilEnCours!!
                val trait = points.toList()
                val aRapporter = rapporter
                reinitialiser()
                if (aRapporter) livrer(trait, outil)
                return true
            }
            MotionEvent.ACTION_CANCEL -> {
                if (outilEnCours != null) interrompre(ev)
                reinitialiser()
                return true
            }
            else -> return outilEnCours != null || ignorer
        }
    }

    /** Un doigt ou un stylet se pose : commence un trait s'il est pour l'encre. Vrai = pris (ou avalé). */
    private fun poser(ev: MotionEvent, index: Int): Boolean {
        val type = Pointeur.de(ev.getToolType(index))
        if (type == Pointeur.STYLET || type == Pointeur.GOMME_STYLET) routage.styletVu(ev.eventTime)
        val d = decalage()
        return when (val decision = routage.decider(type, ev.getX(index) + d[0], ev.getY(index) + d[1], ev.eventTime, contactMm(ev, index))) {
            DecisionSaisie.LaisserPasser -> false
            DecisionSaisie.Ignorer -> {
                if (outilEnCours == null) ignorer = true
                true
            }
            is DecisionSaisie.Tracer -> {
                if (outilEnCours != null) annulerTrait(null) // le doigt immobile laisse la place, sans tache
                ignorer = false
                pointeurId = ev.getPointerId(index)
                pointeur = type
                outilEnCours = decision.outil
                rapporter = rapporteParCouche(decision.outil, type)
                ajouterPoints(ev, index)
                debutTrait(ev, index, decision.outil)
                true
            }
        }
    }

    /**
     * Android reprend le geste avant la fin (`ACTION_CANCEL`, `FLAG_CANCELED`) :
     * - au bord de l'écran, c'était pour lui un « retour » : trait perdu, mais signalé ;
     * - si un stylet sert, il a reconnu une paume : trait abandonné ;
     * - sinon c'est un doigt un peu large pris pour une paume : ce qui est écrit reste (« Annuler » l'enlève
     *   au besoin). Un geste à plusieurs doigts du système n'écrit rien.
     */
    private fun interrompre(ev: MotionEvent) {
        val depart = points.firstOrNull()
        val doigt = pointeur == Pointeur.DOIGT || pointeur == Pointeur.INCONNU
        val seul = ev.actionMasked != MotionEvent.ACTION_CANCEL || ev.pointerCount == 1
        when {
            depart != null && auBord(depart.x) -> {
                annulerTrait(ev)
                rappel?.traitReprisParAndroid(depart.y)
            }
            doigt && !routage.stylet.connu && seul && bouge && rapporter -> garderTrait(ev)
            else -> annulerTrait(ev)
        }
    }

    /** Les bandes de gauche et de droite où Android lit le geste « retour » (vides avec les trois boutons). */
    internal var bordsSysteme: (View) -> Insets? = ::bordsDuRetour

    /** `x` (pixels de la vue hôte) est-il dans une de ces bandes ? */
    private fun auBord(x: Float): Boolean {
        val c = couche ?: return false
        val bords = bordsSysteme(c) ?: return false
        val xCouche = x - decalage()[0]
        return xCouche < bords.left || xCouche > c.width - bords.right
    }

    /** Le trait s'arrête là : ses points sont rendus au calque, qui les enregistre. */
    private fun garderTrait(ev: MotionEvent?) {
        val outil = outilEnCours ?: return
        val trait = points.toList()
        annulerTrait(ev)
        livrer(trait, outil)
    }

    private fun annulerTrait(ev: MotionEvent?) {
        annulationTrait(ev)
        reinitialiser()
    }

    /** Rend un trait terminé (pixels de la vue hôte) au calque d'annotations. */
    protected fun livrer(trait: List<PointEcran>, outil: OutilEncre) {
        if (trait.isNotEmpty()) rappel?.traitTermine(trait, outil)
    }

    private fun reinitialiser() {
        pointeurId = -1
        outilEnCours = null
        ignorer = false
        rapporter = true
        bouge = false
        pointeur = Pointeur.INCONNU
        points.clear()
        couche?.invalidate()
    }

    /** Dessin de secours du trait en cours, sur la couche (quand rien d'autre ne l'affiche). */
    internal open fun dessinerCouche(canvas: Canvas) = Unit

    // --- Points d'accroche des sous-classes ---

    /** Faux si ce trait est rendu et rapporté par un autre moyen (SDK Onyx pour le stylet). */
    protected open fun rapporteParCouche(outil: OutilEncre, pointeur: Pointeur): Boolean = true
    protected open fun apresAttache(couche: CoucheSaisie) = Unit
    protected open fun avantDetache(couche: CoucheSaisie) = Unit
    protected open fun apresActivation(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) = Unit
    protected open fun apresDesactivation() = Unit
    protected open fun debutTrait(ev: MotionEvent, index: Int, outil: OutilEncre) = Unit
    protected open fun suiteTrait(ev: MotionEvent, index: Int) = Unit
    protected open fun finTrait(ev: MotionEvent, index: Int) = Unit
    protected open fun annulationTrait(ev: MotionEvent?) = Unit

    companion object {
        /** Un doigt qui s'éloigne moins que cela de son point de départ ne trace pas : il est posé. */
        const val IMMOBILE_DP = 10f
    }
}

/**
 * La couche transparente de la saisie. Elle ne dessine que le trait en cours (si sa saisie le
 * demande) et rend à Android tout toucher qui n'est pas pour l'encre.
 */
@SuppressLint("ViewConstructor")
class CoucheSaisie(contexte: Context, private val saisie: SaisieParCouche) : FrameLayout(contexte) {
    init {
        setWillNotDraw(false)
        isClickable = false
        isFocusable = false
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun dispatchTouchEvent(ev: MotionEvent): Boolean = saisie.toucher(ev)

    override fun dispatchHoverEvent(ev: MotionEvent): Boolean {
        saisie.survol(ev)
        return false
    }

    override fun dispatchGenericMotionEvent(ev: MotionEvent): Boolean {
        saisie.survol(ev)
        return false
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        saisie.dessinerCouche(canvas)
    }
}

/**
 * Saisie simple, sans bibliothèque : la couche dessine elle-même le trait en cours (assez rapide sur
 * une tablette classique). Sert de secours si Jetpack Ink ne peut pas démarrer, et aux tests.
 */
open class SaisieSimple(
    styletSeulement: () -> Boolean,
    style: (OutilEncre) -> StyleEncre,
    stylet: MemoireStylet = MemoireStylet(),
) : SaisieParCouche(styletSeulement, style, stylet) {
    private val crayon = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        this.style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val chemin = Path()

    override fun suiteTrait(ev: MotionEvent, index: Int) {
        couche?.invalidate()
    }

    override fun dessinerCouche(canvas: Canvas) {
        val outil = outilCourant ?: return
        if (outil == OutilEncre.GOMME || !traitRapporteParCouche) return
        val pts = pointsEnCours
        if (pts.size < 2) return
        val s = style(outil)
        crayon.color = s.couleur
        crayon.alpha = (255 * s.opacite).toInt().coerceIn(0, 255)
        crayon.strokeWidth = s.largeurPx
        // Les points sont en pixels de la vue hôte : on les ramène dans la couche.
        val a = IntArray(2)
        val b = IntArray(2)
        couche?.getLocationInWindow(a)
        hote?.getLocationInWindow(b)
        val dx = (b[0] - a[0]).toFloat()
        val dy = (b[1] - a[1]).toFloat()
        chemin.reset()
        chemin.moveTo(pts[0].x + dx, pts[0].y + dy)
        for (p in pts.drop(1)) chemin.lineTo(p.x + dx, p.y + dy)
        canvas.drawPath(chemin, crayon)
    }
}

/** Les bandes de gauche et de droite de la fenêtre où Android lit le geste « retour ». */
internal fun bordsDuRetour(vue: View): Insets? = ViewCompat.getRootWindowInsets(vue)?.getInsets(WindowInsetsCompat.Type.systemGestures())
