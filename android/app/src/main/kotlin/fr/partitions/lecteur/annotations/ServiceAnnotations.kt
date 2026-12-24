package fr.partitions.lecteur.annotations

import android.graphics.PointF
import android.graphics.RectF
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.View
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.MouvementPince
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.commun.ZoomPage
import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.lecteur.donnees.LignePartie
import fr.partitions.lecteur.donnees.Profil
import fr.partitions.lecteur.donnees.TabletteNonAppairee
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.noyau.annotations.AnnotationPlacee
import fr.partitions.noyau.annotations.JsonDessin
import fr.partitions.noyau.annotations.Selection
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.modeles.DessinLien
import fr.partitions.noyau.modeles.DessinSymbole
import fr.partitions.noyau.modeles.DessinTexte
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import java.util.UUID
import java.util.WeakHashMap
import kotlin.math.max
import kotlin.math.min
import kotlin.math.round

/** Un petit formulaire ouvert sur une page (texte à écrire, lien à régler). */
sealed interface Demande {
    val partie: String
    val page: Int

    /** Texte : nouveau (uuid null) ou modification d'un texte existant. (x, y) = coin haut gauche, repère §5.5. */
    data class Texte(
        override val partie: String,
        override val page: Int,
        val x: Double,
        val y: Double,
        val uuid: String?,
        val texte: String,
        val taille: Double,
        val couleur: String,
    ) : Demande

    /** Lien de saut : rectangle (repère §5.5) et réglages actuels (lien existant si uuid non null). */
    data class Lien(
        override val partie: String,
        override val page: Int,
        val x: Double,
        val y: Double,
        val largeur: Double,
        val hauteur: Double,
        val uuid: String?,
        val ciblePage: Int,
        val cibleY: Double?,
        val libelle: String,
        /** Nombre de pages de la partie (null : inconnu). */
        val nbPages: Int?,
    ) : Demande
}

/** Les annotations entourées au lasso (toutes sur la même page). */
data class SelectionAnnotations(val partie: String, val page: Int, val uuids: Set<String>)

/** Ce que les boutons « Annuler » et « Rétablir » peuvent faire. */
data class EtatAnnulation(val peutAnnuler: Boolean = false, val peutRefaire: Boolean = false)

/** Hauteurs cachées par la barre d'outils, en haut et en bas de la vue de lecture (pixels). */
data class MargesBarres(val haut: Int, val bas: Int)

/** Ce que dessinent les calques d'une partie : le compte de la tablette (null : pas appairée) et les annotations. */
data class LectureCalque(val moi: String?, val annotations: List<AnnotationLocale>)

/**
 * Le compte de la tablette une fois lu dans la base (`moi` null : tablette pas reliée au NAS), et les autres comptes qui
 * partagent leurs annotations avec lui.
 */
data class ComptesLus(val moi: String?, val autres: List<Profil>)

/**
 * Ce qui est déjà écrit mais pas encore revenu de la base (quelques dizaines de millisecondes) : le
 * calque l'affiche tout de suite, pour qu'un trait ne « clignote » jamais.
 */
data class Apercu(
    val ajouts: Map<String, AnnotationLocale> = emptyMap(),
    val masquees: Set<String> = emptySet(),
    val remplacements: Map<String, JsonObject> = emptyMap(),
)

/** Une proposition « Reprendre mes N annotations de l'ancienne version » (§12.11). */
data class Reprise(val partie: String, val ancienne: String, val nombre: Int, val horsPages: Int)

/** Le résultat d'une reprise : annotations copiées, et celles laissées (page qui n'existe plus). */
data class ResultatReprise(val copiees: Int, val horsPages: Int)

/**
 * Le chef d'orchestre des annotations d'un écran de lecture (un seul par Conteneur, [de]) :
 * - l'outil choisi et ses réglages (partagés par toutes les pages affichées) ;
 * - TOUTES les écritures, par `conteneur.ecritures` : chaque annotation est un objet synchronisé à part
 *   (§5.5), chaque écriture fait monter `version_locale`, rien n'est jamais écrit dans le PDF ;
 * - annuler / rétablir ([Historique]) ;
 * - LA saisie au stylet de l'écran (§12.8) : une seule, attachée à la vue de l'écran, activée sur les
 *   pages affichées avec un outil d'écriture, coupée avant tout tourne-page, menu ou formulaire ;
 * - la reprise des annotations d'une ancienne version de partie (§12.11).
 *
 * Seules MES annotations (celles du compte de la tablette) se modifient : celles de l'autre compte
 * s'affichent en lecture seule (A3). La partie « coordination » (inscriptions, saisie) se fait sur le
 * fil principal ; les écritures peuvent être appelées de n'importe quelle coroutine.
 */
class ServiceAnnotations internal constructor(private val conteneur: Conteneur) {
    companion object {
        private val services = WeakHashMap<Conteneur, ServiceAnnotations>()

        /** Le service de ce conteneur (créé au premier appel). */
        fun de(conteneur: Conteneur): ServiceAnnotations = synchronized(services) {
            services.getOrPut(conteneur) { ServiceAnnotations(conteneur) }
        }

        /** Rayon de la gomme, en dp autour du doigt ou de la pointe. */
        const val RAYON_GOMME_DP = 12f

        /** Après une commande de page (pédale…), la saisie reste coupée ce temps-là (rafraîchissement e-ink). */
        const val DELAI_REPRISE_MS = 300L

        /** Le temps pendant lequel l'aperçu d'une écriture reste affiché (la base a répondu bien avant). */
        const val DUREE_APERCU_MS = 2_000L

        /** Clé de réglage (DataStore) qui retient qu'une reprise a été faite ou refusée pour une partie. */
        fun cleReprise(partie: String) = "annotations.reprise.$partie"

        /** Réglage du module : la barre intégrée au calque est « haut » (par défaut) ou « bas ». */
        const val CLE_BARRE = "annotations.barre"

        /** Réglage du module : « oui » dès qu'un stylet a servi sur cet appareil (la paume est alors écartée). */
        const val CLE_STYLET = "annotations.stylet_vu"

        /**
         * Un « retour » arrivé après un trait repris au bord par Android vient de ce trait, tant que rien d'autre
         * n'a touché l'écran. Android annule le trait dès son début, mais n'envoie le « retour » qu'au lever du
         * doigt : cette limite laisse finir une longue liaison.
         */
        const val DELAI_RETOUR_VOLE_MS = 10_000L

        /** Combien de temps la lecture des annotations d'une partie survit à son dernier calque (page tournée). */
        const val GARDE_LECTURE_MS = 5_000L

        /** Au plus ce temps d'attente des annotations avant d'afficher une page (base lente). */
        const val ATTENTE_LECTURE_MS = 1_000L

        private fun r5(v: Double) = round(v * 100_000.0) / 100_000.0
        private fun borner(v: Double) = min(1.0, max(0.0, v))
    }

