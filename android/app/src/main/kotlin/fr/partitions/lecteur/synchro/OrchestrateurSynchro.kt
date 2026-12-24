package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.Pannes
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.imports.ApiImportsClient
import fr.partitions.lecteur.imports.SuiviRecues
import fr.partitions.noyau.modeles.EvenementJournal
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.RequeteJournal
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import java.util.concurrent.ConcurrentHashMap

/**
 * Le chef d'orchestre d'une synchro (§12.3) : il prépare le moteur du noyau ([MoteurSynchro]) sur la
 * base Room ([Conteneur.depot]) et le client du NAS, avec la suite propre à l'appli ([SuiteAppli] :
 * reçues, périmètre, téléchargements, vignettes), puis envoie le journal et vérifie la mise à jour.
 *
 * Les règles de la synchro (file d'envoi, accusés, conflits, rejets, 401, réconciliation…) sont
 * TOUTES dans le moteur du noyau : on ne les réécrit pas ici.
 *
 * - Une seule synchro à la fois : une demande pendant qu'une autre tourne s'arrête aussitôt
 *   (« déjà en cours »).
 * - En scène, rien ne part : le moteur relit le mode scène avant chaque lot et chaque fichier.
 * - Tablette pas encore reliée au NAS : rien n'est tenté.
 * - Une panne imprévue (défaut de l'appli, fonction absente de cette version d'Android, réponse inattendue
 *   du NAS) ne ferme jamais l'appli, où quelqu'un joue peut-être : elle est notée au journal avec sa trace
 *   ([sansPlanter]) et l'écran d'état dit « Synchronisation impossible ».
 */
