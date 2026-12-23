package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.ElementSetlist
import fr.partitions.noyau.navigation.Bandeau
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.Defilement
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.EtatSetlist
import fr.partitions.noyau.navigation.FluxSetlist
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.MorceauSetlist
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.navigation.OeuvreSetlist
import fr.partitions.noyau.navigation.PageSpeciale
import fr.partitions.noyau.navigation.PartieSetlist
import fr.partitions.noyau.navigation.PreparationSetlist
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File
import kotlin.math.roundToLong

/** Ce qu'on lit : une partie seule, ou une setlist (§12.6). */
sealed interface ContenuLecture {
    /** Une partie hors setlist, ouverte à `position` (Lecture.derniere_position, L11). */
    data class Partie(val partie: PartieLue, val position: Int = 0) : ContenuLecture

    /**
     * Une setlist : ses éléments (§5.4) et ce qu'il faut à `PreparationSetlist` (noyau) pour en faire
     * un seul flux de pages. `parties` : les parties citées par « ma partie » (uuid → partie) ;
     * `recues` : les partitions reçues sur cette tablette (uuid de l'import → partie).
     */
    data class Setlist(
        val uuid: String,
        val titre: String,
        /** Formation de la setlist (« ma partie » et sélecteur rapide dans son contexte). */
        val ensemble: String?,
        val elements: List<ElementSetlist>,
        val oeuvres: Map<String, OeuvreSetlist>,
        val maPartie: Map<String, String?>,
        val parties: Map<String, PartieLue>,
        val recues: Map<String, PartieLue> = emptyMap(),
        /** Élément par lequel commencer (null : le premier). */
        val element: String? = null,
        /**
         * Position où reprendre dans cet élément (place gardée à la recréation de l'écran, ou
         * « Reprendre » en scène) ; null : son début. Ignorée si l'élément n'existe plus.
         */
        val position: Int? = null,
        /** Setlist de concert datée d'aujourd'hui : le lecteur propose le mode scène. */
        val concertDuJour: Boolean = false,
    ) : ContenuLecture
}

/** Ce qui empêche d'afficher une partie (l'écran l'explique et propose quoi faire). */
enum class ProblemeLecture { INTROUVABLE, PAS_TELECHARGEE, ILLISIBLE, SETLIST_VIDE }

sealed interface EtatSession {
    data object Chargement : EtatSession
    data class Probleme(val probleme: ProblemeLecture, val detail: String? = null) : EtatSession
    data object Pret : EtatSession
}

/** Une image prête et sa place à l'écran (pixels de la vue de lecture). */
data class TuileDessinee(val image: Bitmap, val gauche: Int, val haut: Int)

/** Une page à l'écran : le contrat avec le calque d'annotations, ses images, et son seuil de contraste. */
data class PageDessinee(val affichee: PageAffichee, val tuiles: List<TuileDessinee>, val seuil: Int?)

/**
 * La ligne de séparation de la demi-page (§12.6) : sa hauteur à l'écran et de quoi convertir une
 * hauteur touchée en coupure (repère de lecture, §5.3) pour la page du bas.
 */
data class LigneCoupure(
    val y: Double,
    val partie: String,
    val page: Int,
    val pageY: Double,
    val pageHauteur: Double,
    val min: Double,
    val max: Double,
    /** La coupure peut être déplacée et enregistrée (vraie partie, en répétition). */
    val modifiable: Boolean,
) {
    fun coupurePour(yEcran: Double): Double = ((yEcran - pageY) / pageHauteur).coerceIn(min, max).coerceIn(0.0, 1.0)
}