    private val principal = Handler(Looper.getMainLooper())

    // ------------------------------------------------------------------------------------------
    // État partagé (lu par les calques et la barre d'outils)
    // ------------------------------------------------------------------------------------------

    private val _choix = MutableStateFlow(ChoixOutils())
    val choix: StateFlow<ChoixOutils> = _choix.asStateFlow()

    private val _selection = MutableStateFlow<SelectionAnnotations?>(null)
    val selection: StateFlow<SelectionAnnotations?> = _selection.asStateFlow()

    private val _demande = MutableStateFlow<Demande?>(null)
    val demande: StateFlow<Demande?> = _demande.asStateFlow()

    private val _annulation = MutableStateFlow(EtatAnnulation())
    val annulation: StateFlow<EtatAnnulation> = _annulation.asStateFlow()

    private val _apercu = MutableStateFlow(Apercu())
    val apercu: StateFlow<Apercu> = _apercu.asStateFlow()

    /** Le calque qui affiche la barre d'outils intégrée (null : aucun). */
    private val _hote = MutableStateFlow<Any?>(null)
    val hote: StateFlow<Any?> = _hote.asStateFlow()

    /** Nombre de barres d'outils placées par le lecteur lui-même (alors, pas de barre intégrée). */
    private val _barresExternes = MutableStateFlow(0)
    val barresExternes: StateFlow<Int> = _barresExternes.asStateFlow()

    /** Le calque qui montre la proposition de reprise d'une partie (le premier affiché). */
    private val _hotesReprise = MutableStateFlow<Map<String, Any>>(emptyMap())
    val hotesReprise: StateFlow<Map<String, Any>> = _hotesReprise.asStateFlow()

    /** Un stylet sert-il sur cet appareil ? Partagé par les saisies, retenu d'un lancement à l'autre. */
    val stylet = MemoireStylet { conteneur.portee.launch { conteneur.reglages.ecrireModule(CLE_STYLET, "oui") } }

    /** Hauteur (pixels de la vue de l'écran) du dernier geste d'annotation ; null : aucun encore. */
    private val _dernierGeste = MutableStateFlow<Float?>(null)
    val dernierGeste: StateFlow<Float?> = _dernierGeste.asStateFlow()
    private var dernierVol: Long? = null

    /** Blanc laissé au-dessus des pages affichées (pixels) : la barre peut s'y mettre sans rien cacher. */
    private val _blancEnHaut = MutableStateFlow(0f)
    val blancEnHaut: StateFlow<Float> = _blancEnHaut.asStateFlow()

    private val historique = Historique()
    private var partieHistorique: String? = null
    private val verrou = Mutex()

    private val eink: Boolean get() = conteneur.reglagesActuels.value.profilEcran == ProfilEcran.EINK

    // ------------------------------------------------------------------------------------------
    // Outils
    // ------------------------------------------------------------------------------------------

    /** Choisit un outil (AUCUN = lecture : le calque ne prend plus aucun toucher). */
    fun choisirOutil(outil: Outil) {
        _choix.update { it.copy(outil = outil) }
        if (outil != Outil.SELECTION) _selection.value = null
        _demande.value = null
        reevaluer()
    }

    /** Change un réglage de l'outil (couleur, épaisseur, symbole…). */
    fun modifierChoix(transformation: (ChoixOutils) -> ChoixOutils) {
        _choix.update(transformation)
        reevaluer()
    }

    /** « Terminer » : retour à la lecture. */
    fun terminer() = choisirOutil(Outil.AUCUN)

    /**
     * Le geste (ou le bouton) « retour » d'Android pendant qu'on annote : comme « Terminer », on revient à
     * la lecture sans quitter la partition. Vrai si c'est fait. Faux si ce « retour » est en fait un trait
     * commencé au bord de l'écran ([dernierVol]) : on continue d'écrire, sinon le trait suivant tournerait
     * la page.
     */
    fun retour(): Boolean {
        val vol = dernierVol
        dernierVol = null
        if (vol != null && SystemClock.uptimeMillis() - vol in 0..DELAI_RETOUR_VOLE_MS) return false
        terminer()
        return true
    }

    /**
     * Un geste d'annotation à cette hauteur (pixels de la vue de l'écran) : les bords y sont réservés.
     * `auBord` : il est parti (ou a été repris) là où Android lit le geste « retour », voir [retour].
     */
    fun gesteVu(y: Float, auBord: Boolean = false) {
        _dernierGeste.value = y
        if (auBord) dernierVol = SystemClock.uptimeMillis()
    }

    /** La couleur réellement écrite pour un outil (noir ou gris seulement en e-ink, §12.9). */
    fun couleurPour(outil: Outil, choix: ChoixOutils = _choix.value): String = when (outil) {
        Outil.SURLIGNEUR -> Palettes.pourProfil(choix.couleurSurligneur, eink, surligneur = true)
        Outil.TEXTE -> Palettes.pourProfil(choix.couleurTexte, eink, surligneur = false)
        Outil.SYMBOLE -> Palettes.pourProfil(choix.couleurSymbole, eink, surligneur = false)
        else -> Palettes.pourProfil(choix.couleurStylo, eink, surligneur = false)
    }

    // ------------------------------------------------------------------------------------------
    // Lectures
    // ------------------------------------------------------------------------------------------

    /** uuid du compte de la tablette (null : pas encore appairée). */
    suspend fun moi(): String? = withContext(conteneur.io) { conteneur.depot.etat().utilisateur }

    /**
     * Le compte et les autres comptes, lus ensemble pour la barre d'outils ; null tant que la base n'a pas répondu. Une seule
     * lecture pour les deux moitiés de la barre d'un téléphone, gardée quand la page tourne : elles arrivent dans la même image.
     */
    val comptes: StateFlow<ComptesLus?> = combine(conteneur.bibliotheque.moi(), conteneur.bibliotheque.profils()) { moi, profils ->
        ComptesLus(moi, profils.filter { moi != null && it.uuid != moi })
    }.stateIn(conteneur.portee, SharingStarted.WhileSubscribed(GARDE_LECTURE_MS, 0), null)

    private val lectures = HashMap<String, StateFlow<LectureCalque?>>()