class OrchestrateurSynchro(
    private val conteneur: Conteneur,
    private val client: () -> ClientApi,
    private val placeLibre: () -> Long,
    private val reseauFacture: () -> Boolean = { false },
) {
    private val verrou = Mutex()

    private val etatProgression = MutableStateFlow(Progression())

    /** La synchro en cours (étape, avancement). */
    val progression: StateFlow<Progression> = etatProgression.asStateFlow()

    private val etatDernier = MutableStateFlow<ResultatSynchro?>(null)

    /** Le résultat de la dernière synchro de cette session de l'appli (null : aucune encore). */
    val dernier: StateFlow<ResultatSynchro?> = etatDernier.asStateFlow()

    /** Les parties ouvertes par chaque écran de lecture affiché (clé : l'écran). */
    private val ouvertesParEcran = ConcurrentHashMap<Any, () -> Set<String>>()

    /**
     * Un écran de lecture s'inscrit avec les parties qu'il a ouvertes (la partie lue, ou toutes celles
     * de la setlist lue) : leurs PDF ne sont jamais retirés tant qu'il est affiché (§12.4).
     */
    fun ouvrir(cle: Any, parties: () -> Set<String>) {
        ouvertesParEcran[cle] = parties
    }

    /** L'écran de lecture se ferme : ses parties ne sont plus protégées à ce titre. */
    fun fermer(cle: Any) {
        ouvertesParEcran.remove(cle)
    }

    /** Les parties ouvertes en ce moment dans le lecteur (jamais retirées). Remplaçable dans les tests. */
    @Volatile var partiesOuvertes: () -> Set<String> = {
        ouvertesParEcran.values.flatMapTo(HashSet()) { parties -> runCatching { parties() }.getOrDefault(emptySet()) }
    }

    /** Appelé après une synchro où le NAS a répondu (la mise à jour de l'appli s'y branche). */
    @Volatile var apresSynchro: (suspend (ResultatSynchro) -> Unit)? = null

    private val depot get() = conteneur.depot
    private val base get() = conteneur.base

    /** Vrai si la tablette a un jeton lisible et connaît son compte. */
    fun estAppairee(): Boolean = conteneur.coffre.jeton() != null && depot.etat().utilisateur != null

    /** Une synchro tourne-t-elle en ce moment ? */
    val occupee: Boolean get() = verrou.isLocked

    private fun avancer(etape: EtapeSynchro, faits: Long, total: Long) {
        etatProgression.value = Progression(enCours = true, etape = etape, faits = faits, total = total)
    }

    /**
     * Une synchro complète. `telecharger = false` : données seulement (fiches, setlists, annotations),
     * pour estimer la taille du périmètre au premier lancement. `arreter` : le `isStopped` du travail en
     * arrière-plan, consulté entre deux fichiers.
     *
     * En données mobiles (réseau payé au volume, §12.4), tout vient comme en Wi-Fi, sauf si la personne a
     * coupé « Télécharger aussi en 4G et 5G » : alors les fiches, les setlists et les annotations passent,
     * les partitions reçues ici partent, et les PDF attendent le Wi-Fi ([ResultatSynchro.attenteWifi]), sauf
     * ceux de `setlistPrioritaire` (demandés) ou si `memeFacture` : « Télécharger maintenant », choisi après
     * avoir lu combien de Mo cela représente.
     */
    suspend fun synchroniser(
        telecharger: Boolean = true,
        arreter: () -> Boolean = { false },
        setlistPrioritaire: String? = null,
        memeFacture: Boolean = false,
    ): ResultatSynchro {
        val debut = conteneur.horloges.maintenant()
        if (conteneur.etatScene.enScene) return ResultatSynchro(IssueSynchro.SCENE, debut)
        if (!withContext(conteneur.io) { estAppairee() }) {
            return ResultatSynchro(IssueSynchro.ERREUR, debut, TEXTE_PAS_APPAIREE, appairee = false)
        }
        if (!verrou.tryLock()) return ResultatSynchro(IssueSynchro.DEJA_EN_COURS, debut)
        try {
            return synchroniserSousVerrou(telecharger, arreter, setlistPrioritaire, memeFacture)
        } finally {
            etatProgression.value = Progression()
            verrou.unlock()
        }
    }

    /** Le corps d'une synchro, [verrou] déjà pris. */
    private suspend fun synchroniserSousVerrou(
        telecharger: Boolean,
        arreter: () -> Boolean,
        setlistPrioritaire: String?,
        memeFacture: Boolean = false,
    ): ResultatSynchro {
        avancer(EtapeSynchro.CONNEXION, 0, 0)
        val reglages = conteneur.reglages.actuels()
        val c = client()
        val enMobile = memeFacture || reglages.telechargerEnMobile
        val resultat = sansPlanter("Synchronisation", { ResultatSynchro(IssueSynchro.ERREUR, conteneur.horloges.maintenant(), TEXTE_PANNE) }) {
            withContext(conteneur.io) { cycle(c, reglages.perimetre, reglages.inclureAutreCompte, telecharger, arreter, setlistPrioritaire, enMobile) }
        }
        if (resultat.issue == IssueSynchro.TERMINEE) {
            conteneur.reglages.ecrireModule(CLE_PLACE_MANQUANTE, resultat.placeManquante?.toString())
        }
        etatDernier.value = resultat
        if (resultat.issue in setOf(IssueSynchro.TERMINEE, IssueSynchro.MAJ_REQUISE, IssueSynchro.ERREUR) && !conteneur.etatScene.enScene) {
            withContext(conteneur.io) { envoyerJournal(c) }
            sansPlanter("Vérification de la mise à jour", {}) { apresSynchro?.invoke(resultat) }
        }
        return resultat
    }

    /**
     * Exécute `bloc` ; une erreur imprévue (pas une annulation) est notée au journal, envoyé au NAS, avec sa
     * trace, et remplacée par `sinon`. Même une [Error] : sur Android, une fonction absente de la version
     * installée en est une (NoSuchMethodError), et elle fermerait l'appli au milieu d'un morceau.
     */
    private suspend fun <T> sansPlanter(quoi: String, sinon: () -> T, bloc: suspend () -> T): T = try {
        bloc()
    } catch (e: CancellationException) {
        throw e
    } catch (e: Throwable) {
        Pannes.logcat(quoi, e)
        try {
            // Écrit avant de continuer : la ligne part au NAS avec le journal de cette même synchro.
            withContext(conteneur.io) { depot.journal("erreur", Pannes.texte(quoi, e)) }
        } catch (journal: Exception) {
            // Base illisible ou tablette pleine : la trace est dans logcat.
        }
        sinon()
    }

    /**
     * « Retirer de la tablette » du garde-fou des 50 % (§6.3 étape 5), après la question posée dans
     * l'écran d'état de la synchro. Sous le même verrou que les synchros (jamais pendant une synchro, ni
     * pendant « Libérer de la place » ou l'effacement) :
     * 1. le moteur du noyau envoie d'abord la file, refait un tirage complet et retire ce qui n'est plus
     *    sur le NAS, sauf les changements en attente ([MoteurSynchro.confirmerRetrait]) ;
     * 2. si le garde-fou était levé et que c'est fait, une synchro normale suit, toujours sous ce verrou :
     *    elle recalcule le périmètre (les PDF des parties retirées en sortent, §12.4) et envoie l'état de
     *    la tablette au NAS. Son résultat est celui que montre l'écran d'état ([dernier]).
     * Rien en scène ; « déjà en cours » si une synchro tourne. Renvoie le bilan de l'étape 1.
     */
    suspend fun confirmerRetrait(): BilanSynchro {
        if (conteneur.etatScene.enScene) return BilanSynchro(IssueSynchro.SCENE)
        if (!withContext(conteneur.io) { estAppairee() }) return BilanSynchro(IssueSynchro.ERREUR, message = TEXTE_PAS_APPAIREE)
        if (!verrou.tryLock()) return BilanSynchro(IssueSynchro.DEJA_EN_COURS)
        try {
            avancer(EtapeSynchro.CONNEXION, 0, 0)
            val reglages = conteneur.reglages.actuels()
            val c = client()
            val (leve, bilan) = withContext(conteneur.io) {
                val leve = depot.etat().gardeFou
                leve to sansPlanter("Retrait confirmé", { BilanSynchro(IssueSynchro.ERREUR, message = TEXTE_PANNE) }) {
                    moteur(c, reglages.perimetre, reglages.inclureAutreCompte, null, suiviRecues(c)).confirmerRetrait()
                }
            }
            if (leve && bilan.issue == IssueSynchro.TERMINEE && !conteneur.etatScene.enScene) {
                synchroniserSousVerrou(telecharger = true, arreter = { false }, setlistPrioritaire = null)
            }
            return bilan
        } finally {
            etatProgression.value = Progression()
            verrou.unlock()
        }
    }

    private fun moteur(c: ClientApi, perimetre: String, inclure: Boolean, suite: SuiteAppli?, recues: SuiviRecues): MoteurSynchro = MoteurSynchro(
        depot = depot,
        api = ApiSynchroAppli(c, perimetre, inclure, conteneur.versionCode, ::avancer),
        horloges = conteneur.horloges,
        modeScene = { conteneur.etatScene.enScene },
        versionCode = conteneur.versionCode,
        suite = suite,
        // Annotations d'une partition reçue : elles attendent que la partie existe sur la tablette,
        // donc sur le NAS (§12.11) ; la règle est celle du module imports.
        enSuspens = recues::enSuspens,
    )

    /** Le suivi des reçues (module imports) avec le client du NAS de cette synchro. */
    private fun suiviRecues(c: ClientApi) = SuiviRecues(conteneur, ApiImportsClient(c))

    private fun cycle(
        c: ClientApi,
        perimetre: String,
        inclure: Boolean,
        telecharger: Boolean,
        arreter: () -> Boolean,
        setlistPrioritaire: String?,
        memeFacture: Boolean,
    ): ResultatSynchro {
        var moteur: MoteurSynchro? = null
        val recues = suiviRecues(c)
        val suite = SuiteAppli(
            base = base, depot = depot, dossiers = conteneur.dossiers, horloges = conteneur.horloges, client = c,
            perimetre = perimetre, inclureAutreCompte = inclure, placeLibre = placeLibre, telecharger = telecharger,
            partiesOuvertes = { partiesOuvertes() }, enScene = { conteneur.etatScene.enScene }, arreter = arreter,
            enAttente = { moteur?.file()?.size ?: 0 }, avancer = ::avancer, recues = recues,
            setlistPrioritaire = setlistPrioritaire, reseauFacture = reseauFacture, memeFacture = memeFacture,
        )
        moteur = moteur(c, perimetre, inclure, suite, recues)
        val bilan = moteur.synchroniser()
        return ResultatSynchro(
            issue = bilan.issue,
            quand = conteneur.horloges.maintenant(),
            message = message(bilan, suite.placeManquante),
            fichiersManquants = suite.fichiersManquants,
            placeManquante = suite.placeManquante,
            attenteWifi = suite.attenteWifi,
        )
    }

    private fun message(bilan: BilanSynchro, placeManquante: Long?): String? = when (bilan.issue) {
        IssueSynchro.TERMINEE -> placeManquante?.let { Telechargeur.Issue.PlaceInsuffisante(it).message + " " + TEXTE_LIBERER }
        IssueSynchro.JETON_REFUSE -> TEXTE_JETON_REFUSE
        IssueSynchro.MAJ_REQUISE -> TEXTE_MAJ_REQUISE
        IssueSynchro.NAS_INJOIGNABLE -> NasInjoignable.TEXTE
        IssueSynchro.ERREUR -> bilan.message ?: TEXTE_ERREUR
        IssueSynchro.SCENE, IssueSynchro.DEJA_EN_COURS -> null
    }

    /** Le journal local part au NAS (`POST /api/v1/journal`), par paquets de 500 ; un échec ne gêne rien. */
    private fun envoyerJournal(c: ClientApi) {
        val dao = base.journal()
        try {
            repeat(4) {
                val lignes = dao.aEnvoyer(500)
                if (lignes.isEmpty()) return
                val evenements = lignes.map { l ->
                    val details = l.details?.let { runCatching { JsonApi.parseToJsonElement(it) as? JsonObject }.getOrNull() }
                    EvenementJournal(quand = l.quand, niveau = l.niveau, message = l.message, details = details)
                }
                c.journal(RequeteJournal(evenements))
                dao.marquerEnvoyes(lignes.map { it.id })
            }
        } catch (e: Exception) {
            // Le journal repartira à la prochaine synchro.
        }
    }

    /**
     * Envoie la file d'attente seule (avant d'installer une mise à jour, §12.11). Vrai si l'envoi s'est
     * fait sans erreur (les changements refusés vont dans les rejets, gardés sur la tablette).
     */
    suspend fun envoyerFile(): BilanSynchro {
        if (conteneur.etatScene.enScene) return BilanSynchro(IssueSynchro.SCENE)
        if (!withContext(conteneur.io) { estAppairee() }) return BilanSynchro(IssueSynchro.ERREUR, message = TEXTE_PAS_APPAIREE)
        return verrou.withLock {
            val reglages = conteneur.reglages.actuels()
            val c = client()
            sansPlanter("Envoi au NAS", { BilanSynchro(IssueSynchro.ERREUR, message = TEXTE_PANNE) }) {
                withContext(conteneur.io) { moteur(c, reglages.perimetre, reglages.inclureAutreCompte, null, suiviRecues(c)).envoyer() }
            }
        }
    }

    /** Ce qui attend d'être envoyé au NAS (écran « État de la synchronisation »). */
    data class EnAttente(
        /** Changements que ce compte peut envoyer. */
        val file: Int,
        /** Changements d'un autre compte (uuid du profil → nombre), §12.3 règle 9. */
        val autres: Map<String, Int>,
        /** Partitions reçues sur la tablette, pas encore envoyées. */
        val recues: Int,
    )

    /** Le compte de la file d'attente, avec les règles du moteur (rien n'est envoyé). */
    suspend fun enAttente(): EnAttente = withContext(conteneur.io) {
        val m = MoteurSynchro(depot, client(), conteneur.horloges)
        EnAttente(m.file().size, m.enAttenteDAutres(), base.envois().parEtat(EtatsEnvoi.A_ENVOYER).size)
    }

    /** Exécute `bloc` quand aucune synchro ne tourne (effacement, libération de place). */
    suspend fun <T> horsSynchro(bloc: suspend () -> T): T = verrou.withLock { bloc() }

    /** Le calcul du périmètre actuel (null si la tablette n'est reliée à aucun compte). */
    suspend fun calculerPerimetre(): PerimetreLocal.Calcul? {
        val reglages = conteneur.reglages.actuels()
        return withContext(conteneur.io) {
            val utilisateur = depot.etat().utilisateur ?: return@withContext null
            PerimetreLocal(base, depot).calculer(utilisateur, reglages.perimetre, reglages.inclureAutreCompte, conteneur.horloges.maintenant())
        }
    }

    /** Ce que « Libérer de la place » retirerait (pour la confirmation). */
    suspend fun apercuLiberation(): RetraitFichiers.Bilan? {
        val calcul = calculerPerimetre() ?: return null
        return withContext(conteneur.io) {
            RetraitFichiers(base, conteneur.dossiers, depot).apercu(calcul, partiesOuvertes(), conteneur.etatScene.enScene)
        }
    }

    /**
     * « Libérer de la place », après confirmation : retire les PDF sortis du périmètre sans attendre
     * 7 jours, avec toutes les autres protections. Null si une synchro tourne (réessayer après).
     */
    suspend fun libererPlace(): RetraitFichiers.Bilan? {
        if (conteneur.etatScene.enScene || !verrou.tryLock()) return null
        try {
            val calcul = calculerPerimetre() ?: return null
            return withContext(conteneur.io) {
                RetraitFichiers(base, conteneur.dossiers, depot)
                    .appliquer(calcul, partiesOuvertes(), conteneur.etatScene.enScene, conteneur.horloges.maintenant(), liberation = true)
            }
        } finally {
            verrou.unlock()
        }
    }

    companion object {
        /** Réglage du module : place qui manquait à la dernière synchro (octets), vide sinon. */
        const val CLE_PLACE_MANQUANTE = "synchro.place_manquante"

        const val TEXTE_PAS_APPAIREE = "La tablette n'est pas encore reliée au NAS. Reliez-la pour recevoir vos partitions."
        const val TEXTE_JETON_REFUSE = "Tablette déconnectée du NAS : reliez-la de nouveau."
        const val TEXTE_MAJ_REQUISE = "Mettez à jour l'appli pour synchroniser de nouveau. La lecture continue normalement."
        const val TEXTE_ERREUR = "La synchronisation n'a pas abouti. Elle sera retentée automatiquement."
        const val TEXTE_PANNE =
            "Synchronisation impossible : l'appli a rencontré un problème, noté dans son journal. Vos partitions et vos " +
                "annotations restent sur la tablette ; elle réessaiera toute seule."
        const val TEXTE_LIBERER = "Libérez de la place sur la tablette ou gardez moins de partitions."
    }
}
