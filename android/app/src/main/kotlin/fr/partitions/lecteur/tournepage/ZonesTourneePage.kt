package fr.partitions.lecteur.tournepage

import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.reglages.ZonesTactiles
import kotlin.math.abs

/**
 * Sens des zones tactiles (T1) : à gauche / à droite (par défaut) ou en haut / en bas. La page
 * suivante est toujours à droite (ou en bas), la précédente à gauche (ou en haut).
 */
enum class SensZones(val libelle: String, val explication: String) {
    HORIZONTAL("Gauche et droite", "Toucher à droite : page suivante. À gauche : page précédente."),
    VERTICAL("Haut et bas", "Toucher en bas : page suivante. En haut : page précédente."),
    ;

    companion object {
        fun lire(texte: String?): SensZones = entries.firstOrNull { it.name == texte } ?: HORIZONTAL
    }
}

/**
 * Les zones tactiles de tourne-page (T1, §12.7) : règles pures, testées sans écran. Le lecteur les
 * applique sur la page avec [zonesTourneePage] (ou avec ces fonctions s'il gère lui-même ses gestes).
 *
 * Réglages : `ReglagesAppareil.zones` (actives, largeur en %, balayage),
 * `ReglagesAppareil.pedaleSeulementEnScene`, et le sens (clé de module [CLE_SENS]).
 */
object ZonesTourneePage {
    /** Réglage du module : le sens des zones (nom de [SensZones]). */
    const val CLE_SENS = "tournepage.zones_sens"

    /** Un balayage doit parcourir au moins ce pourcentage de la largeur (ou hauteur) de l'écran. */
    const val BALAYAGE_MIN_POURCENT = 8

    /**
     * Les zones tournent-elles les pages maintenant ? Non si elles sont coupées, ni en scène avec
     * l'option « en scène, pédale seulement »… sauf tant que la pédale apprise est déconnectée
     * (indicateur allumé) : le toucher reprend alors le relais. Même règle que le lecteur
     * (`GestesLecture.zonesActives`).
     */
    fun actives(zones: ZonesTactiles, enScene: Boolean, pedaleSeulementEnScene: Boolean, pedaleDeconnectee: Boolean = false): Boolean =
        zones.actives && !(enScene && pedaleSeulementEnScene && !pedaleDeconnectee)

    /** L'action d'un toucher en (x, y) sur un écran de `largeur` × `hauteur` pixels, ou null (milieu). */
    fun actionToucher(x: Float, y: Float, largeur: Float, hauteur: Float, zones: ZonesTactiles, sens: SensZones): ActionLecture? {
        if (largeur <= 0f || hauteur <= 0f) return null
        val part = zones.largeurPourcent.coerceIn(10, 50) / 100f
        val (position, etendue) = if (sens == SensZones.HORIZONTAL) x to largeur else y to hauteur
        return when {
            position < etendue * part -> ActionLecture.PRECEDENTE
            position > etendue * (1f - part) -> ActionLecture.SUIVANTE
            else -> null
        }
    }

    /**
     * L'action d'un balayage de (dx, dy) pixels, ou null. Comme dans un livre : glisser vers la gauche
     * (ou vers le haut) montre la page suivante.
     */
    fun actionBalayage(dx: Float, dy: Float, largeur: Float, hauteur: Float, zones: ZonesTactiles, sens: SensZones): ActionLecture? {
        if (!zones.balayage) return null
        val (principal, secondaire, etendue) = if (sens == SensZones.HORIZONTAL) Triple(dx, dy, largeur) else Triple(dy, dx, hauteur)
        if (abs(principal) <= abs(secondaire)) return null
        if (abs(principal) < etendue * BALAYAGE_MIN_POURCENT / 100f) return null
        return if (principal < 0) ActionLecture.SUIVANTE else ActionLecture.PRECEDENTE
    }
}

/** Le sens des zones choisi (réglage du module, à jour). */
@Composable
fun sensZones(conteneur: Conteneur = LocalConteneur.current): SensZones {
    val texte by remember(conteneur) { conteneur.reglages.fluxModule(ZonesTourneePage.CLE_SENS, SensZones.HORIZONTAL.name) }
        .collectAsStateWithLifecycle(SensZones.HORIZONTAL.name)
    return SensZones.lire(texte)
}

/**
 * Les zones tactiles posées sur la page du lecteur : un toucher dans une zone ou un balayage envoie
 * « page suivante » ou « page précédente » sur le bus (source TOUCHER ou BALAYAGE). Rien n'est
 * consommé : un toucher déjà pris par un élément de la page (un lien de saut…) est ignoré, et le
 * milieu de l'écran reste libre pour le lecteur (afficher sa barre d'outils…).
 *
 * `actif` : faux pour couper les zones (outil d'annotation choisi…). Les réglages et la règle « en
 * scène, pédale seulement » sont appliqués ici.
 */
@Composable
fun Modifier.zonesTourneePage(actif: Boolean = true): Modifier {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val sens = sensZones(conteneur)
    val zones = reglages.zones
    val enService = actif && ZonesTourneePage.actives(zones, enScene, reglages.pedaleSeulementEnScene, pedaleDeconnectee())
    val zonesActuelles by rememberUpdatedState(zones)
    val sensActuel by rememberUpdatedState(sens)
    val pente = LocalViewConfiguration.current.touchSlop
    if (!enService) return this
    return this.pointerInput(conteneur, pente) {
        awaitEachGesture {
            val appui = awaitFirstDown(requireUnconsumed = false)
            val depart: Offset = appui.position
            var fin: Offset = depart
            var pris = false
            while (true) {
                // Passe « Final » : les éléments de la page (liens…) ont déjà pu prendre le geste.
                val evenement = awaitPointerEvent(PointerEventPass.Final)
                val doigt = evenement.changes.firstOrNull { it.id == appui.id } ?: break
                if (doigt.isConsumed) pris = true
                fin = doigt.position
                if (!doigt.pressed) break
            }
            if (pris) return@awaitEachGesture
            val dx = fin.x - depart.x
            val dy = fin.y - depart.y
            val largeur = size.width.toFloat()
            val hauteur = size.height.toFloat()
            val commande = if (abs(dx) < pente && abs(dy) < pente) {
                ZonesTourneePage.actionToucher(depart.x, depart.y, largeur, hauteur, zonesActuelles, sensActuel)
                    ?.let { CommandeLecture(it, SourceCommande.TOUCHER) }
            } else {
                ZonesTourneePage.actionBalayage(dx, dy, largeur, hauteur, zonesActuelles, sensActuel)
                    ?.let { CommandeLecture(it, SourceCommande.BALAYAGE) }
            }
            if (commande != null) conteneur.bus.emettre(commande)
        }
    }
}