    /**
     * Ce que dessinent les calques d'une partie : ses annotations et le compte de la tablette, lus
     * ensemble, une fois pour tous les calques de la partie ; null tant que la base n'a pas répondu.
     *
     * Le flux reste actif [GARDE_LECTURE_MS] après son dernier abonné : quand la page tourne, le calque
     * de la nouvelle page a ses annotations dès sa première image (§12.9). Ensuite il s'arrête et
     * oublie sa valeur : jamais d'annotations périmées montrées un instant au retour sur la partie.
     */
    fun lecture(partie: String): StateFlow<LectureCalque?> = synchronized(lectures) {
        lectures.getOrPut(partie) {
            combine(conteneur.bibliotheque.moi(), conteneur.bibliotheque.annotations(partie)) { moi, annotations ->
                LectureCalque(moi, annotations)
            }.stateIn(conteneur.portee, SharingStarted.WhileSubscribed(GARDE_LECTURE_MS, 0), null)
        }
    }

    /** Les annotations de cette partie sont-elles déjà lues (les calques les dessineront tout de suite) ? */
    fun annotationsLues(partie: String): Boolean = lecture(partie).value != null

    /**
     * Attend que les annotations de cette partie soient lues : le lecteur garde l'ancienne page jusque-là,
     * pour que la nouvelle arrive avec ses annotations, en un seul rafraîchissement (§12.9). Une base
     * lente ne bloque jamais la lecture : passé [ATTENTE_LECTURE_MS], la page s'affiche quand même.
     */
    suspend fun lireAnnotations(partie: String) {
        withTimeoutOrNull(ATTENTE_LECTURE_MS) { lecture(partie).first { it != null } }
    }

    private suspend fun annotations(partie: String): List<AnnotationLocale> = conteneur.bibliotheque.annotations(partie).first()

    /** Nombre de pages d'une partie (ou d'une partition reçue), null s'il est inconnu. */
    suspend fun nbPages(partie: String): Int? = withContext(conteneur.io) {
        conteneur.base.parties().parUuid(partie)?.nbPages?.takeIf { it > 0 }
            ?: conteneur.base.envois().tous().firstOrNull { it.uuidPartie == partie }?.nbPages?.takeIf { it > 0 }
    }

    private val mesureur: Peintre by lazy {
        Peintre(conteneur.contexte.assets, PoliceAnnotations.charger(conteneur.contexte.assets))
    }

    /** Les règles de gomme et de sélection du noyau, avec la vraie largeur des textes (police Noto Sans). */
    fun reglesSelection(page: PageAffichee): Selection = Selection(Conversion.rapport(page)) { texte, taille ->
        synchronized(mesureur) { mesureur.largeurTexte(texte, taille) }
    }

    private fun placee(a: AnnotationLocale) = AnnotationPlacee(a.uuid, a.type, a.dessin)

    private fun miennesSurLaPage(page: PageAffichee, annotations: List<AnnotationLocale>, moi: String?): List<AnnotationLocale> =
        if (moi == null) emptyList() else annotations.filter { it.utilisateur == moi && it.partie == page.partie && it.page == page.page }

    private fun copie(a: AnnotationLocale) = CopieAnnotation(a.partie ?: "", a.page, a.type, a.dessin)

    // ------------------------------------------------------------------------------------------
    // Écritures (toutes par conteneur.ecritures)
    // ------------------------------------------------------------------------------------------

    /** L'historique ne parle qu'à la base, par l'API d'écriture locale. */
    private val ecrivain = object : EcrivainAnnotations {
        override suspend fun creer(copie: CopieAnnotation): String =
            conteneur.ecritures.creerAnnotation(copie.partie, copie.page, copie.type, copie.dessin).uuid

        override suspend fun supprimer(uuid: String): Boolean {
            if (!existe(uuid)) return false
            conteneur.ecritures.supprimer(uuid)
            return true
        }

        override suspend fun remplacerDessin(uuid: String, dessin: JsonObject): Boolean {
            if (!existe(uuid)) return false
            conteneur.ecritures.modifierAnnotation(uuid, dessin)
            return true
        }
    }

    private suspend fun existe(uuid: String): Boolean = withContext(conteneur.io) {
        conteneur.depot.ligne(uuid)?.let { !it.supprime } ?: false
    }

    private fun signaler(texte: Int) = conteneur.gardien.signaler(Signalement(conteneur.contexte.getString(texte)))

    /**
     * Toute écriture passe ici : une à la fois (l'historique reste dans l'ordre), et une erreur devient
     * un message (jamais un plantage). Renvoie null si rien n'a été écrit.
     */
    private suspend fun <T> ecrire(bloc: suspend () -> T): T? = verrou.withLock {
        try {
            bloc()
        } catch (e: CancellationException) {
            throw e
        } catch (e: TabletteNonAppairee) {
            signaler(R.string.annotations_non_appairee)
            null
        } catch (e: Exception) {
            conteneur.journal("erreur", "Annotation non enregistrée : ${e.javaClass.simpleName} ${e.message}")
            signaler(R.string.annotations_erreur)
            null
        } finally {
            _annulation.value = EtatAnnulation(historique.peutAnnuler, historique.peutRefaire)
        }
    }

    /** Note une action dans l'historique (qui ne vaut que pour la partie affichée). */
    private suspend fun noter(partie: String, operations: List<Operation>) {
        if (operations.isEmpty()) return
        if (partieHistorique != partie) {
            historique.vider()
            partieHistorique = partie
        }
        historique.noter(operations)
    }

    /** Crée une de mes annotations ; renvoie son uuid (null si rien n'a été écrit). */
    private suspend fun creer(partie: String, page: Int, type: String, dessin: JsonObject): String? = ecrire {
        val moi = moi() ?: throw TabletteNonAppairee()
        val uuid = UUID.randomUUID().toString()
        val locale = AnnotationLocale(uuid, moi, partie, page, type, dessin, enAttente = true)
        _apercu.update { it.copy(ajouts = it.ajouts + (uuid to locale)) }
        try {
            conteneur.ecritures.creerAnnotation(partie, page, type, dessin, uuid)
        } catch (e: Exception) {
            _apercu.update { it.copy(ajouts = it.ajouts - uuid) }
            throw e
        }
        principal.postDelayed({ _apercu.update { it.copy(ajouts = it.ajouts - uuid) } }, DUREE_APERCU_MS)
        noter(partie, listOf(Operation.Creation(uuid, CopieAnnotation(partie, page, type, dessin))))
        uuid
    }

    /** Un trait fini de la saisie (pixels de la vue de lecture) : encre, ou trajet de la gomme du stylet. */
    suspend fun traitTermine(page: PageAffichee, points: List<PointEcran>, outil: OutilEncre): Boolean = when (outil) {
        OutilEncre.GOMME -> gommer(page, points.map { PointF(it.x, it.y) }) > 0
        OutilEncre.STYLO, OutilEncre.SURLIGNEUR -> tracer(page, points, outil) != null
    }

