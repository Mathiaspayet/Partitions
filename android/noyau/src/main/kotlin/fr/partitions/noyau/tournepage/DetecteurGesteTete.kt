package fr.partitions.noyau.tournepage

import kotlin.math.abs

/**
 * Geste de la tête (T4, architecture §12.7) : machine à états nourrie par la caméra frontale.
 * `echantillon(t en ms, angle en degrés ou null sans visage)` renvoie « droite » (page suivante),
 * « gauche » (page précédente) ou null. Angle positif = tête tournée vers la droite de la personne
 * (l'adaptateur Android règle le signe). Cas dans contrats/gestes_tete.json.
 */
class DetecteurGesteTete {
    companion object {
        const val SEUIL_TOURNE = 25.0
        const val SEUIL_RETOUR = 10.0
        const val MAINTIEN_MIN_MS = 150L
        const val MAINTIEN_MAX_MS = 2000L
        const val PAUSE_MS = 1000L
        const val ABSENCE_MAX_MS = 500L
        const val DROITE = "droite"
        const val GAUCHE = "gauche"
    }

    /** attente_neutre, repos, tourne, maintenu ou pause. */
    var etat: String = "attente_neutre"
        private set
    private var direction = 0
    private var debut = 0L
    private var finPause = 0L
    private var dernierT: Long? = null
    private var dernierVisage: Long? = null

    fun echantillon(t: Long, angle: Double?): String? {
        val precedent = dernierT
        if (precedent != null && t <= precedent) return null // image en retard : ignorée
        dernierT = t
        val visage = dernierVisage
        val absent = visage == null || t - visage > ABSENCE_MAX_MS
        if (absent && etat in setOf("repos", "tourne", "maintenu")) etat = "attente_neutre"
        if (angle == null) return null
        dernierVisage = t
        val valeur = abs(angle)
        val sens = if (angle > 0) 1 else -1

        if (etat == "pause") {
            if (t < finPause) return null
            etat = "attente_neutre"
        }
        when (etat) {
            "attente_neutre" -> {
                if (valeur < SEUIL_RETOUR) etat = "repos"
                return null
            }
            "repos" -> {
                if (valeur > SEUIL_TOURNE) {
                    etat = "tourne"
                    direction = sens
                    debut = t
                }
                return null
            }
            "tourne" -> {
                if (valeur > SEUIL_TOURNE && sens == direction) {
                    if (t - debut >= MAINTIEN_MIN_MS) etat = "maintenu"
                } else if (valeur > SEUIL_TOURNE) {
                    direction = sens
                    debut = t
                } else {
                    etat = "repos"
                }
                return null
            }
        }
        // maintenu
        if (t - debut > MAINTIEN_MAX_MS) {
            etat = "attente_neutre" // tête restée tournée : la personne regarde ailleurs
            return null
        }
        if (valeur > SEUIL_TOURNE && sens != direction) {
            etat = "tourne"
            direction = sens
            debut = t
            return null
        }
        if (valeur < SEUIL_RETOUR) {
            etat = "pause"
            finPause = t + PAUSE_MS
            return if (direction > 0) DROITE else GAUCHE
        }
        return null
    }
}
