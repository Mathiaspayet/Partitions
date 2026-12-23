package fr.partitions.lecteur.commun

import kotlin.math.abs
import kotlin.math.hypot

/**
 * Ce que deux doigts viennent de faire (pixels de la vue de lecture) : leur milieu est passé de
 * (`x` − `dx`, `y` − `dy`) à (`x`, `y`), et leur écart a été multiplié par `facteur`.
 */
data class MouvementPince(val x: Float, val y: Float, val dx: Float, val dy: Float, val facteur: Float)

/** Ce que le lecteur fait d'une pince : agrandir et déplacer la page (§12.5), puis la redessiner nette. */
interface ZoomPage {
    fun bouger(mouvement: MouvementPince)

    /** Les doigts se lèvent. */
    fun finir()

    /** Ce n'était pas une pince mais la main : le stylet se pose. */
    fun annuler() = finir()
}

/** Ce que peut écrire un doigt qui se pose, selon ceux qui sont déjà là ([SuiviPince.poser]). */
enum class DroitEcrire {
    /** Un trait ou un point. */
    TOUT,

    /** Un trait seulement : les deux contacts déjà posés, qui n'ont pas bougé, sont une pince ou une main. */
    TRAIT,

    /** Rien avant de se lever : une pince est en cours. */
    RIEN,
}

/**
 * Reconnaît une pince parmi les doigts posés, pour la saisie (`SaisieParCouche`) comme pour l'écran de
 * lecture. Deux doigts posés ensemble en font une dès que le second se pose. Mais un téléphone se tient, et
 * une main s'appuie : un doigt posé tout au bord de l'écran, ou là bien avant les autres, ne compte que s'il
 * s'en va pour de bon ([BOUGE_DP]) **depuis que le dernier doigt s'est posé**. Un pouce s'écrase et roule de
 * quelques dp sans que la personne le sache : cela ne doit jamais lui prendre un trait. Un contact plus large
 * qu'un doigt ne compte jamais.
 *
 * Classe pure (sans vue), appelée sur le fil principal.
 */
class SuiviPince(private val densite: Float) {
    private class Doigt(var x: Float, var y: Float, val pose: Long, val auBord: Boolean) {
        /** Sa place quand le dernier doigt s'est posé. */
        var x0 = x
        var y0 = y

        /** Depuis quand il est à peu près au même endroit, et lequel. */
        var calme = pose
        var xCalme = x
        var yCalme = y

        /** Il ne fait sans doute que tenir l'appareil : il ne compte que s'il est [parti]. */
        var appui = auBord
        var parti = false

        /** Un autre a écrit : il ne compte plus, jusqu'à ce qu'il se lève. */
        var tient = false
        var pince = false

        /** Diamètre du contact (le plus grand vu, en millimètres ; 0 : inconnu). */
        var mm = 0f

        /** Large comme un pouce, ou comme une paume, sur un appareil où un stylet sert. */
        var large = false

        val distance get() = hypot(x - x0, y - y0)
        val bouge get() = calme > pose
    }

    private val doigts = LinkedHashMap<Long, Doigt>()
    private var reference: FloatArray? = null

    /** Une pince est là : ses doigts n'écrivent plus rien et ne tournent plus rien avant de se lever. */
    val enCours: Boolean get() = doigts.values.any { it.pince }

    /** Elle a commencé à bouger la page. Avant, c'est peut-être une main posée en deux points. */
    var enMarche = false
        private set

    /** Aucun doigt suivi. */
    val vide: Boolean get() = doigts.isEmpty()