    /** Enregistre un trait de stylo ou de surligneur. Renvoie l'uuid de l'annotation créée. */
    suspend fun tracer(page: PageAffichee, points: List<PointEcran>, outil: OutilEncre): String? {
        val c = _choix.value
        val surligneur = outil == OutilEncre.SURLIGNEUR
        // Le surligneur a une largeur constante (la pression ne change rien).
        val saisis = if (surligneur) points.map { it.copy(pression = 1f) } else points
        val dessin = Conversion.donneesTrait(
            page, saisis,
            couleur = couleurPour(if (surligneur) Outil.SURLIGNEUR else Outil.STYLO, c),
            epaisseur = if (surligneur) c.epaisseurSurligneur else c.epaisseurStylo,
            opacite = if (surligneur) Palettes.OPACITE_SURLIGNEUR else 1.0,
        ) ?: return null
        return creer(page.partie, page.page, if (surligneur) "surligneur" else "trait", dessin)
    }

    /** Rayon de la gomme en fraction de la largeur de la page affichée. */
    fun rayonGomme(page: PageAffichee): Double =
        RAYON_GOMME_DP * conteneur.contexte.resources.displayMetrics.density / max(1e-6, Conversion.pixelsParLargeur(page))

    /**
     * MES annotations de cette page touchées par un trajet de gomme (pixels de la vue de lecture).
     * Chaque annotation touchée est effacée en entier (c'est un objet à part, §5.5).
     */
    fun toucheesParGomme(page: PageAffichee, annotations: List<AnnotationLocale>, moi: String?, trajet: List<PointF>): List<String> {
        val miennes = miennesSurLaPage(page, annotations, moi)
        if (miennes.isEmpty() || trajet.isEmpty()) return emptyList()
        return reglesSelection(page).gommer(miennes.map(::placee), trajet.map { page.versRepere(it.x, it.y) }, rayonGomme(page))
    }

    /** Gomme le long d'un trajet ; renvoie le nombre d'annotations effacées (une seule entrée « Annuler »). */
    suspend fun gommer(page: PageAffichee, trajet: List<PointF>): Int {
        val toutes = annotations(page.partie)
        val uuids = toucheesParGomme(page, toutes, moi(), trajet)
        return supprimer(uuids, toutes)
    }

    /** Supprime de MES annotations (gomme, sélection) ; celles de l'autre compte ne bougent jamais. */
    suspend fun supprimer(uuids: Collection<String>, connues: List<AnnotationLocale>): Int {
        if (uuids.isEmpty()) return 0
        return ecrire {
            val moi = moi() ?: throw TabletteNonAppairee()
            val cibles = connues.filter { it.uuid in uuids && it.utilisateur == moi }
            if (cibles.isEmpty()) return@ecrire 0
            val ids = cibles.map { it.uuid }.toSet()
            _apercu.update { it.copy(masquees = it.masquees + ids, remplacements = it.remplacements - ids) }
            val operations = ArrayList<Operation>()
            try {
                for (a in cibles) if (ecrivain.supprimer(a.uuid)) operations.add(Operation.Suppression(a.uuid, copie(a)))
            } finally {
                principal.postDelayed({ _apercu.update { it.copy(masquees = it.masquees - ids) } }, DUREE_APERCU_MS)
                noter(cibles.first().partie ?: "", operations)
            }
            _selection.update { s -> s?.copy(uuids = s.uuids - ids)?.takeIf { it.uuids.isNotEmpty() } }
            operations.size
        } ?: 0
    }

    // --- Lasso ---

    /** Entoure au lasso (pixels de la vue de lecture) : sélectionne MES annotations de la page. */
    suspend fun selectionnerLasso(page: PageAffichee, lasso: List<PointF>): Int {
        val miennes = miennesSurLaPage(page, annotations(page.partie), moi())
        val uuids = if (lasso.size < 3) emptyList() else reglesSelection(page).selectionner(miennes.map(::placee), lasso.map { page.versRepere(it.x, it.y) })
        _selection.value = if (uuids.isEmpty()) null else SelectionAnnotations(page.partie, page.page, uuids.toSet())
        return uuids.size
    }

    fun effacerSelection() {
        _selection.value = null
    }

    /** Emprise (repère §5.5) de la sélection, pour son cadre et pour savoir si l'on touche dedans. */
    fun empriseSelection(page: PageAffichee, annotations: List<AnnotationLocale>): fr.partitions.noyau.geometrie.Boite? {
        val s = _selection.value ?: return null
        if (s.partie != page.partie || s.page != page.page) return null
        val regles = reglesSelection(page)
        val boites = annotations.filter { it.uuid in s.uuids }.mapNotNull { regles.emprise(placee(it)) }
        if (boites.isEmpty()) return null
        return fr.partitions.noyau.geometrie.Boite(boites.minOf { it.x0 }, boites.minOf { it.y0 }, boites.maxOf { it.x1 }, boites.maxOf { it.y1 })
    }

    /** Déplace la sélection de (dx, dy) dans le repère (le noyau la garde dans la page). */
    suspend fun deplacerSelection(page: PageAffichee, dx: Double, dy: Double): Int {
        val s = _selection.value ?: return 0
        if (s.partie != page.partie || s.page != page.page) return 0
        return ecrire {
            val moi = moi() ?: throw TabletteNonAppairee()
            val cibles = annotations(page.partie).filter { it.uuid in s.uuids && it.utilisateur == moi }
            if (cibles.isEmpty()) return@ecrire 0
            val nouvelles = reglesSelection(page).deplacer(cibles.map(::placee), dx, dy)
            val changees = cibles.filter { a -> nouvelles[a.uuid]?.let { it != a.dessin } == true }
            _apercu.update { it.copy(remplacements = it.remplacements + changees.associate { a -> a.uuid to nouvelles.getValue(a.uuid) }) }
            val operations = ArrayList<Operation>()
            try {
                for (a in changees) {
                    val apres = nouvelles.getValue(a.uuid)
                    if (ecrivain.remplacerDessin(a.uuid, apres)) operations.add(Operation.Modification(a.uuid, a.dessin, apres))
                }
            } finally {
                val ids = changees.map { it.uuid }.toSet()
                principal.postDelayed({ _apercu.update { it.copy(remplacements = it.remplacements - ids) } }, DUREE_APERCU_MS)
                noter(page.partie, operations)
            }
            operations.size
        } ?: 0
    }

    /** Supprime les annotations sélectionnées. */
    suspend fun supprimerSelection(): Int {
        val s = _selection.value ?: return 0
        val n = supprimer(s.uuids, annotations(s.partie))
        _selection.value = null
        return n
    }

    // --- Texte ---

