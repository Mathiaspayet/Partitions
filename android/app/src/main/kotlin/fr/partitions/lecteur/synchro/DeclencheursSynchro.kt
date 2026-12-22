package fr.partitions.lecteur.synchro

import android.os.Handler
import android.os.Looper
import android.os.StatFs
import androidx.annotation.VisibleForTesting
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.appairage.ServiceAppairage
import fr.partitions.lecteur.commun.ReseauActuel
import fr.partitions.lecteur.maj.MiseAJour
import fr.partitions.lecteur.ui.bibliotheque.ServicesBibliotheque
import fr.partitions.noyau.reseau.ClientApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Ce qui lance la synchro (§12.3, cahier S2), et le point d'entrée du module :
 * - `ProcessLifecycleOwner` ON_START : l'appli passe au premier plan ;
 * - une boucle toutes les 15 minutes tant que l'appli est au premier plan (arrêtée en arrière-plan) ;
 * - la sortie du mode scène ;
 * - le bouton « Synchroniser » ([synchroniserMaintenant]) ;
 * - en plus, un travail périodique WorkManager (15 min, réseau requis), un bonus quand le système le
 *   permet : jamais « expedited », jamais au premier plan, aucune notification.
 *
 * Jamais en scène, jamais avant la fin du premier lancement (c'est l'écran « Première synchronisation »
 * qui fait le premier remplissage), jamais sans appairage.
 *
 * Les autres modules s'y adressent par `conteneur.declencheursSynchro` : [orchestrateur] (progression,
 * dernier résultat, libération de place), [appairage], [miseAJour], [effacement], [demander].
 */
class DeclencheursSynchro(private val conteneur: Conteneur) {
    @Volatile private var fabriqueClient: () -> ClientApi = { conteneur.clientApi }

    /** Place libre sur le stockage de l'appli (remplaçable dans les tests). */
    @Volatile var placeLibre: () -> Long = { StatFs(conteneur.dossiers.racine.path).availableBytes }

    private val reseau = ReseauActuel(conteneur.contexte)

    /** Le réseau en cours est-il payé au volume (données mobiles) ? Remplaçable dans les tests. */
    @Volatile var reseauFacture: () -> Boolean = reseau::facture

    val orchestrateur = OrchestrateurSynchro(conteneur, { fabriqueClient() }, { placeLibre() }, { reseauFacture() })

    val appairage = ServiceAppairage(conteneur, { fabriqueClient() })

    val miseAJour = MiseAJour(conteneur, { fabriqueClient() }, orchestrateur, { placeLibre() }, { reseauFacture() })

    val effacement = EffacementTablette(conteneur, orchestrateur)

    /** Ce que les écrans de la bibliothèque demandent à la synchro (bandeau NAS, « Tout télécharger »). */
    val bibliotheque = SynchroBibliotheque(conteneur, this)

    /** Le client du NAS : celui du conteneur, ou un autre (tests : faux NAS sur la boucle locale). */
    val client: ClientApi get() = fabriqueClient()

    @VisibleForTesting
    fun utiliserClient(client: ClientApi) {
        fabriqueClient = { client }
    }

    private val demarre = AtomicBoolean(false)
    private var boucle: Job? = null

    /** Appelé une fois au démarrage de l'appli (Conteneur.demarrer). */
    fun demarrer() {
        if (!demarre.compareAndSet(false, true)) return
        // Branché au démarrage de l'appli, donc avant le premier écran (§12.11).
        ServicesBibliotheque.brancherSynchro(conteneur, bibliotheque)
        orchestrateur.apresSynchro = { miseAJour.verifier() }
        TravailSynchro.planifier(conteneur.contexte)
        // Sortie de scène → une synchro. La mémoire passe hors scène avant les réglages (écrits juste
        // après) : on attend que les réglages le disent aussi, sinon la synchro se croirait encore en
        // scène et ne partirait pas.
        conteneur.portee.launch {
            var avant = conteneur.etatScene.modeScene.value
            conteneur.etatScene.modeScene.collect { enScene ->
                if (avant && !enScene) {
                    withTimeoutOrNull(ATTENTE_REGLAGES_MS) { conteneur.reglages.flux.first { !it.modeScene } }
                    demander()
                }
                avant = enScene
            }
        }
        surFilPrincipal {
            ProcessLifecycleOwner.get().lifecycle.addObserver(
                object : DefaultLifecycleObserver {
                    override fun onStart(owner: LifecycleOwner) {
                        demander()
                        demarrerBoucle()
                    }

                    override fun onStop(owner: LifecycleOwner) {
                        boucle?.cancel()
                        boucle = null
                    }
                },
            )
        }
        miseAJour.relire()
    }

    private fun surFilPrincipal(action: () -> Unit) {
        try {
            if (Looper.myLooper() == Looper.getMainLooper()) action() else Handler(Looper.getMainLooper()).post(action)
        } catch (e: Exception) {
            conteneur.journal("attention", "Suivi du premier plan impossible : ${e.message}")
        }
    }

    private fun demarrerBoucle() {
        boucle?.cancel()
        boucle = conteneur.portee.launch {
            while (isActive) {
                delay(INTERVALLE_MS)
                demander()
            }
        }
    }

    /**
     * Une synchro automatique, si elle est permise (premier lancement terminé, tablette reliée, hors
     * scène). Rien ne s'affiche : le résultat se lit dans [OrchestrateurSynchro.dernier]. Le module
     * lecture peut l'appeler à la fermeture d'une partie annotée (§12.3 règle 10).
     */
    fun demander(): Job = conteneur.portee.launch {
        if (permise()) orchestrateur.synchroniser()
    }

    /** Synchro automatique permise ? */
    suspend fun permise(): Boolean {
        val reglages = conteneur.reglages.actuels()
        return reglages.premierLancementTermine && !reglages.modeScene && !conteneur.etatScene.enScene &&
            withContext(conteneur.io) { orchestrateur.estAppairee() }
    }

    /**
     * Le bouton « Synchroniser » (hors scène) : synchro complète tout de suite. `memeFacture` : « Télécharger
     * maintenant », les partitions aussi alors qu'on est en données mobiles.
     */
    suspend fun synchroniserMaintenant(memeFacture: Boolean = false): ResultatSynchro = orchestrateur.synchroniser(memeFacture = memeFacture)

    companion object {
        const val INTERVALLE_MS = 15 * 60 * 1000L

        /** Délai maximal d'écriture des réglages à la sortie de scène. */
        private const val ATTENTE_REGLAGES_MS = 5_000L
    }
}