    /**
     * Un doigt se pose. Appeler d'abord [suivre] pour les autres : leur place à cet instant est leur point de
     * départ. `mm` : diamètre du contact ; `large` : un stylet sert ici, et ce pourrait être la paume. Si une
     * pince s'avère n'être qu'une main posée, [enCours] redevient faux.
     */
    fun poser(id: Long, x: Float, y: Float, temps: Long, largeurEcran: Float, mm: Float = 0f, large: Boolean = false): DroitEcrire {
        val bord = BORD_DP * densite
        val auBord = x < bord || x > largeurEcran - bord
        val pinces = doigts.values.filter { it.pince }
        val droit = when {
            pinces.isEmpty() -> DroitEcrire.TOUT
            // Ce qui est posé depuis un bon moment et n'a jamais bougé était la main. Même si un trait commencé
            // trop tôt après elle a passé pour une pince : un contact plus large qu'un bout de doigt, resté seul
            // au même endroit, n'en attend pas un second, et les traits suivants s'écrivent.
            pinces.all { !it.bouge && temps - it.pose > DELAI_POSE_MS } &&
                (!enMarche || pinces.singleOrNull()?.let { it.mm >= DOIGT_LARGE_MM } == true) -> {
                tiennent()
                if (auBord) DroitEcrire.TRAIT else DroitEcrire.TOUT // au bord, c'est peut-être l'autre main
            }
            enMarche || pinces.size < 2 -> DroitEcrire.RIEN
            else -> DroitEcrire.TRAIT
        }
        // Une main se juge avec le contact qui arrive : deux points aussi larges l'un que l'autre n'en sont pas une.
        val autres = doigts.values.toList()
        doigts[id] = Doigt(x, y, temps, auBord).also { mesurer(it, mm, large) }
        val tenus = autres.filter { main(it) || (it.auBord && !it.bouge) }
        for (d in autres) {
            // Ce qui s'est posé avec la paume, ou avec le pouce du bord, est de la même main.
            d.appui = temps - d.calme > DELAI_POSE_MS || tenus.any { abs(it.pose - d.pose) < MEME_MAIN_MS }
            d.parti = false
            d.x0 = d.x
            d.y0 = d.y
        }
        return droit
    }

    private fun mesurer(d: Doigt, mm: Float, large: Boolean) {
        if (mm < CONTACT_IMPOSSIBLE_MM) d.mm = maxOf(d.mm, mm)
        d.large = d.large || large
    }

    fun suivre(id: Long, x: Float, y: Float, temps: Long, mm: Float = 0f, large: Boolean = false) {
        val d = doigts[id] ?: return
        d.x = x
        d.y = y
        mesurer(d, mm, large)
        val seuil = BOUGE_DP * densite
        if (d.distance > seuil) d.parti = true
        if (hypot(x - d.xCalme, y - d.yCalme) > seuil) {
            d.xCalme = x
            d.yCalme = y
            d.calme = temps
        }
    }

    /** Ce doigt se lève. Vrai si c'était le dernier d'une pince. */
    fun lever(id: Long): Boolean {
        val d = doigts.remove(id) ?: return false
        if (d.pince) reference = null
        if (enCours) return false
        enMarche = false
        return d.pince
    }

    /** Un trait est en cours : tous les doigts posés ne font que tenir l'appareil, jusqu'à ce qu'ils se lèvent. */
    fun tiennent() {
        doigts.values.forEach {
            it.tient = true
            it.pince = false
        }
        enMarche = false
        reference = null
    }

    fun dansPince(id: Long): Boolean = doigts[id]?.pince == true

    fun oublier() {
        doigts.clear()
        enMarche = false
        reference = null
    }

    /** Une main : plus large qu'un doigt, et que tous les autres contacts (un appareil peut mesurer trop grand). */
    private fun main(d: Doigt) = d.mm >= MAIN_MM && doigts.values.none { it !== d && it.mm * 1.5f > d.mm }

    /** Vrai si une pince vient de commencer (ou si un doigt revient dans celle où il n'en restait qu'un). */
    fun reconnaitre(): Boolean {
        if (doigts.values.count { it.pince } >= 2) return false
        val candidats = doigts.values.filter { it.pince || (!it.tient && (it.parti || !it.appui) && !main(it)) }
        // Quand un stylet sert, deux contacts larges sont d'abord la main : une pince s'ils s'en vont tous les deux.
        val actifs = if (candidats.all { it.large }) candidats.filter { it.pince || it.parti } else candidats
        if (actifs.size < 2) return false
        actifs.forEach { it.pince = true }
        reference = null
        return true
    }