/** Tout ce que l'écran de lecture dessine, prêt d'un coup (§12.5 : jamais d'état intermédiaire). */
data class Affichage(
    /** Augmente à chaque nouvel écran (un nettoyage e-ink est compté par écran). */
    val numero: Long,
    val pages: List<PageDessinee>,
    val ligneCoupure: LigneCoupure?,
    /** Page plein écran d'une setlist (pause, tacet, partition manquante…). */
    val speciale: PageSpeciale?,
    /** « 3/7 » en setlist. */
    val repere: String?,
    /** Numéro (1 = première) de la page lue dans le PDF, et nombre de pages. */
    val pageLue: Int?,
    val nbPages: Int?,
    val bandeau: Bandeau?,
    /** Un lien a été suivi : le bouton « ← retour » est affiché. */
    val retourLien: Boolean,
    val titre: String,
    val libelle: String,
    /** La partie du morceau affiché (null sur une page spéciale). */
    val partie: PartieLue?,
    /** Clé de l'élément de setlist affiché (null hors setlist). */
    val element: String?,
    val position: Int?,
    val mode: ModePage,
    val theme: ThemeLecture,
    /** Cet écran vient d'une page tournée (pas d'un changement de thème ou de coupure). */
    val tournee: Boolean = false,
    /**
     * Navigation du morceau affiché (null sur une page spéciale) : contexte et état de lecture du
     * noyau, pour les modules qui suivent la lecture (tourne-page minuté).
     */
    val contexte: ContextePartie? = null,
    val etatLecture: EtatLecture? = null,
    /** Reste-t-il un écran avant celui-ci, et après (boutons « ‹ » et « › » des outils d'annotation) ? */
    val aPrecedente: Boolean = false,
    val aSuivante: Boolean = false,
    /** Le bandeau « Ensuite » cacherait le bas de la page : l'afficher en petit (téléphone). */
    val bandeauReduit: Boolean = false,
)

/** Ce que la session signale au reste de l'appli (écritures locales, journal). */
class RappelsLecture(
    /** Hors setlist : la position lue a changé (Lecture.derniere_position, L11). */
    val position: (partie: String, position: Int) -> Unit = { _, _ -> },
    /** Une partie vient d'être ouverte (parties récentes, périmètre). */
    val ouverture: (partie: String) -> Unit = {},
    /** La coupure de la demi-page a été déplacée au doigt (Partie.pages, §5.3). */
    val coupure: (partie: String, page: Int, valeur: Double) -> Unit = { _, _, _ -> },
    val journal: (niveau: String, message: String) -> Unit = { _, _ -> },
    /**
     * Les annotations de cette partie sont-elles déjà lues ? Un écran n'est publié qu'avec elles (comme
     * avec ses images) : la page et ses annotations arrivent dans la même image (§12.9).
     */
    val annotationsLues: (partie: String) -> Boolean = { true },
    /** Attend que les annotations de cette partie soient lues (borné : une base lente ne bloque pas la page). */
    val lireAnnotations: suspend (partie: String) -> Unit = {},
)