    /**
     * Un toucher avec l'outil Texte (pixels de la vue de lecture) : sur un de MES textes, on le
     * modifie ; ailleurs, on en écrit un nouveau dont la première ligne est centrée sur le toucher.
     */
    fun demanderTexte(page: PageAffichee, x: Float, y: Float, annotations: List<AnnotationLocale>, moi: String?) {
        val repere = page.versRepere(x, y)
        val regles = reglesSelection(page)
        val existant = miennesSurLaPage(page, annotations, moi).lastOrNull { a ->
            a.type == "texte" && regles.touchee(placee(a), repere, rayonGomme(page) / 2)
        }
        val c = _choix.value
        _demande.value = if (existant != null) {
            val d = runCatching { JsonApi.decodeFromJsonElement(DessinTexte.serializer(), existant.dessin) }.getOrNull()
            Demande.Texte(page.partie, page.page, d?.x ?: repere.x, d?.y ?: repere.y, existant.uuid, d?.texte.orEmpty(), d?.taille ?: c.tailleTexte, d?.couleur ?: couleurPour(Outil.TEXTE, c))
        } else {
            val demiLigne = c.tailleTexte / Conversion.rapport(page) / 2
            Demande.Texte(page.partie, page.page, borner(repere.x), borner(repere.y - demiLigne), null, "", c.tailleTexte, couleurPour(Outil.TEXTE, c))
        }
        reevaluer()
    }

    /** Valide le formulaire de texte : crée, modifie, ou (texte vidé) supprime. */
    suspend fun validerTexte(demande: Demande.Texte, texte: String): Boolean {
        _demande.value = null
        reevaluer()
        val propre = texte.trimEnd()
        if (demande.uuid == null) {
            if (propre.isBlank()) return false
            val dessin = JsonDessin.encodeToJsonElement(
                DessinTexte.serializer(),
                DessinTexte(r5(demande.x), r5(demande.y), propre, demande.taille, demande.couleur),
            ).jsonObject
            return creer(demande.partie, demande.page, "texte", dessin) != null
        }
        val existante = annotations(demande.partie).firstOrNull { it.uuid == demande.uuid } ?: return false
        if (propre.isBlank()) return supprimer(listOf(existante.uuid), listOf(existante)) > 0
        return modifierDessin(existante, JsonObject(existante.dessin + ("texte" to JsonPrimitive(propre))))
    }

    /** Remplace le dessin d'une de MES annotations (une entrée « Annuler »). */
    private suspend fun modifierDessin(a: AnnotationLocale, apres: JsonObject): Boolean = ecrire {
        val moi = moi() ?: throw TabletteNonAppairee()
        if (a.utilisateur != moi || apres == a.dessin) return@ecrire false
        _apercu.update { it.copy(remplacements = it.remplacements + (a.uuid to apres)) }
        val ok = try {
            ecrivain.remplacerDessin(a.uuid, apres)
        } finally {
            principal.postDelayed({ _apercu.update { it.copy(remplacements = it.remplacements - a.uuid) } }, DUREE_APERCU_MS)
        }
        if (ok) noter(a.partie ?: "", listOf(Operation.Modification(a.uuid, a.dessin, apres)))
        ok
    } ?: false

    fun fermerDemande() {
        _demande.value = null
        reevaluer()
    }

    // --- Symboles ---

    /** Pose le symbole choisi, centré sur le toucher (pixels de la vue de lecture). */
    suspend fun poserSymbole(page: PageAffichee, x: Float, y: Float): String? {
        val c = _choix.value
        val r = page.versRepere(x, y)
        val dessin = JsonDessin.encodeToJsonElement(
            DessinSymbole.serializer(),
            DessinSymbole(r5(borner(r.x)), r5(borner(r.y)), c.symbole, c.tailleSymbole, couleurPour(Outil.SYMBOLE, c)),
        ).jsonObject
        return creer(page.partie, page.page, "symbole", dessin)
    }

    // --- Liens de saut ---

    /** Rectangle d'écran → rectangle du repère (la rotation d'affichage peut inverser les coins). */
    fun rectangleRepere(page: PageAffichee, r: RectF): DoubleArray {
        val coins = listOf(page.versRepere(r.left, r.top), page.versRepere(r.right, r.top), page.versRepere(r.left, r.bottom), page.versRepere(r.right, r.bottom))
        val x0 = borner(coins.minOf { it.x })
        val y0 = borner(coins.minOf { it.y })
        val x1 = borner(coins.maxOf { it.x })
        val y1 = borner(coins.maxOf { it.y })
        return doubleArrayOf(r5(x0), r5(y0), r5(x1 - x0), r5(y1 - y0))
    }

    /** Un rectangle tracé avec l'outil Lien : ouvre le formulaire (page d'arrivée, libellé). */
    suspend fun demanderLien(page: PageAffichee, rectEcran: RectF) {
        val (x, y, l, h) = rectangleRepere(page, rectEcran).toList()
        if (l <= 0.0 || h <= 0.0) return
        val nb = nbPages(page.partie)
        // Par défaut : retour au début (D.S., reprise) ; depuis la première page, la page suivante.
        val cible = if (page.page > 0) 0 else min(1, max(0, (nb ?: 2) - 1))
        _demande.value = Demande.Lien(page.partie, page.page, x, y, l, h, null, ciblePage = cible, cibleY = 0.0, libelle = "", nbPages = nb)
        reevaluer()
    }

    /** Un toucher sur un de MES liens avec l'outil Lien : le modifier ou le supprimer. */
    suspend fun modifierLien(page: PageAffichee, lien: AnnotationLocale) {
        val d = runCatching { JsonApi.decodeFromJsonElement(DessinLien.serializer(), lien.dessin) }.getOrNull() ?: return
        _demande.value = Demande.Lien(page.partie, page.page, d.x, d.y, d.largeur, d.hauteur, lien.uuid, d.ciblePage, d.cibleY, d.libelle, nbPages(page.partie))
        reevaluer()
    }

    /** Valide le formulaire de lien (`ciblePage` : numéro de page du PDF, 0 = première). */
    suspend fun validerLien(demande: Demande.Lien, ciblePage: Int, cibleY: Double?, libelle: String): Boolean {
        _demande.value = null
        reevaluer()
        val dessin = JsonDessin.encodeToJsonElement(
            DessinLien.serializer(),
            DessinLien(demande.x, demande.y, demande.largeur, demande.hauteur, max(0, ciblePage), cibleY?.let { r5(borner(it)) }, libelle.trim()),
        ).jsonObject
        if (demande.uuid == null) return creer(demande.partie, demande.page, "lien", dessin) != null
        val existante = annotations(demande.partie).firstOrNull { it.uuid == demande.uuid } ?: return false
        return modifierDessin(existante, JsonObject(existante.dessin + dessin))
    }