    /**
     * Page agrandie : un seul doigt s'en va, les autres tiennent l'appareil. Il déplace la page, comme s'il
     * était seul. Vrai si cela vient de commencer. À demander après [reconnaitre].
     */
    fun reconnaitreGlissement(): Boolean {
        if (enCours || doigts.size < 2) return false
        val d = doigts.values.singleOrNull { it.parti && !it.tient }?.takeUnless { it.large || main(it) } ?: return false
        d.pince = true
        enMarche = true
        reference = null
        return true
    }

    /**
     * Ce doigt a bougé : c'est lui qui écrit ? Pas s'il ne fait que rouler pendant qu'un autre est là. Et si un
     * autre part en même temps que lui, c'est peut-être une pince : on attend un peu, rien n'est perdu.
     */
    fun peutTracer(id: Long): Boolean {
        val d = doigts[id] ?: return true
        val autres = doigts.values.filter { it !== d && !it.tient }
        if (autres.isEmpty()) return true
        if (d.appui && !d.parti) return false
        return d.distance > TRACE_SUR_DP * densite || autres.none { it.distance > DOUTE_DP * densite && !main(it) }
    }

    /** Ce doigt suivi n'est pas d'une pince, et tous les autres ne font que tenir l'appareil. */
    fun seul(id: Long): Boolean =
        doigts[id]?.pince == false && doigts.all { (autre, d) -> autre == id || d.tient || (d.appui && !d.parti) }

    /** Un doigt trace déjà avec un outil : ce n'est plus une pince. */
    fun trace(): Boolean = doigts.any { (id, d) -> d.bouge && !d.pince && !d.tient && peutTracer(id) }

    /** Le mouvement depuis le dernier appel (null : aucun, ou un doigt vient de se poser ou de se lever). */
    fun mouvement(): MouvementPince? {
        val d = doigts.values.filter { it.pince }.take(2)
        if (d.isEmpty()) return null
        // Une main posée en deux points ne fait pas trembler la page ; au-delà, rien du mouvement n'est perdu.
        if (d.any { it.distance > MARCHE_DP * densite }) enMarche = true
        if (!enMarche && reference != null) return null
        val x = d.map { it.x }.average().toFloat()
        val y = d.map { it.y }.average().toFloat()
        val ecart = if (d.size == 2) hypot(d[0].x - d[1].x, d[0].y - d[1].y) else 0f
        val avant = reference
        reference = floatArrayOf(x, y, ecart)
        if (avant == null) return null
        // Deux doigts qui se touchent presque : leur écart ne veut plus rien dire.
        val mini = ECART_MIN_DP * densite
        val facteur = if (ecart > mini && avant[2] > mini) ecart / avant[2] else 1f
        if (x == avant[0] && y == avant[1] && facteur == 1f) return null
        return MouvementPince(x, y, x - avant[0], y - avant[1], facteur)
    }

    companion object {
        /** Un doigt qui s'éloigne moins que cela ne fait que tenir l'appareil. Aussi le seuil d'un trait. */
        const val BOUGE_DP = 10f

        /** Largeur du bord de l'écran où se pose le pouce de la main qui tient l'appareil. */
        const val BORD_DP = 32f

        /** Un doigt immobile, posé depuis plus longtemps que cela avant l'autre, est une main posée. */
        const val DELAI_POSE_MS = 700L

        /** À partir de cette largeur, ce n'est plus un pouce mais une main. */
        const val MAIN_MM = 18f

        /** Plus large qu'un bout de doigt : un pouce à plat, ou le bord d'une main. */
        private const val DOIGT_LARGE_MM = 11f

        /** Au-delà, l'appareil mesure mal : aucune main ne fait cette taille, on ne s'y fie pas. */
        const val CONTACT_IMPOSSIBLE_MM = 100f

        /** La page ne suit une pince qu'après cela (elle rattrape alors les doigts). */
        private const val MARCHE_DP = 6f

        /** Un autre doigt qui a bougé de cela part peut-être aussi (une pince)… */
        private const val DOUTE_DP = 2f

        /** … mais à cette distance, celui qui trace écrit. */
        private const val TRACE_SUR_DP = 24f

        /** Des contacts posés à moins que cela l'un de l'autre sont de la même main. */
        private const val MEME_MAIN_MS = 150L

        private const val ECART_MIN_DP = 16f
    }
}
