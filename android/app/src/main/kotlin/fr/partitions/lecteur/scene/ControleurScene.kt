package fr.partitions.lecteur.scene

import android.app.NotificationManager
import android.content.Context
import fr.partitions.lecteur.Conteneur
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.concurrent.atomic.AtomicBoolean

/**
 * « Ne pas déranger » d'Android (le filtre des interruptions), derrière une interface pour que les
 * tests vérifient chaque étape sans toucher au téléphone.
 */
interface NePasDeranger {
    /** L'accès a-t-il été accordé (premier lancement ou réglages) ? Il n'est JAMAIS demandé en scène. */
    fun accesAccorde(): Boolean

    /** Filtre actuel (`NotificationManager.INTERRUPTION_FILTER_*`, 0 si inconnu). */
    fun filtreActuel(): Int

    fun changerFiltre(filtre: Int)
}

/** Le vrai « Ne pas déranger » (NotificationManager). */
class NePasDerangerAndroid(contexte: Context) : NePasDeranger {
    private val notifications = contexte.getSystemService(NotificationManager::class.java)

    override fun accesAccorde(): Boolean = notifications?.isNotificationPolicyAccessGranted == true

    override fun filtreActuel(): Int = notifications?.currentInterruptionFilter ?: NotificationManager.INTERRUPTION_FILTER_UNKNOWN

    override fun changerFiltre(filtre: Int) {
        notifications?.setInterruptionFilter(filtre)
    }
}

/**
 * Le mode scène (§12.10, L7, règle d'or 6 « sur scène, rien ne doit surprendre »). Seul ce module
 * fait entrer et sortir de scène ; tout le monde lit `conteneur.etatScene.modeScene`.
 *
 * - [entrer] : `modeScene = true` (mémoire, puis DataStore : la synchro s'arrête au lot suivant, aucun
 *   message ni dialogue n'est plus montré), puis « Ne pas déranger » si l'option est choisie ET que
 *   l'accès a été accordé : le filtre actuel est d'abord mémorisé dans DataStore, puis passé à
 *   `INTERRUPTION_FILTER_NONE`. Sans accès, on entre quand même en scène, sans aucune fenêtre.
 * - [sortir] : le filtre mémorisé est remis, puis `modeScene = false` (la synchro reprend : le module
 *   synchro tente une synchro à la sortie de scène).
 * - [demarrer] (une fois au lancement de l'appli) : si l'appli s'était arrêtée en pleine scène
 *   (plantage), la scène continue si elle a commencé il y a moins de [DUREE_MAX_SCENE] : les
 *   notifications sont coupées de nouveau tout de suite (sans fenêtre : l'accès a été accordé avant),
 *   le filtre d'avant la scène restant mémorisé ; au-delà (le lendemain, par exemple), le filtre est
 *   remis et on sort de scène, pour que la synchro ne reste pas arrêtée.
 * - [noterPlace] : la place lue en scène ([PlaceScene]) est gardée dans DataStore ([CLE_PLACE]), au
 *   plus une écriture toutes les 3 s, pour que la bibliothèque propose « Reprendre » après un arrêt ;
 *   effacée à la sortie de scène.
 *
 * Un autre module qui appellerait directement `etatScene.entrer()` ou `sortir()` déclenche les mêmes
 * effets (le contrôleur suit `modeScene`).
 */