    /** Supprime le lien ouvert dans le formulaire. */
    suspend fun supprimerLien(demande: Demande.Lien): Boolean {
        _demande.value = null
        reevaluer()
        val uuid = demande.uuid ?: return false
        return supprimer(listOf(uuid), annotations(demande.partie)) > 0
    }

    // --- Annuler / rétablir ---

    suspend fun annuler(): Boolean = ecrire {
        _apercu.value = Apercu()
        _selection.value = null
        historique.annuler(ecrivain)
    } ?: false

    suspend fun refaire(): Boolean = ecrire {
        _apercu.value = Apercu()
        _selection.value = null
        historique.refaire(ecrivain)
    } ?: false

    // ------------------------------------------------------------------------------------------
    // Reprise des annotations d'une ancienne version (§12.11)
    // ------------------------------------------------------------------------------------------

    /** Mes annotations (non supprimées) d'une partie. */
    private fun miennes(partie: String, moi: String): List<AnnotationLocale> =
        conteneur.base.annotations().deLaPartie(partie).filter { it.utilisateur == moi }.map { l ->
            val d = runCatching { kotlinx.serialization.json.Json.parseToJsonElement(l.sync.donnees).jsonObject }.getOrNull()
            AnnotationLocale(l.uuid, l.utilisateur, l.partie, l.page, l.type, d?.get("donnees") as? JsonObject ?: JsonObject(emptyMap()), false)
        }

    /**
     * Le NAS a coupé les feuilles doubles de cette version (§5.3, « decoupe ») : ses pages ne sont plus celles
     * de la précédente, les coordonnées non plus. Il transpose lui-même les annotations.
     */
    private fun coupee(p: LignePartie): Boolean = runCatching {
        val donnees = kotlinx.serialization.json.Json.parseToJsonElement(p.sync.donnees).jsonObject
        (donnees["pages"] as? JsonArray).orEmpty().any { it is JsonObject && it["decoupe"] is JsonObject }
    }.getOrDefault(false)

    /**
     * L'ancienne version la plus proche qui porte de mes annotations (null : aucune). On ne remonte pas
     * au-delà d'une version aux feuilles coupées ([coupee]), et celle-ci ne compte que si [partie] a autant de
     * pages : sinon [partie] montre les feuilles entières (remises en premier sur le site), où une demi-page
     * tomberait au mauvais endroit. Même règle que le NAS (`parties._anciennes_annotations`).
     */
    private suspend fun ancienneAnnotee(partie: String, moi: String): Pair<String, List<AnnotationLocale>>? = withContext(conteneur.io) {
        val parties = conteneur.base.parties().toutes()
        val pagesOuvertes = parties.firstOrNull { it.uuid == partie }?.nbPages
        val vues = HashSet<String>()
        var niveau = listOf(partie)
        while (niveau.isNotEmpty()) {
            vues.addAll(niveau)
            val memesPages = niveau.filter { u -> parties.none { it.uuid == u && coupee(it) } }
            val precedentes = parties
                .filter { it.remplaceePar in memesPages && it.uuid !in vues && (!coupee(it) || it.nbPages == pagesOuvertes) }
                .map { it.uuid }
            val annotees = precedentes.map { p -> p to miennes(p, moi) }.filter { it.second.isNotEmpty() }
            if (annotees.isNotEmpty()) return@withContext annotees.maxBy { it.second.size }
            niveau = precedentes
        }
        null
    }

    /**
     * La nouvelle version porte déjà au moins une de mes annotations (non supprimée) : la reprise a été
     * faite ailleurs (sur le site, sur l'autre appareil du compte, avant une réinstallation), ou j'ai
     * déjà annoté cette version. Alors on ne la propose pas, sinon tout pourrait être en double.
     * C'est la règle du NAS (`parties._anciennes_annotations`, §4.1).
     */
    private suspend fun dejaAnnotee(partie: String, moi: String): Boolean = withContext(conteneur.io) {
        conteneur.base.annotations().deLaPartie(partie).any { it.utilisateur == moi }
    }

    /**
     * La nouvelle version porte déjà des copies de mes `anciennes` annotations : au moins une à moi, même
     * page, même type, même dessin. Un trait écrit depuis l'ouverture (bandeau affiché) n'en est pas une.
     */
    private suspend fun dejaReprises(partie: String, moi: String, anciennes: List<AnnotationLocale>): Boolean = withContext(conteneur.io) {
        miennes(partie, moi).any { n -> anciennes.any { it.page == n.page && it.type == n.type && OutilsJson.egaux(it.dessin, n.dessin) } }
    }

    /** Faut-il proposer « Reprendre mes N annotations de l'ancienne version » pour cette partie ? */
    suspend fun aReprendre(partie: String): Reprise? {
        if (conteneur.reglages.fluxModule(cleReprise(partie), "").first().isNotEmpty()) return null
        val moi = moi() ?: return null
        if (dejaAnnotee(partie, moi)) return null
        val (ancienne, liste) = ancienneAnnotee(partie, moi) ?: return null
        val n = nbPages(partie)
        val hors = if (n == null) 0 else liste.count { it.page >= n }
        return Reprise(partie, ancienne, liste.size, hors)
    }

    /**
     * Copie mes annotations de l'ancienne version : nouveaux uuid, mêmes coordonnées et numéros de page ;
     * celles au-delà du nombre de pages ne sont pas copiées (et sont comptées). Une seule entrée « Annuler ».
     * Rien n'est copié si la nouvelle version en porte déjà des copies (la synchro a pu apporter celles faites
     * ailleurs entre l'affichage du bandeau et le toucher) : `ResultatReprise(0, 0)`. Ce que j'ai écrit sur la
     * nouvelle version pendant que le bandeau était affiché n'empêche rien, et reste. Null : plus rien à
     * reprendre (les anciennes ont été effacées entre-temps), le bandeau disparaît.
     */
    suspend fun reprendre(partie: String): ResultatReprise? = ecrire {
        val moi = moi() ?: throw TabletteNonAppairee()
        val (_, liste) = ancienneAnnotee(partie, moi) ?: return@ecrire null
        if (dejaReprises(partie, moi, liste)) {
            conteneur.reglages.ecrireModule(cleReprise(partie), "faite")
            return@ecrire ResultatReprise(0, 0)
        }
        val n = nbPages(partie)
        val (gardees, hors) = liste.partition { n == null || it.page < n }
        val operations = ArrayList<Operation>()
        try {
            for (a in gardees) {
                val ligne = conteneur.ecritures.creerAnnotation(partie, a.page, a.type, a.dessin)
                operations.add(Operation.Creation(ligne.uuid, CopieAnnotation(partie, a.page, a.type, a.dessin)))
            }
        } finally {
            noter(partie, operations)
        }
        conteneur.reglages.ecrireModule(cleReprise(partie), "faite")
        ResultatReprise(operations.size, hors.size)
    }

