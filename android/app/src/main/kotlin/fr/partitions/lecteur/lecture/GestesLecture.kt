package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.reglages.ZonesTactiles
import kotlin.math.abs

/** Ce que fait un geste du doigt sur la page. */
sealed interface GesteLecture {
    /** Tourner la page (zone tactile ou balayage). */
    data class Tourner(val action: ActionLecture, val balayage: Boolean) : GesteLecture

    /** Un toucher au milieu : montrer ou cacher la barre d'outils. */
    data object Barre : GesteLecture

    /** Rien (glissement trop court, trop vertical…). */
    data object Rien : GesteLecture
}

/**
 * Les gestes du doigt sur la page (T1, §12.7), règles pures testées sans écran :
 * - un toucher dans la bande de gauche (largeur réglable, 30 % par défaut) : page précédente ; à
 *   droite : page suivante ; au milieu : la barre d'outils. Avec le sens « haut et bas » (réglage du
 *   module tourne-page, [CLE_SENS_ZONES]) : en haut la précédente, en bas la suivante ;
 * - un balayage (au moins 8 % de l'écran dans le sens des zones, nettement plus dans ce sens que dans
 *   l'autre) : vers la gauche (ou vers le haut), page suivante, comme dans un livre ;
 * - zones coupées (réglage, ou « en scène, pédale seulement » tant que la pédale est connectée) : les
 *   bandes ne font plus rien (un doigt qui frôle le bord de l'écran sur scène ne fait rien surgir) ;
 *   le milieu montre la barre.
 *
 * Les liens de saut passent avant (voir [LienSaut.touche]).
 */
object GestesLecture {
    const val BALAYAGE_MIN_POURCENT = 8

    /** Réglage du module tourne-page : sens des zones, « HORIZONTAL » (défaut) ou « VERTICAL ». */
    const val CLE_SENS_ZONES = "tournepage.zones_sens"

    /** Le sens des zones est-il « haut et bas » ? */
    fun vertical(sens: String?): Boolean = sens == "VERTICAL"

    /**
     * Les zones tournent-elles les pages maintenant ? Pas si elles sont coupées, ni en scène avec
     * « pédale seulement »… sauf tant que la pédale apprise est déconnectée (indicateur allumé) : le
     * toucher reprend alors le relais, le temps de la rallumer (aide « La pédale »).
     */
    fun zonesActives(zones: ZonesTactiles, enScene: Boolean, pedaleSeulementEnScene: Boolean, pedaleDeconnectee: Boolean = false): Boolean =
        zones.actives && !(enScene && pedaleSeulementEnScene && !pedaleDeconnectee)

    /** Un toucher en (`x`, `y`) sur une page de `largeur` × `hauteur` pixels. */
    fun toucher(
        x: Float,
        y: Float,
        largeur: Float,
        hauteur: Float,
        zones: ZonesTactiles,
        actives: Boolean,
        vertical: Boolean = false,
    ): GesteLecture {
        val (position, etendue) = if (vertical) y to hauteur else x to largeur
        if (etendue <= 0f) return GesteLecture.Barre
        val bande = etendue * zones.largeurPourcent.coerceIn(10, 50) / 100f
        return when {
            position < bande -> if (actives) GesteLecture.Tourner(ActionLecture.PRECEDENTE, balayage = false) else GesteLecture.Rien
            position > etendue - bande -> if (actives) GesteLecture.Tourner(ActionLecture.SUIVANTE, balayage = false) else GesteLecture.Rien
            else -> GesteLecture.Barre
        }
    }

    /** Un glissement de (`dx`, `dy`) pixels. */
    fun glisser(
        dx: Float,
        dy: Float,
        largeur: Float,
        hauteur: Float,
        zones: ZonesTactiles,
        actives: Boolean,
        vertical: Boolean = false,
    ): GesteLecture {
        val (principal, secondaire, etendue) = if (vertical) Triple(dy, dx, hauteur) else Triple(dx, dy, largeur)
        if (!actives || !zones.balayage || etendue <= 0f) return GesteLecture.Rien
        if (abs(principal) <= abs(secondaire) * 1.5f) return GesteLecture.Rien
        if (abs(principal) < etendue * BALAYAGE_MIN_POURCENT / 100f) return GesteLecture.Rien
        return GesteLecture.Tourner(if (principal < 0) ActionLecture.SUIVANTE else ActionLecture.PRECEDENTE, balayage = true)
    }
}
