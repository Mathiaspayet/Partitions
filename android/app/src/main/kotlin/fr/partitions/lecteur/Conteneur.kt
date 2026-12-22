package fr.partitions.lecteur

import android.content.Context
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.preferencesDataStoreFile
import fr.partitions.lecteur.annotations.Fabriques
import fr.partitions.lecteur.commun.Appareil
import fr.partitions.lecteur.commun.BusCommandes
import fr.partitions.lecteur.commun.EtatScene
import fr.partitions.lecteur.commun.GardienScene
import fr.partitions.lecteur.commun.HorlogesAndroid
import fr.partitions.lecteur.commun.Pannes
import fr.partitions.lecteur.commun.Partages
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.ReseauActuel
import fr.partitions.lecteur.commun.RecepteurTouches
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.DepotRoom
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.donnees.EcrituresLocales
import fr.partitions.lecteur.donnees.LectureBibliotheque
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.lecteur.pdf.MoteurPdfAndroid
import fr.partitions.lecteur.reglages.CoffreJeton
import fr.partitions.lecteur.reglages.Reglages
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.scene.ControleurScene
import fr.partitions.lecteur.synchro.DeclencheursSynchro
import fr.partitions.lecteur.tournepage.RecepteurPedale
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.synchro.Horloges
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Response
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicBoolean

/**
 * La « boîte à outils » de l'appli : un seul exemplaire de chaque service, créé une fois par
 * [AppliPartitions] (injection à la main, sans bibliothèque). Un écran l'obtient par
 * `LocalConteneur.current` ; une classe le reçoit en paramètre.
 *
 * Règles :
 * - écrire un objet synchronisable : TOUJOURS par [ecritures] (jamais un DAO directement) ;
 * - lire pour l'interface : [bibliotheque] (des Flow) ;
 * - un module qui a besoin d'un nouveau service le crée dans SON paquet (par exemple une classe qui
 *   reçoit le Conteneur) ; on n'ajoute ici que ce qui est partagé par plusieurs modules.
 *
 * Les tests en fabriquent un avec une base en mémoire (voir `ConteneurEssai` dans src/test).
 */
