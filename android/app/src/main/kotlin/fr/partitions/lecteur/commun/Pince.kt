package fr.partitions.lecteur.commun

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
}

/**
 * Reconnaît une pince parmi les doigts posés, pour la saisie (`SaisieParCouche`) comme pour l'écran de
 * lecture. Deux doigts posés ensemble en font une dès que le second se pose. Mais un téléphone se tient, et
 * une main s'appuie : un doigt qui ne bouge pas ne compte pas s'il est tout au bord de l'écran, ou s'il était
 * là bien avant les autres. Il compte dès qu'il bouge.
 *
 * Classe pure (sans vue), appelée sur le fil principal.
 */
class SuiviPince(private val densite: Float) {
    private class Doigt(val id: Long, val x0: Float, val y0: Float, val pose: Long, val auBord: Boolean) {
        var x = x0
        var y = y0
        var bouge = false
        var tient = false
        var pince = false
    }

    private val doigts = LinkedHashMap<Long, Doigt>()
    private var reference: FloatArray? = null

    /** Une pince est en cours : plus rien ne s'écrit, plus rien ne tourne jusqu'à ce que ses doigts se lèvent. */
    val enCours: Boolean get() = doigts.values.any { it.pince }

    /** Aucun doigt suivi. */
    val vide: Boolean get() = doigts.isEmpty()

    fun poser(id: Long, x: Float, y: Float, temps: Long, largeurEcran: Float) {
        val bord = BORD_DP * densite
        doigts[id] = Doigt(id, x, y, temps, auBord = x < bord || x > largeurEcran - bord)
        reference = null
    }

    fun suivre(id: Long, x: Float, y: Float) {
        val d = doigts[id] ?: return
        d.x = x
        d.y = y
        if (hypot(x - d.x0, y - d.y0) > POSE_DP * densite) d.bouge = true
    }

    /** Ce doigt se lève. Vrai si c'était le dernier d'une pince. */
    fun lever(id: Long): Boolean {
        val d = doigts.remove(id) ?: return false
        reference = null
        return d.pince && !enCours
    }

    /** Un trait est en cours : tous les doigts posés ne font que tenir l'appareil, jusqu'à ce qu'ils se lèvent. */
    fun tiennent() = doigts.values.forEach {
        it.tient = true
        it.pince = false
    }

    fun dansPince(id: Long): Boolean = doigts[id]?.pince == true

    fun oublier() {
        doigts.clear()
        reference = null
    }

    /** Vrai si une pince vient de commencer (ou si un doigt de plus la rejoint). */
    fun reconnaitre(): Boolean {
        val dernier = doigts.values.maxOfOrNull { it.pose } ?: return false
        val actifs = doigts.values.filter { d -> d.pince || (!d.tient && (d.bouge || !(d.auBord || dernier - d.pose > DELAI_POSE_MS))) }
        if (actifs.size < 2 || actifs.all { it.pince }) return false
        actifs.forEach { it.pince = true }
        reference = null
        return true
    }

    /** Le mouvement depuis le dernier appel (null : aucun, ou un doigt vient de se poser ou de se lever). */
    fun mouvement(): MouvementPince? {
        val d = doigts.values.filter { it.pince }.take(2)
        if (d.isEmpty()) return null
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
        /** Un doigt qui s'éloigne moins que cela de son point de départ ne fait que tenir l'appareil. */
        const val POSE_DP = 4f

        /** Largeur du bord de l'écran où se pose le pouce de la main qui tient l'appareil. */
        const val BORD_DP = 32f

        /** Un doigt immobile, posé depuis plus longtemps que cela avant l'autre, est une main posée. */
        const val DELAI_POSE_MS = 700L

        private const val ECART_MIN_DP = 16f
    }
}
