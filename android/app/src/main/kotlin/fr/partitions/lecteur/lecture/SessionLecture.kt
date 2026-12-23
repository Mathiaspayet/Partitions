package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.geometrie.Point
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

/**
 * Une image prête et sa place à l'écran (pixels de la vue de lecture). `echelle` : 1 quand elle a été rendue
 * pour cette taille ; autre chose le temps d'un agrandissement, avant l'image nette.
 */
data class TuileDessinee(val image: Bitmap, val gauche: Float, val haut: Float, val echelle: Float = 1f)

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
    /** L'agrandissement (déjà appliqué aux pages et à la ligne de coupure). */
    val zoom: Zoom = Zoom.ENTIER,
    /** Cet écran vient d'un agrandissement ou d'un déplacement terminé (à compter comme une page en e-ink). */
    val redessinee: Boolean = false,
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
    /** L'écran va changer sans qu'on tourne la page (agrandie, déplacée) : la saisie au stylet doit le savoir avant. */
    val avantRedessin: () -> Unit = {},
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

    // --- Agrandissement (§12.5) : seulement à l'écran, jamais enregistré ---

    /** Celui de l'écran voulu (en avance sur l'affichage tant que ses images se préparent). */
    private var zoom = Zoom.ENTIER

    /** L'écran et l'endroit des pages (page entière) pour lesquels [zoom] vaut. */
    private data class PlaceZoom(val ecran: Boite, val contenu: Boite)

    private var placeZoom: PlaceZoom? = null

    /** Le zoom d'avant un changement de place, à retrouver si tout revient ([recadrer]). */
    private class RetourZoom(val place: PlaceZoom, val avant: Zoom, val apres: Zoom)

    private var retourZoom: RetourZoom? = null

    /**
     * Pendant une pince : ce que veulent les doigts, avant que le bord du papier ne retienne la page. Dès que
     * celui-ci le permet, le point de la musique qu'ils ont pris revient dessous.
     */
    private var voulu: Zoom? = null

    /** Celui des dernières images demandées. */
    private var zoomRendu = Zoom.ENTIER
    private var zoomFini = false

    /** Un lien suivi page agrandie : la page et la hauteur (0 à 1) à amener sous les yeux. */
    private var cibleLien: Pair<Int, Double>? = null

    /** Ce qui est affiché, page entière, avec les images nettes de l'agrandissement `zoom`. */
    private class Publie(val entier: Affichage, val details: List<TuileDessinee?>, val zoom: Zoom)

    private var publie: Publie? = null

    /** Ce que les barres cachent (donné par l'écran) : la page agrandie peut être amenée hors d'elles. */
    var marges = MargesZoom()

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
        oublierZoom()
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
        // Appareil tourné : page entière. En hauteur seulement, c'est le clavier : l'agrandissement reste.
        if (nouvelle.largeur != ecran?.largeur || ecranBas != this.ecranBas) oublierZoom()
        this.ecranBas = ecranBas
        this.hautReserve = hautReserve
        this.basReserve = basReserve
        ecran = nouvelle
        construire(garderPosition = true)
    }

    fun definirMode(mode: ModePage) {
        if (mode == modeVoulu) return
        modeVoulu = mode
        oublierZoom()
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
                if (nouveau.element != etat.element) oublierZoom() // un autre morceau s'ouvre page entière
                etatSetlist = nouveau
            }
            else -> return
        }
        afficher(tournage = true)
    }

    /** Un toucher sur un lien posé sur `page` (§12.6). */
    fun suivreLien(page: PageAffichee, ciblePage: Int, cibleY: Double?) {
        cibleLien = cibleY?.takeUnless { zoom.entier }?.let { ciblePage to it }
        appliquer(Commande.Lien(page.position, ciblePage, cibleY))
        cibleLien = null
    }

    /**
     * Agrandit et déplace la page sous les doigts (§12.5), sans rien redemander au rendu : l'image déjà prête
     * est étirée. `montrer` faux (liseuse) : rien ne change à l'écran avant [finirZoom]. Sans effet pendant
     * qu'une page tournée se prépare.
     */
    fun zoomer(facteur: Double, x: Double, y: Double, dx: Double = 0.0, dy: Double = 0.0, montrer: Boolean = true) {
        val p = publie ?: return
        val contenu = placeZoom?.contenu ?: return
        if (debutTournage != null || p.entier.pages.isEmpty()) return
        val libre = (voulu ?: zoom).deplacer(facteur, x, y, dx, dy)
        if (facteur != 1.0 || voulu != null) voulu = libre
        val nouveau = libre.borner(contenu, fenetre(marges.haut))
        if (nouveau == zoom) return
        zoom = nouveau
        if (montrer) affichageFlux.value = composer(p)
    }

    /** Les doigts se lèvent : la page est redessinée, nette, une seule fois. */
    fun finirZoom() {
        zoom = zoom.fini()
        voulu = null
        if (debutTournage != null || (zoom == zoomRendu && zoom == affichageFlux.value?.zoom)) return
        zoomFini = true
        rappels.avantRedessin()
        afficher(tournage = false)
    }

    /** Rien n'avait encore bougé à l'écran (liseuse) : l'agrandissement reste ce qu'il était. */
    fun abandonnerZoom() {
        zoom = zoomRendu
        voulu = null
    }

    /** Les boutons « + » et « − » : un cran, autour du milieu de l'écran (page entière : le début reste en haut). */
    fun cranZoom(plus: Boolean) {
        val contenu = placeZoom?.contenu ?: return
        val cran = zoom.cran(plus) ?: return
        val f = fenetre(marges.haut)
        val y = if (zoom.entier) contenu.y0 else (f.y0 + f.y1) / 2
        zoomer(cran / zoom.facteur, (f.x0 + f.x1) / 2, y, montrer = false)
        finirZoom()
    }

    /** Revient à la page entière (pastille, entrée en scène). */
    fun pageEntiere() {
        if (zoom.entier && affichageFlux.value?.zoom?.entier != false) return
        zoom = Zoom.ENTIER
        finirZoom()
    }

    private fun oublierZoom() {
        zoom = Zoom.ENTIER
        retourZoom = null
    }

    /**
     * Les pages ont changé de place sans qu'on tourne : le clavier s'ouvre, un rognage arrive. La page reste
     * agrandie, le même endroit au milieu ; et si tout revient comme avant (clavier fermé), elle aussi.
     */
    private fun recadrer(place: PlaceZoom): Zoom {
        val avant = placeZoom ?: return zoom.borner(place.contenu, fenetre(marges.haut))
        val retour = retourZoom?.takeIf { it.apres == zoom }
        if (retour?.place == place) return retour.avant.also { retourZoom = null }
        val nouveau = zoom.recadrer(avant.contenu, avant.ecran, place.contenu, place.ecran).borner(place.contenu, fenetre(marges.haut))
        retourZoom = RetourZoom(retour?.place ?: avant, retour?.avant ?: zoom, nouveau)
        return nouveau
    }

    /** L'agrandissement après une page tournée, pour un écran dont les pages occupent `contenu`. */
    private fun zoomTourne(contenu: Boite): Zoom = zoom.enHaut(contenu, fenetre(marges.hautGarde))

    /** Ce que les barres laissent voir de l'écran. */
    private fun fenetre(haut: Int): Boite {
        val e = boiteEcran()
        val bas = e.y1 - marges.bas
        // Des barres qui prennent presque tout (petit écran couché, clavier) : on ne compte plus dessus.
        return if (bas - haut < e.hauteur / 4) e else e.copy(y0 = haut.toDouble(), y1 = bas)
    }

    private fun boiteEcran(): Boite = ecran?.let { Boite(0.0, 0.0, it.largeur, it.hauteur) } ?: Boite.PAGE_ENTIERE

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
        cibler(vue) { _, _ -> zoom }.tuiles.forEach { plan.add(it to Priorite.VISIBLE) }
        tuilesDe(vueApres(Commande.Suivante)).forEach { plan.add(it to Priorite.SUIVANTE) }
        tuilesDe(vueApres(Commande.Precedente), detail = false).forEach { plan.add(it to Priorite.PRECEDENTE) }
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

    private class PageCiblee(
        val affichee: PageAffichee,
        /** Les images de la page entière (étirées pendant qu'on agrandit ou qu'on déplace). */
        val tuiles: List<TuilePlacee>,
        /** L'image nette de ce qui se voit de la page agrandie. */
        val detail: TuilePlacee?,
    )

    private class Cible(val vue: Vue, val mise: MiseEnPage?, val pages: List<PageCiblee>, val ligne: LigneCoupure?, val zoom: Zoom) {
        val tuiles: Set<Tuile> = pages.flatMap { p -> (p.tuiles + listOfNotNull(p.detail)).map { it.tuile } }.toSet()
    }

    /** `zoomDe` : l'agrandissement voulu, d'après la place des pages entières à l'écran. */
    private fun cibler(vue: Vue, zoomDe: (Boite, List<PageAffichee>) -> Zoom): Cible {
        val mise = mises[vue.cle]
        if (mise == null || vue.speciale != null) return Cible(vue, null, emptyList(), null, Zoom.ENTIER)
        val provisoires = coupuresProvisoires.filterKeys { it.first == vue.cle }.mapKeys { it.key.second }
        val dessin = mise.dessin(vue.elements, provisoires)
        val affichees = dessin.morceaux.map { mise.pageAffichee(it) }
        val boites = dessin.morceaux.map { it.decoupe }
        val contenu = if (boites.isEmpty()) boiteEcran() else Boite(boites.minOf { it.x0 }, boites.minOf { it.y0 }, boites.maxOf { it.x1 }, boites.maxOf { it.y1 })
        val z = zoomDe(contenu, affichees)
        val pages = affichees.map { a ->
            PageCiblee(a, mise.tuiles(a.morceau), if (z.entier) null else mise.detail(a.morceau.agrandi(z, boiteEcran())))
        }
        val ligne = dessin.separation?.let { y ->
            val bas = dessin.morceaux.first { it.place == "bas" }
            val p = mise.placements[bas.page]
            LigneCoupure(
                y = y, partie = mise.partie.uuid, page = bas.page, pageY = bas.pageY, pageHauteur = bas.pageHauteur,
                min = p.boiteLecture.y0, max = p.boiteLecture.y1, modifiable = mise.partie.modifiable,
            )
        }
        return Cible(vue, mise, pages, ligne, z)
    }

    /**
     * Les images d'un écran voisin, à préparer. Page agrandie : tel qu'on y arrivera, en haut de la page. Pour
     * l'écran précédent (`detail` faux), l'image nette ne sera rendue qu'en y revenant : la mémoire reste bornée.
     */
    private fun tuilesDe(vue: Vue?, detail: Boolean = true): List<Tuile> {
        if (vue == null) return emptyList()
        val garde = detail && vue.cle == cleCourante()
        return cibler(vue) { contenu, _ -> if (garde) zoomTourne(contenu) else Zoom.ENTIER }.tuiles.toList()
    }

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
        voulu = null
        val cible = cibler(vue) { contenu, pages ->
            val place = PlaceZoom(boiteEcran(), contenu)
            zoom = when {
                zoom.entier -> Zoom.ENTIER
                tournage -> cibleLien?.let { zoom.surLien(it, pages, contenu) } ?: zoomTourne(contenu)
                place != placeZoom -> recadrer(place)
                else -> zoom
            }
            placeZoom = place
            zoom
        }
        zoomRendu = cible.zoom
        if (tournage) debutTournage = horloge()
        val numero = ++numeroCible

        val plan = ArrayList<Pair<Tuile, Priorite>>()
        cible.tuiles.forEach { plan.add(it to Priorite.VISIBLE) }
        tuilesDe(vueApres(Commande.Suivante)).forEach { plan.add(it to Priorite.SUIVANTE) }
        tuilesDe(vueApres(Commande.Precedente), detail = false).forEach { plan.add(it to Priorite.PRECEDENTE) }
        rendu.garder(listOfNotNull(cible.mise?.partie?.fichier, fichierSuivant()))
        // Ce qui est à l'écran et ce qu'on prépare ne doit jamais être réutilisé pendant l'attente.
        rendu.epingler(tuilesAffichees + tuilesAvant + cible.tuiles)
        val attentes = rendu.planifier(plan)

        val visibles = cible.tuiles.map { attentes.getValue(it) }
        val seuilsManquants = seuilsAPreparer(cible)
        val annotationsManquantes = cible.pages.map { it.affichee.partie }.distinct().filterNot(rappels.annotationsLues)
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
                if (numero != numeroCible) return@launch
                if (cible.zoom.entier) return@launch renduImpossible(cible, e)
                // C'est peut-être l'agrandissement (mémoire) : la page entière, elle, se lit encore.
                rappels.journal("erreur", "Page agrandie impossible à rendre : ${e.message}")
                zoom = Zoom.ENTIER
                afficher(tournage = false)
            }
        }
    }

    private fun seuilsAPreparer(cible: Cible): List<Pair<File, Int>> {
        if (!ThemesLecture.demandeSeuil(theme)) return emptyList()
        val f = cible.mise?.partie?.fichier ?: return emptyList()
        return cible.pages.map { it.affichee.page }.distinct().filter { rendu.seuilConnu(f, it) == null }.map { f to it }
    }

    private fun publier(cible: Cible, attentes: Map<Tuile, Deferred<Bitmap>>, numero: Long) {
        val vue = cible.vue
        val mise = cible.mise
        val f = mise?.partie?.fichier
        fun TuilePlacee.dessinee() = TuileDessinee(attentes.getValue(tuile).getCompleted(), gauche.toFloat(), haut.toFloat())
        val pages = cible.pages.map { p ->
            PageDessinee(
                p.affichee,
                p.tuiles.map { it.dessinee() },
                if (ThemesLecture.demandeSeuil(theme) && f != null) rendu.seuilConnu(f, p.affichee.page) else null,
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
            redessinee = zoomFini,
        )
        zoomFini = false
        if (pages.isEmpty()) oublierZoom()
        val p = Publie(nouveau, cible.pages.map { it.detail?.dessinee() }, cible.zoom)
        publie = p
        if (nouveau.redessinee) rappels.avantRedessin() // le rendu a pu durer plus que la première coupure
        affichageFlux.value = composer(p)
        debutTournage?.let { debut ->
            dernierTournageMs = (horloge() - debut) / 1_000_000.0
            debutTournage = null
        }
        signaler(nouveau)
        prechargerSeuils()
    }

    /** L'écran publié, avec l'agrandissement du moment : tout en part, pages, annotations, liens et coupure. */
    private fun composer(p: Publie): Affichage {
        val z = zoom
        if (z.entier) return p.entier
        val e = boiteEcran()
        return p.entier.copy(
            zoom = z,
            ligneCoupure = p.entier.ligneCoupure?.agrandie(z),
            pages = p.entier.pages.mapIndexed { i, page ->
                val detail = p.details.getOrNull(i)
                val images = when {
                    detail == null -> page.tuiles.map { it.agrandie(z) }
                    p.zoom == z -> listOf(detail) // il couvre tout ce qui se voit
                    else -> page.tuiles.map { it.agrandie(z) } + detail.deplacee(p.zoom, z)
                }
                page.copy(affichee = page.affichee.copy(morceau = page.affichee.morceau.agrandi(z, e)), tuiles = images)
            },
        )
    }

    /** Un lien suivi page agrandie : sa cible vient en haut de l'écran, au lieu du haut de la page. */
    private fun Zoom.surLien(cible: Pair<Int, Double>, pages: List<PageAffichee>, contenu: Boite): Zoom {
        // Page tournée d'un quart de tour : la hauteur du repère n'est plus celle de l'écran, on va en haut.
        val page = pages.firstOrNull { it.page == cible.first && it.rotation % 180 == 0 }
        return enHaut(contenu, fenetre(marges.hautGarde), page?.versEcran(Point(0.5, cible.second))?.y)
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