class Conteneur(
    val contexte: Context,
    val base: BaseLecteur,
    val reglages: Reglages,
    val coffre: CoffreJeton,
    val moteurPdf: MoteurPdf,
    val dossiers: Dossiers,
    val horloges: Horloges,
    /** Portée longue (celle de l'application) pour les travaux qui survivent aux écrans. */
    val portee: CoroutineScope,
    val io: CoroutineDispatcher = Dispatchers.IO,
    val versionCode: Long = BuildConfig.VERSION_CODE.toLong(),
    val versionNom: String = BuildConfig.VERSION_NAME,
) {
    /** Le dépôt du moteur de synchro (Room). */
    val depot = DepotRoom(base) { horloges.maintenant() }

    /** L'API d'écriture locale : TOUTE modification d'un objet synchronisable passe par ici. */
    val ecritures = EcrituresLocales(depot, horloges, io)

    /** Les lectures pour l'interface (Flow). */
    val bibliotheque = LectureBibliotheque(base, dossiers)

    /** Commandes de lecture : le tourne-page émet, le lecteur écoute. */
    val bus = BusCommandes()

    /** Mode scène : le module `scene` écrit, tout le monde lit. */
    val etatScene = EtatScene(reglages)

    /** Entrée et sortie de scène, « Ne pas déranger » (module `scene`) ; le lecteur et les setlists s'en servent. */
    val scene: ControleurScene by lazy { ControleurScene(this) }

    /** Messages et fenêtres : retenus en scène. */
    val gardien = GardienScene(etatScene) { niveau, message -> journal(niveau, message) }

    /** Fichiers partagés vers l'appli, en attente du module `imports`. */
    val partages = Partages()

    /** Écran demandé de l'extérieur (lien d'appairage, partage reçu) : la navigation y va puis remet null. */
    val navigationDemandee = MutableStateFlow<Any?>(null)

    /** Les réglages, toujours disponibles sans attendre (valeurs par défaut le temps de la première lecture). */
    val reglagesActuels: StateFlow<ReglagesAppareil> = reglages.flux.stateIn(portee, SharingStarted.Eagerly, ReglagesAppareil())

    /**
     * Client de l'API du NAS (noyau). L'en-tête X-Version-App part avec chaque requête authentifiée (§6.1) ;
     * l'identifiant du réseau actif refait la preuve d'identité quand la tablette change de réseau (§6.6).
     */
    val clientApi: ClientApi by lazy {
        val http = OkHttpClient.Builder().addInterceptor(EnTeteVersionApp(versionCode)).build()
        val reseau = ReseauActuel(contexte)
        ClientApi(
            adresses = { depot.etat().adresses },
            jeton = { coffre.jeton() },
            appareil = { reglagesActuels.value.appareilUuid ?: runBlocking { reglages.actuels().appareilUuid } },
            base = http,
            reseau = reseau::identifiant,
        )
    }

    /** Touches avant Compose (module `tournepage`). */
    val recepteurTouches: RecepteurTouches by lazy { RecepteurPedale(this) }

    /** Nettoyage e-ink (module `annotations`). */
    val rafraichisseur: Rafraichisseur by lazy { Fabriques.rafraichisseur(this) }

    /** Une saisie au stylet par écran de lecture (module `annotations`). */
    fun nouvelleSaisie(): SaisieEncre = Fabriques.saisie(this)

    /** Déclencheurs de la synchro (module `synchro`). */
    val declencheursSynchro: DeclencheursSynchro by lazy { DeclencheursSynchro(this) }

    /** Note au journal local (envoyé au NAS par la synchro), sans bloquer l'appelant. */
    fun journal(niveau: String, message: String) {
        portee.launch(io) {
            try {
                depot.journal(niveau, message)
            } catch (e: Throwable) {
                // Le journal ne doit jamais faire planter l'appli.
            }
        }
    }

    /** Une panne imprévue d'un travail de fond : logcat et journal, l'appli continue ([Pannes]). */
    fun panne(quoi: String, panne: Throwable) {
        Pannes.logcat(quoi, panne)
        journal("erreur", Pannes.texte(quoi, panne))
    }

    private val ecouteursMemoire = CopyOnWriteArrayList<() -> Unit>()

    /** Un module qui garde un cache (bitmaps des pages…) s'inscrit ici pour le vider si la mémoire manque. */
    fun siMemoireBasse(action: () -> Unit) {
        ecouteursMemoire.add(action)
    }

    fun memoireBasse() = ecouteursMemoire.forEach { action ->
        try {
            action()
        } catch (e: Exception) {
            journal("erreur", "Vidage de cache impossible : ${e.message}")
        }
    }

    private val demarre = AtomicBoolean(false)

    /** Une seule fois au lancement : dossiers, état de la scène (et sa reprise), déclencheurs de la synchro. */
    suspend fun demarrer() {
        if (!demarre.compareAndSet(false, true)) return
        dossiers.creer()
        scene.chargerPlace() // avant la scène : son repère arrive avec « Reprendre » (§12.10)
        etatScene.charger()
        scene.demarrer() // « Ne pas déranger » remis après un arrêt en pleine scène (§12.10)
        declencheursSynchro.demarrer()
    }

    companion object {
        /** Le conteneur de la vraie appli (base sur disque, DataStore, Keystore, PdfRenderer). */
        fun pourAppli(contexte: Context): Conteneur {
            val app = contexte.applicationContext
            lateinit var conteneur: Conteneur
            val portee = Pannes.portee(Dispatchers.Main.immediate) { conteneur.panne("Travail de fond", it) }
            val magasin = PreferenceDataStoreFactory.create(scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)) {
                app.preferencesDataStoreFile("reglages")
            }
            val coffre = CoffreJeton(File(app.noBackupFilesDir, "jeton.bin"), journal = { conteneur.journal("attention", it) })
            conteneur = Conteneur(
                contexte = app,
                base = BaseLecteur.ouvrir(app),
                reglages = Reglages(magasin, Appareil.profilPropose()),
                coffre = coffre,
                moteurPdf = MoteurPdfAndroid(),
                dossiers = Dossiers(app.filesDir),
                horloges = HorlogesAndroid(app.contentResolver),
                portee = portee,
            )
            return conteneur
        }
    }
}

/**
 * Ajoute l'en-tête `X-Version-App` (versionCode de l'appli) aux requêtes authentifiées (§6.1) : le NAS
 * sait ainsi quelle version tourne sur chaque tablette. Jamais sur la preuve d'identité (sans jeton).
 */
class EnTeteVersionApp(private val versionCode: Long) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val requete = chain.request()
        if (requete.header("Authorization") == null) return chain.proceed(requete)
        return chain.proceed(requete.newBuilder().header("X-Version-App", versionCode.toString()).build())
    }
}

/** Le conteneur, pour les écrans Compose : `val conteneur = LocalConteneur.current`. */
val LocalConteneur = staticCompositionLocalOf<Conteneur> { error("Aucun Conteneur fourni (voir RacinePartitions).") }