    /** « Non merci » : on ne propose plus la reprise pour cette partie. */
    suspend fun refuserReprise(partie: String) {
        conteneur.reglages.ecrireModule(cleReprise(partie), "refusee")
    }

    // ------------------------------------------------------------------------------------------
    // Coordination de la saisie au stylet (fil principal)
    // ------------------------------------------------------------------------------------------

    private class Inscription(var page: PageAffichee, var origine: PointF, var verrouille: Boolean) {
        /** La partie visible de la page, en pixels de la vue de l'écran (celle de la saisie). */
        fun zone(): RectF = RectF(page.rectangleEcran).apply { offset(origine.x, origine.y) }
    }

    /** `echelle` : page agrandie, le trait en cours est plus épais à l'écran (sur Onyx, le SDK doit le savoir). */
    private data class Activation(
        val zone: RectF,
        val exclusions: List<RectF>,
        val outil: OutilEncre,
        val styletSeulement: Boolean,
        val echelle: Double,
    )

    private val inscriptions = LinkedHashMap<Any, Inscription>()
    private val exclusions = LinkedHashMap<Any, RectF>()
    private val menus = HashSet<Any>()
    private var saisie: SaisieEncre? = null
    private var vueSaisie: View? = null
    private var derniere: Activation? = null
    private var coupures = 0
    private var surveillance: Job? = null

    /** La saisie au stylet en service (null : aucun calque affiché). Pour les tests. */
    val saisieActuelle: SaisieEncre? get() = saisie

