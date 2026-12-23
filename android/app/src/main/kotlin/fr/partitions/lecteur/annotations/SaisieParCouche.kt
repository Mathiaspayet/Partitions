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
import fr.partitions.lecteur.commun.DroitEcrire
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.commun.SuiviPince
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
 * Un trait n'est jamais perdu parce qu'un second doigt touche la page : tous ceux qui se posent sont suivis,
 * et c'est le premier qui trace (ou le stylet) qui écrit, avec ses points depuis sa pose. Deux doigts posés
 * ensemble avant qu'aucun ne trace font une pince ([SuiviPince]) : ils agrandissent et déplacent la page
 * ([SaisieEncre.Rappel.pince]) sans jamais laisser de trait ni de point.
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

    // --- Le geste en cours ---

    /**
     * Un doigt (ou le stylet) posé sur la page, avec tous ses points depuis sa pose. Quand plusieurs doigts
     * sont posés, rien ne dit encore lequel écrit : le téléphone est tenu de l'autre main, une main s'appuie.
     */
    private class Contact(val rang: Int, val id: Int, val pointeur: Pointeur, val outil: OutilEncre, val pose: Long, val rapporter: Boolean) {
        val points = ArrayList<PointEcran>()
        /** Il a quitté son point de départ : il trace. */
        var bouge = false

        /** Deux contacts immobiles étaient déjà là : s'il trace, c'était une main ; un point ne prouverait rien. */
        var sansPoint = false
        val doigt: Boolean get() = pointeur == Pointeur.DOIGT || pointeur == Pointeur.INCONNU
    }

    /** Ceux qui peuvent encore écrire, dans l'ordre où ils se sont posés. */
    private val poses = ArrayList<Contact>()

    /** Celui qui écrit : le stylet dès qu'il se pose, sinon le premier doigt qui bouge. Les autres ne comptent plus. */
    private var ecrivain: Contact? = null

    /** Celui dont le trait s'affiche : le premier posé (aucune attente), puis celui qui écrit. */
    private var affiche: Contact? = null

    /** Touchers brefs déjà levés, tant qu'un doigt posé juste avant eux peut encore être le bon ([trancherPoints]). */
    private val pointsEnAttente = ArrayList<Contact>()

    /** Les doigts posés, où que ce soit dans l'écran : deux d'entre eux font-ils une pince ? */
    private var suivi = SuiviPince(1f)

    /**
     * Les doigts posés hors de l'encre (blanc, bouton, barre d'outils) et rendus à l'écran du dessous, jusqu'à ce
     * qu'ils se lèvent, ou que l'un d'eux fasse une pince ou qu'un autre écrive (identifiants Android).
     */
    private val rendus = LinkedHashSet<Int>()

    /** Plusieurs doigts se sont posés pendant ce geste. */
    private var plusieurs = false
    private var rangSuivant = 0

    /** Le trait affiché, en pixels de la vue hôte (pour un éventuel dessin de secours). */
    protected val pointsEnCours: List<PointEcran> get() = affiche?.points ?: emptyList()
    protected val outilCourant: OutilEncre? get() = affiche?.outil

    /** Faux quand le trait en cours est déjà rendu et rapporté par un autre moyen (SDK Onyx). */
    protected val traitRapporteParCouche: Boolean get() = affiche?.rapporter ?: true

    override val estActive: Boolean get() = routage.active

    override fun attacher(vue: View, rappel: SaisieEncre.Rappel) {
        detacher()
        val parent = vue.rootView?.findViewById<ViewGroup>(android.R.id.content) ?: vue.parent as? ViewGroup ?: return
        hote = vue
        this.rappel = rappel
        suivi = SuiviPince(vue.resources.displayMetrics.density)
        val c = CoucheSaisie(vue.context, this)
        parent.addView(c, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        couche = c
        apresAttache(c)
    }

    override fun detacher() {
        desactiver()
        rendus.clear()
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
        trancherPoints(0, fin = true)
        ecrivain?.let { if (it.bouge && it.rapporter) garder(it, null) }
        // Le doigt posé sur un bouton (qui vient peut-être d'ouvrir ce menu) reste à l'écran du dessous.
        val aGarder = rendus.toList()
        reinitialiser()
        rendus.addAll(aGarder)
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

    /** Note les nouveaux points de ce contact. */
    private fun suivre(c: Contact, ev: MotionEvent, index: Int) {
        val d = decalage()
        for (h in 0 until ev.historySize) {
            c.points.add(PointEcran(ev.getHistoricalX(index, h) + d[0], ev.getHistoricalY(index, h) + d[1], pression(ev, index, h), ev.getHistoricalEventTime(h)))
        }
        c.points.add(PointEcran(ev.getX(index) + d[0], ev.getY(index) + d[1], pression(ev, index), ev.eventTime))
        if (!c.bouge) {
            val seuil = IMMOBILE_DP * (couche?.resources?.displayMetrics?.density ?: 1f)
            val depart = c.points.first()
            c.bouge = c.points.any { hypot(it.x - depart.x, it.y - depart.y) > seuil }
        }
    }

    /** Où en sont tous les doigts (sauf celui qui se pose, `sauf`). */
    private fun suivreDoigts(ev: MotionEvent, sauf: Int = -1) {
        val d = decalage()
        for (i in 0 until ev.pointerCount) {
            if (i == sauf) continue
            val mm = contactMm(ev, i)
            suivi.suivre(ev.getPointerId(i).toLong(), ev.getX(i) + d[0], ev.getY(i) + d[1], ev.eventTime, mm, routage.large(mm))
        }
    }

    /** Une main qui s'écrase après s'être posée, ou le stylet vu entre-temps au-dessus de l'écran. */
    private fun paume(c: Contact, ev: MotionEvent, index: Int) = c.doigt && routage.paume(ev.eventTime, contactMm(ev, index))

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
                rappel?.toucherPose()
                if (!routage.active) return false
                if (poser(ev, 0)) return true
                // Dans le blanc autour de la page, sur la pastille ou la barre d'outils : l'écran du dessous garde
                // ses touchers, mais ce doigt est peut-être le premier d'une pince. Android nous donnera alors les deux.
                if (suivi.vide) return false
                rendus.add(ev.getPointerId(0))
                transmettre(ev)
                return true
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                plusieurs = true
                suivreDoigts(ev, sauf = ev.actionIndex)
                val id = ev.getPointerId(ev.actionIndex)
                val pris = routage.active && poser(ev, ev.actionIndex)
                if (ecrivain != null) suivi.tiennent() else reconnaitrePince(ev)
                // Un bouton touché d'une main pendant que l'autre tient l'appareil ; ou la saisie s'est coupée entre-temps.
                val aRendre = if (routage.active) !pris && ecrivain == null && suivi.seul(id.toLong()) else rendus.isNotEmpty()
                if (pris) annulerRendus(ev)
                if (aRendre) {
                    rendus.add(id)
                    transmettre(ev)
                }
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                suivreDoigts(ev)
                if (ecrivain == null) reconnaitrePince(ev)
                transmettre(ev)
                suivi.mouvement()?.let { rappel?.pince(it) }
                if (suivi.enMarche) {
                    poses.toList().forEach { abandonner(it, ev) }
                    return true
                }
                for (c in poses.toList()) {
                    val index = ev.findPointerIndex(c.id)
                    if (index < 0) continue
                    if (c.pointeur == Pointeur.STYLET || c.pointeur == Pointeur.GOMME_STYLET) routage.styletVu(ev.eventTime)
                    suivre(c, ev, index)
                    if (paume(c, ev, index)) {
                        abandonner(c, ev)
                        continue
                    }
                    val dejaAffiche = c === affiche
                    if (c.bouge && suivi.peutTracer(c.id.toLong())) donnerLaMain(c, ev, index)
                    if (dejaAffiche) suiteTrait(ev, index)
                    if (ecrivain != null) break
                }
                trancherPoints(ev.eventTime)
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {
                val index = ev.actionIndex
                if (ev.getPointerId(index) in rendus) {
                    transmettre(ev)
                    rendus.remove(ev.getPointerId(index))
                }
                if (suivi.lever(ev.getPointerId(index).toLong())) rappel?.pinceFinie()
                poses.firstOrNull { it.id == ev.getPointerId(index) }?.let { c ->
                    if (ev.flags and MotionEvent.FLAG_CANCELED != 0) interrompre(c, ev) else lever(c, ev, index)
                }
                if (ev.actionMasked == MotionEvent.ACTION_UP) {
                    trancherPoints(ev.eventTime, fin = true)
                    reinitialiser()
                }
                return true
            }
            MotionEvent.ACTION_CANCEL -> {
                transmettre(ev)
                (ecrivain ?: poses.firstOrNull { auBord(it.points.first().x) } ?: poses.firstOrNull())?.let { interrompre(it, ev) }
                reinitialiser()
                return true
            }
            else -> return poses.isNotEmpty()
        }
    }

    /** Un doigt ou un stylet se pose : il écrira peut-être, s'il est pour l'encre. Vrai = pris (ou avalé). */
    private fun poser(ev: MotionEvent, index: Int): Boolean {
        val type = Pointeur.de(ev.getToolType(index))
        if (type == Pointeur.STYLET || type == Pointeur.GOMME_STYLET) routage.styletVu(ev.eventTime)
        val d = decalage()
        val x = ev.getX(index) + d[0]
        val y = ev.getY(index) + d[1]
        val mm = contactMm(ev, index)
        val decision = routage.decider(type, x, y, ev.eventTime, mm)
        val doigt = type == Pointeur.DOIGT || type == Pointeur.INCONNU
        // Tout doigt peut être d'une pince, où qu'il se pose, même trop large pour écrire. Sauf la main qui tient
        // le stylet ; et en « stylet seulement », c'est l'écran du dessous qui les voit tous les deux.
        val pinceAvant = suivi.enCours
        val droit = if (doigt && !routage.styletSeulement && !routage.styletVientDePasser(ev.eventTime)) {
            suivi.poser(ev.getPointerId(index).toLong(), x, y, ev.eventTime, (couche?.width ?: 0).toFloat(), mm, routage.large(mm))
        } else {
            DroitEcrire.TOUT
        }
        if (pinceAvant && !suivi.enCours) rappel?.pinceFinie()
        return when (decision) {
            DecisionSaisie.LaisserPasser -> false
            DecisionSaisie.Ignorer -> {
                val pouce = routage.styletSeulement && mm < SuiviPince.MAIN_MM && !routage.styletVientDePasser(ev.eventTime)
                if (pouce) rappel?.contactLargeRendu()
                !pouce
            }
            is DecisionSaisie.Tracer -> {
                if (doigt && droit == DroitEcrire.RIEN) return true
                val c = Contact(rangSuivant++, ev.getPointerId(index), type, decision.outil, ev.eventTime, rapporteParCouche(decision.outil, type))
                c.sansPoint = droit == DroitEcrire.TRAIT
                suivre(c, ev, index)
                when {
                    // Le stylet écrit, quoi qu'aient déjà fait les doigts posés : c'était la main.
                    !c.doigt -> donnerLaMain(c, ev, index)
                    ecrivain != null -> Unit // un autre doigt trace déjà : on le laisse finir
                    else -> {
                        poses.add(c)
                        if (poses.size == 1) afficher(c, ev, index)
                    }
                }
                true
            }
        }
    }

    /** Deux doigts sont là pour agrandir la page, et aucun ne traçait : plus rien ne s'écrit avant qu'ils se lèvent. */
    private fun reconnaitrePince(ev: MotionEvent) {
        if (!suivi.reconnaitre()) return
        suivi.mouvement() // le départ de la pince
        annulerRendus(ev)
        trancherPoints(ev.eventTime, fin = true) // un vrai point, mis juste avant, reste
        poses.toList().forEach { abandonner(it, ev) }
    }

    /** L'écran du dessous n'aura plus ces doigts : ce qu'il croyait touché ne l'est pas. */
    private fun annulerRendus(ev: MotionEvent) {
        transmettre(ev, annuler = true)
        rendus.clear()
    }

    /**
     * Donne à l'écran du dessous ce qui arrive aux doigts qu'on lui a [rendus], comme si les autres n'étaient pas
     * là (Android partage de même un geste entre deux vues voisines).
     */
    private fun transmettre(ev: MotionEvent, annuler: Boolean = false) {
        val h = hote ?: return
        val siens = (0 until ev.pointerCount).filter { ev.getPointerId(it) in rendus }
        if (siens.isEmpty()) return
        val place = siens.indexOf(ev.actionIndex)
        fun action(seul: Int, parmi: Int) = if (siens.size == 1) seul else parmi or (place shl MotionEvent.ACTION_POINTER_INDEX_SHIFT)
        val action = when {
            annuler || ev.actionMasked == MotionEvent.ACTION_CANCEL -> MotionEvent.ACTION_CANCEL
            ev.actionMasked == MotionEvent.ACTION_MOVE || place < 0 -> MotionEvent.ACTION_MOVE
            ev.actionMasked == MotionEvent.ACTION_DOWN || ev.actionMasked == MotionEvent.ACTION_POINTER_DOWN ->
                action(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN)
            else -> action(MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP)
        }
        // Compose place les doigts d'après leur position dans l'écran : on la garde, et on ne décale que la vue.
        val ecranX = ev.rawX - ev.x
        val ecranY = ev.rawY - ev.y
        val copie = MotionEvent.obtain(
            ev.downTime, ev.eventTime, action, siens.size,
            siens.map { i -> MotionEvent.PointerProperties().also { ev.getPointerProperties(i, it) } }.toTypedArray(),
            siens.map { i ->
                MotionEvent.PointerCoords().also {
                    ev.getPointerCoords(i, it)
                    it.x = ev.getX(i) + ecranX
                    it.y = ev.getY(i) + ecranY
                }
            }.toTypedArray(),
            ev.metaState, ev.buttonState, ev.xPrecision, ev.yPrecision, ev.deviceId, ev.edgeFlags, ev.source, ev.flags,
        )
        val d = decalage()
        copie.offsetLocation(d[0] - ecranX, d[1] - ecranY)
        h.dispatchTouchEvent(copie)
        copie.recycle()
    }

    private fun afficher(c: Contact, ev: MotionEvent, index: Int) {
        if (affiche != null) annulationTrait(null)
        affiche = c
        debutTrait(ev, index, c.outil)
    }

    /**
     * Ce contact écrit, avec tous ses points depuis sa pose. Les autres (le pouce qui tient le téléphone, une
     * main posée) ne laisseront rien. Les points levés avant qu'il se pose étaient de vrais points ; ceux
     * posés après lui venaient de l'autre main.
     */
    private fun donnerLaMain(c: Contact, ev: MotionEvent, index: Int) {
        val actuel = ecrivain
        if (actuel === c || (actuel != null && (c.doigt || !actuel.doigt))) return
        // Les autres doigts ne font plus que tenir l'appareil ; et une pince n'en était pas une (c'était la main).
        if (suivi.enCours) rappel?.pinceAnnulee()
        suivi.tiennent()
        annulerRendus(ev)
        val avant = if (c.doigt) pointsEnAttente.filter { it.rang < c.rang } else emptyList()
        pointsEnAttente.clear()
        poses.clear()
        poses.add(c)
        ecrivain = c
        if (affiche !== c) afficher(c, ev, index)
        avant.forEach(::livrer)
    }

    /** Un contact se lève : la fin d'un trait, un point, ou une main qui ne faisait que se poser. */
    private fun lever(c: Contact, ev: MotionEvent, index: Int) {
        suivre(c, ev, index)
        if (paume(c, ev, index)) return abandonner(c, ev)
        if (c.bouge) donnerLaMain(c, ev, index)
        val etaitAffiche = c === affiche
        if (c === ecrivain) {
            if (etaitAffiche) finTrait(ev, index)
            liberer()
            livrer(c)
            return
        }
        // Sans avoir bougé. Seul sur l'écran, sans stylet, c'est toujours un point. Sinon un point est bref ; une
        // main reste. Et de deux touchers brefs, c'est le premier posé : l'autre main ne fait que frôler l'écran.
        poses.remove(c)
        val point = !c.sansPoint && (ev.eventTime - c.pose <= DELAI_POINT_MS || (!plusieurs && !routage.stylet.connu))
        if (etaitAffiche) {
            affiche = null
            if (point) finTrait(ev, index) else annulationTrait(ev)
            couche?.invalidate()
        }
        if (point) {
            poses.removeAll { it.rang > c.rang }
            pointsEnAttente.removeAll { it.rang > c.rang }
            pointsEnAttente.add(c)
        }
        trancherPoints(ev.eventTime)
        if (pointsEnAttente.isNotEmpty()) {
            val plusTard = ev.eventTime + DELAI_POINT_MS + 1
            couche?.postDelayed({ trancherPoints(plusTard) }, DELAI_POINT_MS + 1)
        }
    }

    /** Écrit les points en attente que plus aucun doigt posé avant eux ne peut remplacer (`fin` : tous). */
    private fun trancherPoints(temps: Long, fin: Boolean = false) {
        if (pointsEnAttente.isEmpty()) return
        val surs = pointsEnAttente.filter { p -> fin || poses.none { it.rang < p.rang && temps - it.pose <= DELAI_POINT_MS } }
        val dernier = surs.lastOrNull() ?: return
        pointsEnAttente.removeAll(surs)
        // Ceux posés avant, et toujours là, tiennent le téléphone : ils n'écriront plus sans se lever.
        poses.filter { it.rang < dernier.rang }.forEach { abandonner(it, null) }
        surs.forEach(::livrer)
    }

    /**
     * Android reprend le geste avant la fin (`ACTION_CANCEL`, `FLAG_CANCELED`) :
     * - au bord de l'écran, c'était pour lui un « retour » : trait perdu, mais signalé ;
     * - si un stylet sert, il a reconnu une paume : trait abandonné ;
     * - sinon c'est un doigt un peu large pris pour une paume : ce qui est écrit reste (« Annuler » l'enlève
     *   au besoin). Un geste à plusieurs doigts du système n'écrit rien.
     */
    private fun interrompre(c: Contact, ev: MotionEvent) {
        val depart = c.points.first()
        val seul = ev.actionMasked != MotionEvent.ACTION_CANCEL || ev.pointerCount == 1
        when {
            auBord(depart.x) -> {
                abandonner(c, ev)
                rappel?.traitReprisParAndroid(depart.y)
            }
            c.doigt && !routage.stylet.connu && seul && c.bouge && c.rapporter -> garder(c, ev)
            else -> abandonner(c, ev)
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
    private fun garder(c: Contact, ev: MotionEvent?) {
        if (c === affiche) annulationTrait(ev)
        liberer()
        livrer(c)
    }

    /** Ce contact n'écrira pas (paume, geste repris par Android) ; ce qu'il avait tracé s'efface. */
    private fun abandonner(c: Contact, ev: MotionEvent?) {
        poses.remove(c)
        if (c === ecrivain) ecrivain = null
        if (c === affiche) {
            annulationTrait(ev)
            affiche = null
            couche?.invalidate()
        }
    }

    private fun livrer(c: Contact) {
        if (c.rapporter) livrer(c.points.toList(), c.outil)
    }

    /** Rend un trait terminé (pixels de la vue hôte) au calque d'annotations. */
    protected fun livrer(trait: List<PointEcran>, outil: OutilEncre) {
        if (trait.isNotEmpty()) rappel?.traitTermine(trait, outil)
    }

    /** Plus personne n'écrit ; les doigts encore posés n'écriront plus sans se lever. */
    private fun liberer() {
        poses.clear()
        ecrivain = null
        affiche = null
        couche?.invalidate()
    }

    /** Un geste commence, ou tout s'arrête : un trait encore affiché s'efface. */
    private fun reinitialiser() {
        if (affiche != null) annulationTrait(null)
        pointsEnAttente.clear()
        plusieurs = false
        rendus.clear()
        val pinceCoupee = suivi.enCours
        suivi.oublier()
        if (pinceCoupee) rappel?.pinceFinie()
        liberer()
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
        const val IMMOBILE_DP = SuiviPince.BOUGE_DP

        /** Quand plusieurs doigts sont posés (ou qu'un stylet sert), un point ne dure pas plus que cela. */
        const val DELAI_POINT_MS = 700L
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