/**
 * La lecture en cours (§12.5, §12.6) : ce qui est lu, la position, et l'écran à afficher.
 *
 * Toutes les règles de navigation viennent du noyau (`Navigation`, `FluxSetlist`,
 * `PreparationSetlist`, `Geometrie`) : la session leur donne les pages et la taille de l'écran, puis
 * prépare les images. Un nouvel écran n'est publié dans [affichage] que lorsque toutes ses images (et
 * les annotations de ses pages, voir [RappelsLecture.annotationsLues]) sont prêtes : l'ancienne page
 * reste affichée jusque-là (un seul rafraîchissement e-ink). Les écrans
 * suivant et précédent sont rendus à l'avance : tourner la page est alors immédiat.
 *
 * Les méthodes sont appelées sur le fil principal (l'écran) ; [portee] y lance les attentes.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class SessionLecture(
    private val rendu: RenduPages,
    private val portee: CoroutineScope,
    private val rappels: RappelsLecture = RappelsLecture(),
    private val horloge: () -> Long = System::nanoTime,
) {
    private val etatFlux = MutableStateFlow<EtatSession>(EtatSession.Chargement)
    val etat: StateFlow<EtatSession> = etatFlux.asStateFlow()

    private val affichageFlux = MutableStateFlow<Affichage?>(null)
    val affichage: StateFlow<Affichage?> = affichageFlux.asStateFlow()

    private val morceauxFlux = MutableStateFlow<List<MorceauSetlist>>(emptyList())

    /** Les éléments de la setlist (liste « aller à ») ; vide hors setlist. */
    val morceaux: StateFlow<List<MorceauSetlist>> = morceauxFlux.asStateFlow()

    private val contenuFlux = MutableStateFlow<ContenuLecture?>(null)

    /** Ce qui est ouvert (pour l'écran : setlist du jour, éléments, formation). */
    val contenuCourant: StateFlow<ContenuLecture?> = contenuFlux.asStateFlow()

    var contenu: ContenuLecture?
        get() = contenuFlux.value
        private set(valeur) {
            contenuFlux.value = valeur
        }
    private var ecran: Taille? = null
    private var modeVoulu = ModePage()
    var theme: ThemeLecture = ThemeLecture.ORIGINAL
        private set

    private val tailles = HashMap<File, List<Taille>>()
    private val illisibles = HashMap<File, String>()
    private var mises: Map<String, MiseEnPage> = emptyMap()

    // Navigation du noyau : une partie seule (contexte + état), ou une setlist (flux + état).
    private var contexte: ContextePartie? = null
    private var etatPartie: EtatLecture? = null
    private var flux: FluxSetlist? = null
    private var etatSetlist: EtatSetlist? = null

    /** Parties choisies pendant la séance dans une setlist (sélecteur rapide), par œuvre. */
    private val choixSeance = HashMap<String, PartieLue>()
    private val coupuresProvisoires = HashMap<Pair<String, Int>, Double>()

    private var preparation: Job? = null
    private var numeroCible = 0L
    private var numeroAffiche = 0L
    private var tuilesAffichees: Set<Tuile> = emptySet()
    private var tuilesAvant: Set<Tuile> = emptySet()
    private var debutTournage: Long? = null
    private val ouvertures = HashSet<String>()
    private var positionSignalee: Pair<String, Int>? = null

    /** Durée du dernier tournage de page, de la commande à l'écran publié (ms). */
    var dernierTournageMs: Double? = null
        private set

    /** Écran trop bas pour une page entière (téléphone couché), voir [dimensionner]. */
    private var ecranBas = false

    /** Hauteurs de la barre du lecteur et du bandeau « Ensuite », en pixels, voir [dimensionner]. */
    private var hautReserve = 0
    private var basReserve = 0

    /**
     * Le mode réellement utilisé. « Deux pages » seulement sur un écran plus large que haut. Sur un écran
     * couché et bas (téléphone), une page entière serait haute comme la main : quel que soit le mode
     * choisi, la page prend toute la largeur et avance par écran, comme en défilement. Le choix reste
     * enregistré : il revient dès que l'écran est redressé.
     */
    val modeEffectif: ModePage
        get() {
            val e = ecran ?: return modeVoulu
            return when {
                ecranBas && e.largeur > e.hauteur -> ModePage(ModePage.DEFILEMENT)
                modeVoulu.type == ModePage.DEUX_PAGES && e.largeur <= e.hauteur -> ModePage(ModePage.UNE_PAGE)
                else -> modeVoulu
            }
        }

    // ------------------------------------------------------------------------------------------
    // Entrées
    // ------------------------------------------------------------------------------------------

    /** Ouvre un contenu (lit la taille des pages de chaque PDF), au début ou à la position demandée. */
    suspend fun ouvrir(nouveau: ContenuLecture) {
        // Les tailles d'abord : tant qu'elles manquent, l'écran précédent reste (pas de « partition
        // manquante » affichée un instant pendant le chargement).
        chargerTailles(fichiersDe(nouveau))
        contenu = nouveau
        positionSignalee = null
        choixSeance.clear()
        coupuresProvisoires.clear()
        construire(garderPosition = false)
    }

    /** Les données ont changé (synchro, coupure enregistrée…) : on reconstruit en gardant la position. */
    suspend fun mettreAJour(nouveau: ContenuLecture) {
        if (contenu == null) return ouvrir(nouveau)
        chargerTailles(fichiersDe(nouveau))
        contenu = nouveau
        construire(garderPosition = true)
    }

    /** La partie, la setlist ou la partition reçue demandée n'existe pas (ou plus) sur la tablette. */
    fun introuvable() {
        if (contenu == null) probleme(ProblemeLecture.INTROUVABLE)
    }

    /**
     * Taille de la zone de lecture, en pixels. `ecranBas` : la fenêtre est trop basse pour une page
     * entière (`TailleEcran.HAUTEUR_BASSE_DP`), voir [modeEffectif]. `hautReserve` : la hauteur de la barre
     * du lecteur, qu'elle soit affichée ou non ; `basReserve` : en setlist, celle du bandeau « Ensuite ». La page
     * se place entre les deux s'il y a la place ([MiseEnPage.decalage]). Tout arrive ensemble : la première
     * page est tout de suite à sa place.
     */
    fun dimensionner(largeur: Int, hauteur: Int, ecranBas: Boolean = false, hautReserve: Int = 0, basReserve: Int = 0) {
        if (largeur <= 0 || hauteur <= 0) return
        val nouvelle = Taille(largeur.toDouble(), hauteur.toDouble())
        if (nouvelle == ecran && ecranBas == this.ecranBas && hautReserve == this.hautReserve && basReserve == this.basReserve) return
        this.ecranBas = ecranBas
        this.hautReserve = hautReserve
        this.basReserve = basReserve
        ecran = nouvelle
        construire(garderPosition = true)
    }

    fun definirMode(mode: ModePage) {
        if (mode == modeVoulu) return
        modeVoulu = mode
        construire(garderPosition = true)
    }

    fun definirTheme(nouveau: ThemeLecture) {
        if (nouveau == theme) return
        theme = nouveau
        afficher(tournage = false)
    }

    /** Une commande du noyau (suivante, précédente, retour, lien, morceau suivant…). */
    fun appliquer(commande: Commande) {
        val ctx = contexte
        val f = flux
        when {
            ctx != null -> {
                val etat = etatPartie ?: return
                if (commande is Commande.MorceauSuivant || commande is Commande.MorceauPrecedent || commande is Commande.AllerAElement) return
                val nouveau = Navigation.appliquer(ctx, etat, commande).etat
                if (nouveau == etat) return
                etatPartie = nouveau
            }
            f != null -> {
                val etat = etatSetlist ?: return
                val nouveau = f.appliquer(etat, commande).etat ?: return
                if (nouveau == etat) return
                etatSetlist = nouveau
            }
            else -> return
        }
        afficher(tournage = true)
    }

    /** Un toucher sur un lien posé sur `page` (§12.6). */
    fun suivreLien(page: PageAffichee, ciblePage: Int, cibleY: Double?) =
        appliquer(Commande.Lien(page.position, ciblePage, cibleY))

    /** Va au début d'un élément de la setlist (liste « aller à »). */
    fun allerAElement(cle: String) = appliquer(Commande.AllerAElement(cle))

    /** Déplace la ligne de la demi-page (aperçu immédiat, sans rien enregistrer). */
    fun deplacerCoupure(valeur: Double) {
        val ligne = affichageFlux.value?.ligneCoupure ?: return
        if (!ligne.modifiable) return
        coupuresProvisoires[cleCourante() to ligne.page] = valeur.coerceIn(ligne.min, ligne.max)
        afficher(tournage = false)
    }

    /** Fin du geste : la coupure est enregistrée dans Partie.pages (arrondie à 4 décimales). */
    fun enregistrerCoupure() {
        val ligne = affichageFlux.value?.ligneCoupure ?: return
        val valeur = coupuresProvisoires[cleCourante() to ligne.page] ?: return
        if (!ligne.modifiable) return
        rappels.coupure(ligne.partie, ligne.page, Math.round(valeur * 10_000) / 10_000.0)
    }

    /**
     * Sélecteur rapide (§12.6) : dans une setlist, lit une autre partie de l'œuvre du morceau courant
     * pendant cette séance (rien n'est enregistré), depuis le début du morceau.
     */
    suspend fun changerPartieDuMorceau(oeuvre: String, partie: PartieLue) {
        val c = contenu as? ContenuLecture.Setlist ?: return
        chargerTailles(listOfNotNull(partie.fichier))
        choixSeance[oeuvre] = partie
        val element = etatSetlist?.element
        construire(garderPosition = true)
        if (element != null) flux?.ouvrir(element)?.let { etatSetlist = it }
        afficher(tournage = true)
    }

    /**
     * Retour au premier plan : les images des écrans voisins ont pu être rendues à Android pendant que
     * l'appli était cachée (`onTrimMemory`, seul l'écran affiché est gardé). On les prépare de nouveau,
     * sans rien republier : l'écran affiché ne bouge pas (pas de nettoyage e-ink), et la page suivante
     * redevient immédiate (L2).
     */
    fun preparerVoisins() {
        if (etatFlux.value !is EtatSession.Pret) return
        val vue = vueCourante() ?: return
        val plan = ArrayList<Pair<Tuile, Priorite>>()
        cibler(vue).tuiles.forEach { plan.add(it to Priorite.VISIBLE) }
        tuilesDe(vueApres(Commande.Suivante)).forEach { plan.add(it to Priorite.SUIVANTE) }
        tuilesDe(vueApres(Commande.Precedente)).forEach { plan.add(it to Priorite.PRECEDENTE) }
        rendu.planifier(plan)
    }

    /** Fermeture de l'écran : plus rien à épingler, plus d'attente. */
    fun fermer() {
        preparation?.cancel()
        rendu.epingler(emptyList())
    }

    // ------------------------------------------------------------------------------------------
    // Construction
    // ------------------------------------------------------------------------------------------

    private fun fichiersDe(c: ContenuLecture): List<File> = when (c) {
        is ContenuLecture.Partie -> listOfNotNull(c.partie.fichier)
        is ContenuLecture.Setlist -> (avecChoix(c).parties.values + c.recues.values).mapNotNull { it.fichier }
    }

    private suspend fun chargerTailles(fichiers: List<File>) {
        for (f in fichiers.distinct()) {
            if (f in tailles || f in illisibles) continue
            try {
                tailles[f] = rendu.tailles(f)
            } catch (e: CancellationException) {
                throw e
            } catch (e: PdfIllisible) {
                illisibles[f] = e.message ?: PdfIllisible.TEXTE
                rappels.journal("attention", "Partition illisible (${f.name}) : ${e.cause?.message ?: e.message}")
            } catch (e: Exception) {
                // Toute autre erreur du moteur : la partie est illisible, l'appli continue.
                illisibles[f] = PdfIllisible.TEXTE
                rappels.journal("erreur", "Ouverture impossible (${f.name}) : ${e.message}")
            }
        }
    }

    /** La setlist avec les parties choisies pendant la séance. */
    private fun avecChoix(c: ContenuLecture.Setlist): ContenuLecture.Setlist {
        if (choixSeance.isEmpty()) return c
        return c.copy(
            maPartie = c.maPartie + choixSeance.mapValues { it.value.uuid },
            parties = c.parties + choixSeance.values.associateBy { it.uuid },
        )
    }

    private fun lisible(f: File?): List<Taille>? = f?.let { if (it in illisibles) null else tailles[it]?.takeIf { t -> t.isNotEmpty() } }

    private fun defilementDe(mise: MiseEnPage, mode: ModePage): Defilement? =
        if (mode.type == ModePage.DEFILEMENT) Defilement(mise.ecran.hauteur, mise.pagesDefilement) else null

    private fun memeContexte(a: ContextePartie?, b: ContextePartie?): Boolean =
        a != null && b != null && a.positions == b.positions && a.mode == b.mode && a.hauts == b.hauts && a.hauteurEcran == b.hauteurEcran

    private fun construire(garderPosition: Boolean) {
        val c = contenu ?: return
        val e = ecran ?: return
        val mode = modeEffectif
        val disposition = MiseEnPage.disposition(mode)
        when (c) {
            is ContenuLecture.Partie -> {
                val f = c.partie.fichier ?: return probleme(ProblemeLecture.PAS_TELECHARGEE)
                illisibles[f]?.let { return probleme(ProblemeLecture.ILLISIBLE, it) }
                val t = tailles[f] ?: return
                if (t.isEmpty()) return probleme(ProblemeLecture.ILLISIBLE, PdfIllisible.TEXTE)
                val mise = MiseEnPage(c.partie, t, e, disposition, hautReserve, basReserve)
                nettoyerCoupures(CLE_PARTIE, mise)
                mises = mapOf(CLE_PARTIE to mise)
                val ancien = contexte
                val ancienEtat = etatPartie
                val nouveau = ContextePartie(mise.positions, mode, defilementDe(mise, mode))
                etatPartie = when {
                    garderPosition && ancienEtat != null && memeContexte(ancien, nouveau) -> ancienEtat
                    garderPosition && ancienEtat != null -> Navigation.allerA(nouveau, ancienEtat.position)
                    else -> Navigation.allerA(nouveau, c.position)
                }
                contexte = nouveau
                flux = null
                etatSetlist = null
            }
            is ContenuLecture.Setlist -> {
                val s = avecChoix(c)
                val partiesSetlist = s.parties.mapValues { (_, p) ->
                    val t = lisible(p.fichier)
                    val nb = t?.size ?: p.nbPagesFiche
                    PartieSetlist(p.libelle, nb, p.ordreValide(nb), disponible = t != null)
                }
                val recues = s.recues.mapNotNull { (imp, p) -> lisible(p.fichier)?.let { imp to it.size } }.toMap()
                val imports = s.elements.filter { it.type == "fichier" }.associate { it.cle to it.import }
                val morceaux = PreparationSetlist.preparer(s.elements, s.oeuvres, s.maPartie, partiesSetlist, recues).map { m ->
                    // Un PDF présent mais illisible : la page spéciale le dit au lieu de « manquante ».
                    val fichier = when (m.type) {
                        "fichier" -> imports[m.cle]?.let { s.recues[it]?.fichier }
                        else -> m.partie?.let { s.parties[it]?.fichier }
                    }
                    if (m.etat !in PreparationSetlist.JOUABLES && fichier != null && fichier in illisibles) m.copy(motif = MOTIF_ILLISIBLE) else m
                }
                if (morceaux.isEmpty()) {
                    morceauxFlux.value = emptyList()
                    return probleme(ProblemeLecture.SETLIST_VIDE)
                }
                val nouvellesMises = morceaux.filter { it.etat in PreparationSetlist.JOUABLES }.associate { m ->
                    val partie = if (m.etat == "partie") s.parties.getValue(m.partie!!) else s.recues.getValue(imports.getValue(m.cle)!!)
                    m.cle to MiseEnPage(partie, tailles.getValue(partie.fichier!!), e, disposition, hautReserve, basReserve)
                }
                nouvellesMises.forEach { (cle, mise) -> nettoyerCoupures(cle, mise) }
                val ancienFlux = flux
                val ancienEtat = etatSetlist
                val pagesDefilement: Map<String, List<PageDefilement>> = nouvellesMises.mapValues { it.value.pagesDefilement }
                val nouveauFlux = FluxSetlist(morceaux, mode, e.hauteur, pagesDefilement)
                mises = nouvellesMises
                etatSetlist = when {
                    garderPosition && ancienEtat != null && morceaux.any { it.cle == ancienEtat.element } -> {
                        val avant = ancienFlux?.contexte(ancienEtat.element)
                        val apres = nouveauFlux.contexte(ancienEtat.element)
                        when {
                            avant == null && apres == null -> ancienEtat
                            memeContexte(avant, apres) -> ancienEtat
                            else -> nouveauFlux.ouvrir(ancienEtat.element, ancienEtat.position)
                        }
                    }
                    // La position de reprise ne vaut que pour son élément : s'il a disparu, début de la setlist.
                    else -> nouveauFlux.ouvrir(s.element, s.position?.takeIf { morceaux.any { m -> m.cle == s.element } })
                }
                flux = nouveauFlux
                morceauxFlux.value = morceaux
                contexte = null
                etatPartie = null
            }
        }
        etatFlux.value = EtatSession.Pret
        afficher(tournage = false)
    }

    /** Une coupure provisoire disparaît dès que les données la contiennent (enregistrement fait). */
    private fun nettoyerCoupures(cle: String, mise: MiseEnPage) {
        coupuresProvisoires.entries.removeAll { (k, v) -> k.first == cle && mise.coupures[k.second]?.let { Math.abs(it - v) < 1e-3 } == true }
    }

    private fun probleme(p: ProblemeLecture, detail: String? = null) {
        preparation?.cancel()
        etatFlux.value = EtatSession.Probleme(p, detail)
    }

    // ------------------------------------------------------------------------------------------
    // Écran : ce que dit la navigation, puis les images
    // ------------------------------------------------------------------------------------------

    /** Ce que la navigation du noyau demande d'afficher pour un état. */
    private class Vue(
        val cle: String,
        val elements: List<ElementEcran>,
        val speciale: PageSpeciale?,
        val repere: String?,
        val bandeau: Bandeau?,
        val retour: Boolean,
        val position: Int?,
    )

    private fun cleCourante(): String = etatSetlist?.element ?: CLE_PARTIE

    private fun vuePartie(ctx: ContextePartie, e: EtatLecture) =
        Vue(CLE_PARTIE, Navigation.ecran(ctx, e), null, null, null, e.retour != null, e.position)

    private fun vueSetlist(f: FluxSetlist, e: EtatSetlist): Vue {
        val a = f.affichage(e)
        return Vue(e.element, a.ecran, a.special, a.repere, a.bandeau, e.retour != null, e.position)
    }

    private fun vueCourante(): Vue? {
        contexte?.let { ctx -> return etatPartie?.let { vuePartie(ctx, it) } }
        flux?.let { f -> return etatSetlist?.let { vueSetlist(f, it) } }
        return null
    }

    /** L'écran qu'on aurait après une commande (pour préparer les pages à l'avance), ou null au bord. */
    private fun vueApres(commande: Commande): Vue? {
        contexte?.let { ctx ->
            val e = etatPartie ?: return null
            val r = Navigation.appliquer(ctx, e, commande)
            return if (r.bord != null || r.etat == e) null else vuePartie(ctx, r.etat)
        }
        flux?.let { f ->
            val e = etatSetlist ?: return null
            val r = f.appliquer(e, commande)
            val n = r.etat ?: return null
            return if (r.bord != null || n == e) null else vueSetlist(f, n)
        }
        return null
    }

    private class Cible(
        val vue: Vue,
        val mise: MiseEnPage?,
        val pages: List<Pair<PageAffichee, List<TuilePlacee>>>,
        val ligne: LigneCoupure?,
    ) {
        val tuiles: Set<Tuile> = pages.flatMap { p -> p.second.map { it.tuile } }.toSet()
    }

    private fun cibler(vue: Vue): Cible {
        val mise = mises[vue.cle]
        if (mise == null || vue.speciale != null) return Cible(vue, null, emptyList(), null)
        val provisoires = coupuresProvisoires.filterKeys { it.first == vue.cle }.mapKeys { it.key.second }
        val dessin = mise.dessin(vue.elements, provisoires)
        val pages = dessin.morceaux.map { m -> mise.pageAffichee(m) to mise.tuiles(m) }
        val ligne = dessin.separation?.let { y ->
            val bas = dessin.morceaux.first { it.place == "bas" }
            val p = mise.placements[bas.page]
            LigneCoupure(
                y = y, partie = mise.partie.uuid, page = bas.page, pageY = bas.pageY, pageHauteur = bas.pageHauteur,
                min = p.boiteLecture.y0, max = p.boiteLecture.y1, modifiable = mise.partie.modifiable,
            )
        }
        return Cible(vue, mise, pages, ligne)
    }

    private fun tuilesDe(vue: Vue?): List<Tuile> = vue?.let { v -> cibler(v).tuiles.toList() } ?: emptyList()

    /** Fichier du premier morceau jouable après l'élément courant (le 2e document gardé ouvert). */
    private fun fichierSuivant(): File? {
        val f = flux ?: return null
        val e = etatSetlist ?: return null
        val liste = f.morceaux
        val i = liste.indexOfFirst { it.cle == e.element }
        return liste.drop(i + 1).firstNotNullOfOrNull { m -> mises[m.cle]?.partie?.fichier }
    }

    private var relances = 0

    /** Prépare l'écran courant : publié tout de suite si tout est prêt, sinon dès que les images le sont. */
    private fun afficher(tournage: Boolean) {
        val vue = vueCourante() ?: return
        val cible = cibler(vue)
        if (tournage) debutTournage = horloge()
        val numero = ++numeroCible

        val plan = ArrayList<Pair<Tuile, Priorite>>()
        cible.tuiles.forEach { plan.add(it to Priorite.VISIBLE) }
        tuilesDe(vueApres(Commande.Suivante)).forEach { plan.add(it to Priorite.SUIVANTE) }
        tuilesDe(vueApres(Commande.Precedente)).forEach { plan.add(it to Priorite.PRECEDENTE) }
        rendu.garder(listOfNotNull(cible.mise?.partie?.fichier, fichierSuivant()))
        // Ce qui est à l'écran et ce qu'on prépare ne doit jamais être réutilisé pendant l'attente.
        rendu.epingler(tuilesAffichees + tuilesAvant + cible.tuiles)
        val attentes = rendu.planifier(plan)

        val visibles = cible.tuiles.map { attentes.getValue(it) }
        val seuilsManquants = seuilsAPreparer(cible)
        val annotationsManquantes = cible.pages.map { it.first.partie }.distinct().filterNot(rappels.annotationsLues)
        preparation?.cancel()
        if (seuilsManquants.isEmpty() && annotationsManquantes.isEmpty() &&
            visibles.all { it.isCompleted && it.getCompletionExceptionOrNull() == null }
        ) {
            publier(cible, attentes, numero)
            return
        }
        preparation = portee.launch {
            try {
                for (d in visibles) d.await()
                for ((f, page) in seuilsManquants) rendu.seuil(f, page)
                for (partie in annotationsManquantes) rappels.lireAnnotations(partie)
                if (numero == numeroCible) {
                    relances = 0
                    publier(cible, attentes, numero)
                }
            } catch (e: CancellationException) {
                // Une image annulée par un autre plan alors que cet écran est toujours voulu : on relance.
                if (isActive && numero == numeroCible && relances++ < 3) afficher(tournage = false) else throw e
            } catch (e: Throwable) {
                // Même une Error (mémoire insuffisante) : un message sur cette partie, jamais l'appli fermée en scène.
                if (numero == numeroCible) renduImpossible(cible, e)
            }
        }
    }

    private fun seuilsAPreparer(cible: Cible): List<Pair<File, Int>> {
        if (!ThemesLecture.demandeSeuil(theme)) return emptyList()
        val f = cible.mise?.partie?.fichier ?: return emptyList()
        return cible.pages.map { it.first.page }.distinct().filter { rendu.seuilConnu(f, it) == null }.map { f to it }
    }

    private fun publier(cible: Cible, attentes: Map<Tuile, Deferred<Bitmap>>, numero: Long) {
        val vue = cible.vue
        val mise = cible.mise
        val f = mise?.partie?.fichier
        val pages = cible.pages.map { (affichee, tuiles) ->
            PageDessinee(
                affichee,
                tuiles.map { t -> TuileDessinee(attentes.getValue(t.tuile).getCompleted(), t.gauche, t.haut) },
                if (ThemesLecture.demandeSeuil(theme) && f != null) rendu.seuilConnu(f, affichee.page) else null,
            )
        }
        tuilesAvant = tuilesAffichees
        tuilesAffichees = cible.tuiles
        rendu.epingler(tuilesAffichees + tuilesAvant)
        numeroAffiche = numero

        val morceau = flux?.morceaux?.firstOrNull { it.cle == vue.cle }
        val partie = mise?.partie
        val page = vue.position?.let { p -> mise?.positions?.getOrNull(p) }
        val nouveau = Affichage(
            numero = numero,
            pages = pages,
            ligneCoupure = cible.ligne,
            speciale = vue.speciale,
            repere = vue.repere,
            pageLue = page?.let { it + 1 },
            nbPages = mise?.tailles?.size,
            bandeau = vue.bandeau,
            retourLien = vue.retour,
            titre = morceau?.titre ?: partie?.titre ?: "",
            libelle = if (morceau != null) (if (morceau.etat in PreparationSetlist.JOUABLES) morceau.libelle else morceau.motif) else partie?.libelle ?: "",
            partie = partie,
            element = flux?.let { vue.cle },
            position = vue.position,
            mode = modeEffectif,
            theme = theme,
            tournee = debutTournage != null,
            contexte = contexte ?: flux?.contexte(vue.cle),
            etatLecture = etatPartie ?: etatSetlist?.takeIf { it.position != null }?.let { EtatLecture(it.position!!, it.demi, it.decalage, it.retour) },
            aPrecedente = vueApres(Commande.Precedente) != null,
            aSuivante = vueApres(Commande.Suivante) != null,
            bandeauReduit = mise != null && pages.any { mise.ecran.hauteur - it.affichee.rectangleEcran.bottom < basReserve },
        )
        affichageFlux.value = nouveau
        debutTournage?.let { debut ->
            dernierTournageMs = (horloge() - debut) / 1_000_000.0
            debutTournage = null
        }
        signaler(nouveau)
        prechargerSeuils()
    }

    /** Positions et ouvertures : écrites par l'appli (Lecture, parties récentes). */
    private fun signaler(a: Affichage) {
        val partie = a.partie ?: return
        if (!partie.modifiable) return
        if (ouvertures.add(partie.uuid)) rappels.ouverture(partie.uuid)
        if (a.element == null && a.position != null) {
            val signal = partie.uuid to a.position
            val avant = positionSignalee
            positionSignalee = signal
            // La position d'ouverture n'est pas une nouvelle lecture : on n'écrit qu'un changement.
            if (avant != null && avant != signal) rappels.position(partie.uuid, a.position)
        }
    }

    /** Contraste élevé : prépare en arrière-plan les seuils des pages suivantes. */
    private fun prechargerSeuils() {
        if (!ThemesLecture.demandeSeuil(theme)) return
        val vue = vueApres(Commande.Suivante) ?: return
        val f = mises[vue.cle]?.partie?.fichier ?: return
        val pages = vue.elements.map { it.page }.distinct().filter { rendu.seuilConnu(f, it) == null }
        if (pages.isEmpty()) return
        portee.launch {
            for (p in pages) {
                try {
                    rendu.seuil(f, p)
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    // Pas grave : le seuil sera recalculé quand la page s'affichera.
                }
            }
        }
    }

    /** Une page n'a pas pu être rendue : la partie (ou le morceau) devient « illisible », sans plantage. */
    private fun renduImpossible(cible: Cible, e: Throwable) {
        val f = cible.mise?.partie?.fichier ?: return
        illisibles[f] = (e as? PdfIllisible)?.message ?: PdfIllisible.TEXTE
        rappels.journal("erreur", "Rendu impossible (${f.name}) : ${e.message}")
        construire(garderPosition = true)
    }

    companion object {
        const val CLE_PARTIE = "partie"
        const val MOTIF_ILLISIBLE = "Partie illisible"

        /** Arrondi d'une coupure enregistrée (4 décimales, comme le serveur). */
        fun arrondir(valeur: Double): Double = (valeur * 10_000).roundToLong() / 10_000.0
    }
}