    private fun surPrincipal(action: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) action() else principal.post(action)
    }

    /**
     * Un calque s'inscrit (ou se met à jour) : sa page, sa position dans la vue de l'écran, et s'il est
     * verrouillé. La saisie est créée et attachée à la première inscription.
     */
    fun inscrire(cle: Any, vue: View, page: PageAffichee, origine: PointF, verrouille: Boolean, fabrique: (() -> SaisieEncre)?) {
        val existante = inscriptions[cle]
        if (existante == null) {
            inscriptions[cle] = Inscription(page, PointF(origine.x, origine.y), verrouille)
        } else {
            existante.page = page
            existante.origine = PointF(origine.x, origine.y)
            existante.verrouille = verrouille
        }
        if (vueSaisie !== vue || saisie == null) attacherSaisie(vue, fabrique)
        if (surveillance == null) surveiller()
        // L'historique ne vaut que pour une partie affichée.
        if (partieHistorique != null && inscriptions.values.none { it.page.partie == partieHistorique }) {
            partieHistorique = null
            conteneur.portee.launch { historique.vider(); _annulation.value = EtatAnnulation() }
        }
        recalculerHotes()
        reevaluer()
    }

    /**
     * Ordonnée (pixels de la vue de l'écran) de l'endroit visé par le formulaire ouvert (texte, lien),
     * pour que la barre ne le cache pas ; null sans formulaire ou si sa page n'est plus affichée.
     */
    fun ordonneeDemande(): Float? {
        val d = _demande.value ?: return null
        val (partie, numero, y) = when (d) {
            is Demande.Texte -> Triple(d.partie, d.page, d.y)
            is Demande.Lien -> Triple(d.partie, d.page, d.y + d.hauteur / 2)
        }
        val i = inscriptions.values.firstOrNull { it.page.partie == partie && it.page.page == numero } ?: return null
        return (i.page.versEcran(Point(0.5, y)).y + i.origine.y).toFloat()
    }

    /** Un calque disparaît (page tournée, écran fermé). Au dernier, la saisie est détachée. */
    fun desinscrire(cle: Any) {
        if (cle !in inscriptions) return
        // Le dernier calque s'en va au milieu d'un trait : ce qui est écrit est rendu tant que sa page est connue.
        if (inscriptions.size == 1) saisie?.let { s -> if (s.estActive) sansErreur { s.desactiver() } }
        inscriptions.remove(cle)
        exclusions.remove(cle)
        menus.remove(cle)
        if (inscriptions.isEmpty()) {
            saisie?.let { s -> sansErreur { s.desactiver(); s.detacher() } }
            saisie = null
            vueSaisie = null
            derniere = null
            contactLarge = false
            surveillance?.cancel()
            surveillance = null
            _selection.value = null
            _demande.value = null
        }
        recalculerHotes()
        reevaluer()
    }

    private fun attacherSaisie(vue: View, fabrique: (() -> SaisieEncre)?) {
        saisie?.let { s -> sansErreur { s.desactiver(); s.detacher() } }
        derniere = null
        val nouvelle = runCatching { (fabrique ?: { conteneur.nouvelleSaisie() })() }.getOrNull() ?: return
        val rappel = object : SaisieEncre.Rappel {
            override fun traitTermine(points: List<PointEcran>, outil: OutilEncre) = traitSaisi(points, outil)

            override fun traitReprisParAndroid(y: Float) = gesteVu(y, auBord = true)

            override fun toucherPose() {
                dernierVol = null
                contactLarge = false
            }

            override fun contactLargeRendu() {
                contactLarge = true
            }

            override fun pince(mouvement: MouvementPince) {
                val o = inscriptions.values.firstOrNull()?.origine ?: return
                zoomLecteur?.bouger(mouvement.copy(x = mouvement.x - o.x, y = mouvement.y - o.y))
            }

            override fun pinceFinie() {
                zoomLecteur?.finir()
            }

            override fun pinceAnnulee() {
                zoomLecteur?.annuler()
            }
        }
        runCatching { nouvelle.attacher(vue, rappel) }
            .onFailure { conteneur.journal("erreur", "Saisie au stylet impossible à démarrer : ${it.message}") }
        saisie = nouvelle
        vueSaisie = vue
    }

    /** Un trait fini, en pixels de la vue de l'écran : il va à la page où il a commencé. */
    private fun traitSaisi(points: List<PointEcran>, outil: OutilEncre) {
        val premier = points.firstOrNull() ?: return
        gesteVu(points.last().y)
        val inscription = inscriptions.values.lastOrNull { !it.verrouille && it.zone().contains(premier.x, premier.y) } ?: return
        val o = inscription.origine
        val page = inscription.page
        val locaux = points.map { it.copy(x = it.x - o.x, y = it.y - o.y) }
        conteneur.portee.launch { traitTermine(page, locaux, outil) }
    }

    /** Déclare (ou retire, rect null) une zone de l'écran laissée au doigt : barre d'outils, formulaire… */
    fun declarerExclusion(cle: Any, rect: RectF?) {
        if (rect == null) exclusions.remove(cle) else exclusions[cle] = RectF(rect)
        reevaluer()
    }

    private val barres = LinkedHashMap<Any, MargesBarres>()
    private val _margesBarres = MutableStateFlow(MargesBarres(0, 0))

    /** Ce que la barre d'outils cache en haut et en bas de la vue de lecture, en pixels. */
    val margesBarres: StateFlow<MargesBarres> = _margesBarres.asStateFlow()

    /** Une barre d'outils est affichée, en haut ou en bas (`hauteur` null : elle ne l'est plus). */
    fun declarerBarre(cle: Any, enBas: Boolean, hauteur: Int?) {
        if (hauteur == null) barres.remove(cle) else barres[cle] = if (enBas) MargesBarres(0, hauteur) else MargesBarres(hauteur, 0)
        _margesBarres.value = MargesBarres(barres.values.maxOfOrNull { it.haut } ?: 0, barres.values.maxOfOrNull { it.bas } ?: 0)
    }

    /**
     * Le doigt qui vient de se poser est large, en « stylet seulement » : un pouce, ou la paume. Le lecteur le
     * compte dans une pince, mais il ne tourne pas la page et n'ouvre rien.
     */
    var contactLarge = false
        private set

    private var zoomLecteur: ZoomPage? = null

    /** Le lecteur agrandit la page sous deux doigts, même quand c'est la saisie qui les reçoit (null : pas maintenant). */
    fun brancherZoom(zoom: ZoomPage?) {
        zoomLecteur = zoom
    }

    /** Un menu ou un dialogue s'ouvre (ou se ferme) par-dessus la page : la saisie est coupée pendant ce temps. */
    fun menu(cle: Any, ouvert: Boolean) {
        val change = if (ouvert) menus.add(cle) else menus.remove(cle)
        if (change) reevaluer()
    }

    /**
     * À appeler par le lecteur juste AVANT de tourner une page (§12.8) : coupe la saisie (sur Onyx, le
     * « raw drawing »), qui reprend d'elle-même un peu après, sur les nouvelles pages. Un trait en cours est
     * gardé, sur la page où il a été écrit.
     */
    fun couper(dureeMs: Long = DELAI_REPRISE_MS) = surPrincipal {
        saisie?.let { s -> if (s.estActive) sansErreur { s.desactiver() } }
        derniere = null
        coupures++
        principal.postDelayed({
            coupures = max(0, coupures - 1)
            reevaluer()
        }, dureeMs)
    }

    /**
     * La même page va être redessinée, agrandie ou déplacée (§12.5). Sur une liseuse, le « raw drawing » empêche
     * l'écran de se rafraîchir : comme pour une page tournée, la saisie est coupée avant et reprend après.
     * Ailleurs rien ne l'impose, et une coupure ferait perdre le trait commencé aussitôt.
     */
    fun pageRedessinee() {
        if (eink) couper()
    }

    /** Barre d'outils placée par le lecteur lui-même (la barre intégrée au calque se cache). */
    fun barreExterne(presente: Boolean) {
        _barresExternes.update { max(0, it + if (presente) 1 else -1) }
    }

    private fun surveiller() {
        surveillance = conteneur.portee.launch {
            launch { if (conteneur.reglages.fluxModule(CLE_STYLET, "").first().isNotEmpty()) stylet.retenir() }
            launch { conteneur.bus.commandes.collect { couper() } }
            launch {
                conteneur.etatScene.modeScene.collect { enScene ->
                    surPrincipal {
                        // En scène, les annotations sont verrouillées (§12.10) : retour à la lecture.
                        if (enScene) {
                            _choix.update { it.copy(outil = Outil.AUCUN) }
                            _selection.value = null
                            _demande.value = null
                        }
                        reevaluer()
                    }
                }
            }
            launch { conteneur.reglagesActuels.collect { surPrincipal { reevaluer() } } }
        }
    }

    private fun recalculerHotes() {
        // Entre deux pages (plus aucun calque), la dernière valeur reste : la barre ne change pas de forme.
        // Ni quand on agrandit la page : tout se règle sur la page entière.
        inscriptions.values.minOfOrNull { it.page.entiere.decoupe.y0.toFloat() }?.let { _blancEnHaut.value = max(0f, it) }
        val libres = inscriptions.entries.filter { !it.value.verrouille }
        _hote.value = libres.minWithOrNull(compareBy({ it.value.page.entiere.decoupe.x0 }, { it.value.page.entiere.decoupe.y0 }))?.key
        _hotesReprise.value = inscriptions.entries.groupBy { it.value.page.partie }
            .mapValues { (_, liste) -> liste.minWith(compareBy({ it.value.page.position }, { it.value.page.entiere.decoupe.x0 })).key }
    }

    /** Le style du trait en cours (couleur, largeur à l'échelle de la page affichée). */
    fun styleEncre(outil: OutilEncre): StyleEncre {
        val c = _choix.value
        val page = inscriptions.values.firstOrNull()?.page
        val surligneur = outil == OutilEncre.SURLIGNEUR
        val epaisseur = if (surligneur) c.epaisseurSurligneur else c.epaisseurStylo
        val largeur = if (page == null) 3f else Geometrie.largeurTrait(epaisseur, if (surligneur) 1.0 else 0.8, page.tailleRepere.largeur, page.echelle).toFloat()
        return StyleEncre(
            couleur = Peintre.couleur(couleurPour(if (surligneur) Outil.SURLIGNEUR else Outil.STYLO, c)),
            largeurPx = max(1f, largeur),
            opacite = if (surligneur) Palettes.OPACITE_SURLIGNEUR.toFloat() else 1f,
        )
    }

    /** Active la saisie si un outil d'écriture est choisi et que rien ne s'y oppose ; sinon la coupe. */
    fun reevaluer() = surPrincipal {
        val s = saisie ?: return@surPrincipal
        val outil = _choix.value.outil.outilEncre
        val zones = inscriptions.values.filter { !it.verrouille }.map { it.zone() }
        val active = outil != null && zones.isNotEmpty() && !conteneur.etatScene.enScene && menus.isEmpty() &&
            coupures == 0 && _demande.value == null
        if (!active) {
            if (s.estActive || derniere != null) sansErreur { s.desactiver() }
            derniere = null
            return@surPrincipal
        }
        val zone = RectF(zones[0])
        for (z in zones.drop(1)) zone.union(z)
        val activation = Activation(
            zone, exclusions.values.map { RectF(it) }, outil, conteneur.reglagesActuels.value.styletSeulement,
            inscriptions.values.first().page.echelle,
        )
        if (activation == derniere && s.estActive) return@surPrincipal
        runCatching { s.activer(activation.zone, activation.exclusions, activation.outil) }
            .onFailure { conteneur.journal("erreur", "Saisie au stylet non activée : ${it.message}") }
        derniere = activation
    }
}