class ControleurScene(
    private val conteneur: Conteneur,
    private val nePasDeranger: NePasDeranger = NePasDerangerAndroid(conteneur.contexte),
) {
    companion object {
        /** Réglage du module : heure d'entrée en scène (ms depuis 1970), pour la reprise après plantage. */
        const val CLE_ENTREE = "scene.entree_ms"

        /** Réglage du module : la place lue en scène ([PlaceScene] en JSON), pour « Reprendre » après un arrêt. */
        const val CLE_PLACE = "scene.place"

        /** Délai avant d'écrire la place lue (le même que pour la position de lecture, L11). */
        const val DELAI_PLACE_MS = 3_000L

        /** Au-delà, une scène restée ouverte après un plantage est terminée au lancement suivant. */
        val DUREE_MAX_SCENE: Duration = Duration.ofHours(6)

        /** Une setlist de concert datée du jour propose d'entrer en scène (§12.10). */
        fun proposerPourSetlist(type: String, date: LocalDate?, aujourdHui: LocalDate): Boolean = type == "concert" && date == aujourdHui
    }

    private val verrou = Mutex()
    private val verrouPlace = Mutex()
    private var demarre = false

    // La place lue en scène : en attente d'écriture (délai de 3 s), et la dernière écrite.
    private val gardePlace = Any()
    private var placeEnAttente: PlaceScene? = null
    private var placeEcrite: PlaceScene? = null
    private var minuteurPlace: Job? = null
    private val epinglageDemande = AtomicBoolean(false)

    /** Vrai quand « Ne pas déranger » a été coupé par CE processus (et pas encore remis). */
    @Volatile
    var nePasDerangerApplique: Boolean = false
        private set

    /** Vrai quand le journal a déjà dit « sans Ne pas déranger » pour cette entrée en scène. */
    @Volatile
    private var sansAccesSignale = false

    private val etatScene get() = conteneur.etatScene

    /**
     * Vrai une seule fois après [entrer] : l'épinglage de l'écran (pour lequel Android affiche une
     * confirmation) ne se fait qu'au moment où la personne entre en scène, jamais après une relance
     * de l'appli en pleine scène (rien ne doit surprendre).
     */
    fun prendreDemandeEpinglage(): Boolean = epinglageDemande.getAndSet(false)

    /** Entre en scène (bouton du lecteur, proposition d'une setlist de concert). */
    suspend fun entrer() {
        if (!etatScene.enScene) conteneur.journal("info", "Entrée en mode scène.")
        epinglageDemande.set(true)
        etatScene.entrer()
        conteneur.reglages.ecrireModule(CLE_ENTREE, conteneur.horloges.maintenant().toEpochMilli().toString())
        appliquerNePasDeranger()
    }

    /** Sort de scène (appui long sur « Quitter la scène »). */
    suspend fun sortir() {
        epinglageDemande.set(false)
        restaurerNePasDeranger()
        if (etatScene.enScene) conteneur.journal("info", "Sortie du mode scène.")
        etatScene.sortir()
        conteneur.reglages.ecrireModule(CLE_ENTREE, null)
        effacerPlace()
    }

    /**
     * Au lancement de l'appli, après `etatScene.charger()` (le Conteneur l'appelle dans `demarrer()`).
     * Une seule fois.
     */
    suspend fun demarrer() {
        if (demarre) return
        demarre = true
        if (etatScene.enScene) {
            val entree = conteneur.reglages.fluxModule(CLE_ENTREE, "").first().toLongOrNull()
            val maintenant = conteneur.horloges.maintenant()
            if (entree != null && Duration.between(Instant.ofEpochMilli(entree), maintenant) > DUREE_MAX_SCENE) {
                // Scène oubliée (le lendemain…) : les notifications reviennent comme avant, la synchro reprend.
                restaurerNePasDeranger()
                conteneur.journal("info", "Appli relancée longtemps après une entrée en scène : mode scène terminé.")
                etatScene.sortir()
                conteneur.reglages.ecrireModule(CLE_ENTREE, null)
                effacerPlace()
            } else {
                // Arrêt en plein concert : la scène continue, et les notifications sont coupées de nouveau
                // tout de suite, sans attendre qu'une partition soit rouverte. Aucune fenêtre : l'accès
                // a été accordé avant (sinon, une ligne au journal). Le filtre d'avant reste mémorisé.
                conteneur.journal("attention", "Appli relancée en pleine scène : la scène continue.")
                if (conteneur.reglages.actuels().nePasDerangerEnScene) appliquerNePasDeranger() else restaurerNePasDeranger()
            }
        } else {
            if (conteneur.reglages.actuels().filtreNePasDeranger != null) {
                // Un filtre mémorisé sans scène (arrêt au mauvais moment) : on le remet aussi.
                restaurerNePasDeranger()
            }
            // Une place restée d'une scène finie (arrêt au mauvais moment) : plus rien à reprendre.
            if (conteneur.reglages.fluxModule(CLE_PLACE, "").first().isNotEmpty()) effacerPlace()
        }
        // Les changements de scène faits ailleurs ont les mêmes effets.
        conteneur.portee.launch {
            etatScene.modeScene.drop(1).collect { enScene ->
                if (enScene) appliquerNePasDeranger() else restaurerNePasDeranger()
            }
        }
    }

    /** Ce que DataStore dit de la place lue en scène (`place` null : rien à reprendre). */
    data class PlaceGardee(val place: PlaceScene?)

    /**
     * La place lue pendant la scène en cours ; null : pas encore relue (jamais confondu avec « rien à
     * reprendre »). Gardée en mémoire, et relue avant que la scène reprenne ([chargerPlace]) : le repère
     * « Mode scène » s'affiche tout de suite avec son bouton « Reprendre ».
     */
    val place: StateFlow<PlaceGardee?> by lazy {
        conteneur.reglages.fluxModule(CLE_PLACE, "").map { PlaceGardee(PlaceScene.lire(it)) }.stateIn(conteneur.portee, SharingStarted.Eagerly, null)
    }

    /** Au lancement, AVANT `etatScene.charger()` : quand la scène reprend, sa place est déjà connue. */
    suspend fun chargerPlace() {
        place.first { it != null }
    }

    /**
     * Le lecteur affiche une nouvelle place en scène : elle est écrite [DELAI_PLACE_MS] après le
     * dernier changement (tourner dix pages ne fait qu'une écriture). Rien hors scène.
     */
    fun noterPlace(place: PlaceScene) {
        if (!etatScene.enScene) return
        synchronized(gardePlace) {
            if (place == placeEnAttente || (placeEnAttente == null && place == placeEcrite)) return
            placeEnAttente = place
            minuteurPlace?.cancel()
            minuteurPlace = conteneur.portee.launch {
                delay(DELAI_PLACE_MS)
                ecrirePlace()
            }
        }
    }

    /** Écrit tout de suite la place en attente (le lecteur se ferme). */
    fun enregistrerPlace() {
        if (synchronized(gardePlace) { placeEnAttente } == null) return
        conteneur.portee.launch { ecrirePlace() }
    }

    private suspend fun ecrirePlace() = verrouPlace.withLock {
        val p = synchronized(gardePlace) { placeEnAttente.also { placeEnAttente = null } } ?: return@withLock
        // Sortie de scène entre-temps : la place n'a plus lieu d'être (sortir() l'efface après nous).
        if (!etatScene.enScene) return@withLock
        try {
            conteneur.reglages.ecrireModule(CLE_PLACE, p.encoder())
            synchronized(gardePlace) { placeEcrite = p }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            conteneur.journal("attention", "Mode scène : la place lue n'a pas pu être gardée (${e.message}).")
        }
    }

    private suspend fun effacerPlace() = verrouPlace.withLock {
        synchronized(gardePlace) {
            minuteurPlace?.cancel()
            placeEnAttente = null
            placeEcrite = null
        }
        conteneur.reglages.ecrireModule(CLE_PLACE, null)
    }

    /** Le lecteur s'affiche en scène : coupe les notifications si ce n'est pas déjà fait (après une relance). */
    suspend fun assurerNePasDeranger() {
        if (etatScene.enScene && !nePasDerangerApplique) appliquerNePasDeranger()
    }

    /** Coupe les notifications (si l'option et l'accès le permettent), en mémorisant le filtre d'avant. */
    suspend fun appliquerNePasDeranger() = verrou.withLock {
        val reglages = conteneur.reglages.actuels()
        if (!reglages.nePasDerangerEnScene) return@withLock
        if (!nePasDeranger.accesAccorde()) {
            // Pas d'accès : on n'ouvre surtout aucune fenêtre ; la scène se passe sans. Le lecteur
            // redemande à chaque affichage : une seule ligne au journal par entrée en scène.
            if (!sansAccesSignale) {
                conteneur.journal("info", "Mode scène sans « Ne pas déranger » : l'accès n'a pas été accordé.")
                sansAccesSignale = true
            }
            return@withLock
        }
        try {
            if (reglages.filtreNePasDeranger == null) {
                val actuel = nePasDeranger.filtreActuel()
                if (actuel !in NotificationManager.INTERRUPTION_FILTER_ALL..NotificationManager.INTERRUPTION_FILTER_ALARMS) {
                    conteneur.journal("attention", "« Ne pas déranger » : filtre actuel inconnu ($actuel), on n'y touche pas.")
                    return@withLock
                }
                // D'abord mémoriser (DataStore), ensuite seulement changer : rien ne se perd si l'appli s'arrête.
                conteneur.reglages.modifier { it.copy(filtreNePasDeranger = actuel) }
            }
            nePasDeranger.changerFiltre(NotificationManager.INTERRUPTION_FILTER_NONE)
            nePasDerangerApplique = true
        } catch (e: Exception) {
            conteneur.journal("erreur", "« Ne pas déranger » n'a pas pu être activé : ${e.message}")
        }
    }

    /** Remet le filtre mémorisé (rien s'il n'y en a pas). */
    suspend fun restaurerNePasDeranger() = verrou.withLock {
        val memorise = conteneur.reglages.actuels().filtreNePasDeranger
        nePasDerangerApplique = false
        sansAccesSignale = false
        if (memorise == null) return@withLock
        try {
            if (nePasDeranger.accesAccorde()) {
                nePasDeranger.changerFiltre(memorise)
            } else {
                conteneur.journal("attention", "« Ne pas déranger » : l'accès a été retiré, le filtre n'a pas pu être remis.")
            }
        } catch (e: Exception) {
            conteneur.journal("erreur", "« Ne pas déranger » n'a pas pu être remis comme avant : ${e.message}")
        }
        conteneur.reglages.modifier { it.copy(filtreNePasDeranger = null) }
    }

    /** Aujourd'hui, à l'heure de la tablette. */
    fun aujourdHui(zone: ZoneId = ZoneId.systemDefault()): LocalDate = conteneur.horloges.maintenant().atZone(zone).toLocalDate()
}
