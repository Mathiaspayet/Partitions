package fr.partitions.lecteur.synchro

import fr.partitions.noyau.synchro.IssueSynchro
import java.time.Instant

/** Les grandes étapes d'une synchro, dans l'ordre (§12.3 règle 2), pour la barre de progression. */
enum class EtapeSynchro(val texte: String) {
    CONNEXION("Connexion au NAS…"),
    ENVOI("Envoi des modifications de la tablette…"),
    TIRAGE("Réception des fiches, setlists et annotations…"),
    RECUES("Envoi des partitions reçues sur la tablette…"),
    FICHIERS("Téléchargement des partitions…"),
    MINIATURES("Préparation des vignettes…"),
}

/**
 * Où en est la synchro en cours (lu par l'écran « Première synchronisation » et l'état de la synchro).
 * `faits` / `total` : l'avancement dans l'étape (0 / 0 quand on ne sait pas le mesurer).
 */
data class Progression(
    val enCours: Boolean = false,
    val etape: EtapeSynchro? = null,
    val faits: Long = 0,
    val total: Long = 0,
) {
    /** De 0 à 1, ou null si l'étape ne se mesure pas. */
    val fraction: Float?
        get() = if (total > 0) (faits.toFloat() / total).coerceIn(0f, 1f) else null
}

/**
 * Les partitions que la synchro a laissées au NAS pour ne pas consommer un forfait (§12.4) : leur nombre et
 * leur taille, pour que la personne décide en sachant ce que coûterait « Télécharger maintenant ».
 */
data class AttenteWifi(val partitions: Int, val octets: Long)

/**
 * Le résultat d'une synchro, vu par l'appli.
 *
 * - `issue` : celle du moteur du noyau ;
 * - `message` : un texte prêt à afficher (ce qui s'est passé puis ce qu'on peut faire), ou null ;
 * - `appairee` : faux si la tablette n'est pas encore reliée au NAS (rien n'a été tenté) ;
 * - `fichiersManquants` : les partitions du périmètre pas encore sur la tablette ;
 * - `placeManquante` : en octets, si les téléchargements se sont arrêtés faute de place ;
 * - `attenteWifi` : ce qui attend le Wi-Fi, si la synchro s'est faite en données mobiles.
 */
data class ResultatSynchro(
    val issue: IssueSynchro,
    val quand: Instant,
    val message: String? = null,
    val appairee: Boolean = true,
    val fichiersManquants: Int = 0,
    val placeManquante: Long? = null,
    val attenteWifi: AttenteWifi? = null,
)
