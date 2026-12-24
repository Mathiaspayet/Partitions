package fr.partitions.lecteur.lecture

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleStartEffect
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.annotations.Outil
import fr.partitions.lecteur.annotations.ServiceAnnotations
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.lecteur.scene.EffetsScene
import fr.partitions.lecteur.scene.PlaceScene
import fr.partitions.lecteur.tournepage.TourneMinuteLecteur
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.tournepage.TourneMinute
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Les panneaux de la barre d'outils (un seul ouvert à la fois). */
enum class Panneau { AFFICHAGE, ALLER_A, PARTIES, PAGE }

/** Un éditeur plein écran ouvert depuis le panneau « Page » (répétition seulement). */
sealed interface EditionPage {
    data class Rognage(val partie: PartieLue, val page: PageDessinee) : EditionPage
    data class Ordre(val partie: PartieLue, val nbPages: Int) : EditionPage
}

/**
 * Ce que l'écran de lecture fait de ses mains (hors dessin) : envoyer les commandes, entrer en
 * scène, changer de partie. Une classe ordinaire, appelée par les composables.
 */
class ControleurLecture(
    val conteneur: Conteneur,
    val session: SessionLecture,
    val chargement: ChargementLecture,
    val ecritures: EcrituresLecture,
    private val portee: CoroutineScope,
) {
    /**
     * Une commande de l'interface (zone tactile, balayage, bouton « ← retour ») : elle passe par le
     * bus, comme la pédale, pour que le tourne-page minuté l'entende ; directement si personne n'écoute.
     */
    fun commande(action: ActionLecture, source: SourceCommande) {
        val c = CommandeLecture(action, source)
        if (!conteneur.bus.emettre(c)) session.appliquer(c.versNavigation())
    }

    /**
     * Entrer en scène (proposé pour un concert du jour, ou bouton « Scène ») par le contrôleur du
     * module scène : il note l'heure d'entrée, demande l'épinglage si l'option est choisie et coupe
     * « Ne pas déranger » ; les effets à l'écran (barres cachées…) suivent `etatScene.modeScene`.
     */
    fun entrerEnScene() {
        // Portée de l'appli : l'entrée va jusqu'au bout même si l'écran change entre-temps.
        conteneur.portee.launch { conteneur.scene.entrer() }
    }

    /** Sélecteur rapide dans une setlist : une autre partie pour ce morceau, le temps de la séance. */
    fun lirePartieDansSetlist(oeuvre: String, partie: String) {
        portee.launch {
            val lue = chargement.partieSeule(partie) ?: return@launch
            session.changerPartieDuMorceau(oeuvre, lue)
        }
    }
}

/**
 * Le lecteur (L4 à L11, §12.5, §12.6) : rendu par conteneur.moteurPdf (via [RenduPages]), navigation
 * du noyau (via [SessionLecture]), commandes de conteneur.bus, calque `CalqueAnnotations(PageAffichee)`
 * par-dessus chaque page. Tout fonctionne sans réseau : on ne lit que la base et les fichiers de la
 * tablette.
 *
 * [rafraichisseur] : le nettoyage e-ink (celui du conteneur ; un témoin dans les tests).
 */
@Composable
fun EcranLecture(
    route: RouteLecture,
    navigateur: Navigateur,
    rafraichisseur: Rafraichisseur = LocalConteneur.current.rafraichisseur,
) {
    val conteneur = LocalConteneur.current
    val vue = LocalView.current
    val portee = rememberCoroutineScope()
    val ecritures = remember(conteneur) { EcrituresLecture(conteneur) }
    val chargement = remember(conteneur) { ChargementLecture(conteneur) }
    val session = remember(conteneur) {
        val annotations = ServiceAnnotations.de(conteneur)
        SessionLecture(
            RenduPages.pour(conteneur),
            portee,
            RappelsLecture(
                position = ecritures::position,
                ouverture = ecritures::ouverture,
                coupure = ecritures::coupure,
                journal = conteneur::journal,
                // Une page arrive avec ses annotations, dans la même image (§12.9).
                annotationsLues = annotations::annotationsLues,
                lireAnnotations = annotations::lireAnnotations,
                avantRedessin = annotations::pageRedessinee,
            ),
        )
    }
    val controleur = remember(session) { ControleurLecture(conteneur, session, chargement, ecritures, portee) }

    // La partie lue peut changer sans quitter l'écran (sélecteur rapide, hors setlist). Elle est gardée,
    // avec la place lue (élément, position), si Android recrée l'écran : processus arrêté pendant la
    // veille ou derrière une autre appli (§12.6). Le lecteur revient alors au même morceau, même page.
    var cible by rememberSaveable(stateSaver = SauvegardeRoute) { mutableStateOf(route) }
    var placeDe by rememberSaveable { mutableStateOf<String?>(null) }
    var placeElement by rememberSaveable { mutableStateOf<String?>(null) }
    var placePosition by rememberSaveable { mutableStateOf<Int?>(null) }
    val reglages by conteneur.reglagesActuels.collectAsState()
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val etat by session.etat.collectAsState()
    val affichage by session.affichage.collectAsState()
    val contenu by session.contenuCourant.collectAsState()
    val partieAffichee = affichage?.partie?.uuid
    // La même lecture que les calques (compte et annotations ensemble) : les liens de saut d'une page
    // sont connus dès qu'elle s'affiche, et la partie lue reste lue tant qu'elle est à l'écran.
    val lectureAffichee = remember(partieAffichee) { partieAffichee?.let { ServiceAnnotations.de(conteneur).lecture(it) } }
    val luAffichee = lectureAffichee?.let { flux -> key(flux) { flux.collectAsState() }.value }
    val liens = remember(luAffichee, reglages.annotationsAutreCompte) {
        luAffichee?.let { LienSaut.visibles(it.annotations, it.moi, reglages.annotationsAutreCompte) } ?: emptyList()
    }

    var barreVisible by remember { mutableStateOf(!conteneur.etatScene.enScene) }
    var panneau by remember { mutableStateOf<Panneau?>(null) }
    var edition by remember { mutableStateOf<EditionPage?>(null) }
    var propositionScene by rememberSaveable { mutableStateOf(true) }
    var hauteurBarre by remember { mutableIntStateOf(0) }
    val menusOuverts = barreVisible || panneau != null || edition != null
    val masqueParTournage = remember { booleanArrayOf(false, false) } // [masqué par une page tournée, déjà ouvert]

    // Écran toujours allumé tant qu'une partition est ouverte (§12.10), en répétition comme en scène.
    DisposableEffect(vue) {
        val avant = vue.keepScreenOn
        vue.keepScreenOn = true
        onDispose { vue.keepScreenOn = avant }
    }
    // Les annotations (module annotations) : la barre d'outils du calque ne s'affiche que pendant
    // qu'on annote ; sinon on entre dans les outils par le bouton « Annoter » de la barre du lecteur.
    val serviceAnnotations = remember(conteneur) { ServiceAnnotations.de(conteneur) }
    val choixAnnotations by serviceAnnotations.choix.collectAsState()
    // Une page spéciale de setlist (pause, tacet, partition manquante) n'a rien à annoter, donc ni calque ni
    // barre d'outils : les outils se ferment, sinon les gestes resteraient coupés sans rien pour les rendre.
    val pageSpeciale = affichage?.speciale != null
    val annote = choixAnnotations.outil != Outil.AUCUN && !enScene && !pageSpeciale
    LaunchedEffect(serviceAnnotations, pageSpeciale) { if (pageSpeciale) serviceAnnotations.terminer() }

    // Les parties ouvertes ici ne quittent jamais la tablette tant que l'écran est affiché (§12.4).
    val synchro = conteneur.declencheursSynchro
    DisposableEffect(session) {
        val cle = Any()
        synchro.orchestrateur.ouvrir(cle) { partiesOuvertes(session.contenuCourant.value) }
        onDispose { synchro.orchestrateur.fermer(cle) }
    }
    // En quittant : la position en attente est écrite tout de suite, plus rien n'est épinglé ; si
    // des annotations de ces parties attendent d'être envoyées, une synchro est tentée (§12.3 règle 10).
    DisposableEffect(session) {
        onDispose {
            val ouvertes = partiesOuvertes(session.contenuCourant.value)
            session.fermer()
            ecritures.enregistrerPosition()
            conteneur.scene.enregistrerPlace()
            serviceAnnotations.terminer()
            conteneur.portee.launch {
                if (annotationsEnAttente(conteneur, ouvertes)) synchro.demander()
            }
        }
    }

    // Retour au premier plan (autre appli, mise en veille) : les pages voisines, jetées pendant que
    // l'appli était cachée, sont préparées de nouveau (§12.5, L2).
    LifecycleStartEffect(session) {
        session.preparerVoisins()
        onStopOrDispose { }
    }

    LaunchedEffect(session, reglages.modePage) { session.definirMode(reglages.modePage) }
    LaunchedEffect(session, reglages.themeLecture) { session.definirTheme(reglages.themeLecture) }

    // Le contenu : ouvert une fois (à la dernière position hors setlist, L11), puis mis à jour à chaque
    // changement de la base (synchro, coupure enregistrée…) sans perdre la position.
    LaunchedEffect(session, cible) {
        var ouvert = false
        var dernier: ContenuLecture? = null
        chargement.contenu(cible).collect { c ->
            when {
                c == null -> if (!ouvert) session.introuvable()
                c == dernier -> Unit
                !ouvert -> {
                    // Place gardée à la recréation de l'écran (pour cette cible seulement), sinon la
                    // position de la route (« Reprendre » en scène), sinon le début ou L11.
                    val reprise = placeDe == cleCible(cible)
                    val depart = when (c) {
                        is ContenuLecture.Setlist -> when {
                            reprise -> c.copy(element = placeElement ?: c.element, position = placePosition)
                            else -> c.copy(position = cible.position)
                        }
                        is ContenuLecture.Partie -> when {
                            reprise && placePosition != null -> c.copy(position = placePosition!!)
                            cible.position != null -> c.copy(position = cible.position!!)
                            c.partie.modifiable -> c.copy(position = chargement.dernierePosition(c.partie.uuid))
                            else -> c
                        }
                    }
                    session.ouvrir(depart)
                    ouvert = true
                }
                else -> session.mettreAJour(c)
            }
            if (c != null) dernier = c
        }
    }

    // La place affichée : gardée pour une recréation de l'écran, et, en scène, dans DataStore pour
    // « Reprendre » après un arrêt de l'appli (§12.10 ; jamais de réouverture automatique).
    LaunchedEffect(affichage?.numero, enScene) {
        val a = affichage ?: return@LaunchedEffect
        placeDe = cleCible(cible)
        placeElement = a.element
        placePosition = a.position
        if (enScene) conteneur.scene.noterPlace(placeScene(cible, a, contenu))
    }

    // Les commandes du tourne-page (pédale, zones, geste de tête, minuté) et de l'interface.
    LaunchedEffect(session) {
        conteneur.bus.commandes.collect { session.appliquer(it.versNavigation()) }
    }

    // Une page tournée : la barre s'efface, puis le nettoyage e-ink est compté (une fois par page).
    LaunchedEffect(affichage?.numero) {
        val a = affichage ?: return@LaunchedEffect
        if (!a.tournee) {
            // Une page agrandie ou déplacée change tout l'écran : elle compte comme une page tournée.
            if (a.redessinee) {
                withFrameNanos { }
                rafraichisseur.pageTournee(vue)
            }
            return@LaunchedEffect
        }
        if (barreVisible || panneau != null) masqueParTournage[0] = true
        barreVisible = false
        panneau = null
        withFrameNanos { }
        rafraichisseur.pageTournee(vue)
    }

    // Un menu fermé par-dessus la page : nettoyage e-ink (sauf s'il s'est fermé avec la page tournée).
    LaunchedEffect(menusOuverts) {
        val dejaOuvert = masqueParTournage[1]
        masqueParTournage[1] = true
        if (menusOuverts || !dejaOuvert) return@LaunchedEffect
        if (masqueParTournage[0]) {
            masqueParTournage[0] = false
            return@LaunchedEffect
        }
        withFrameNanos { }
        rafraichisseur.menuFerme(vue)
    }

    // En scène : barre, panneaux et éditeurs se ferment (rien ne doit cacher la musique).
    LaunchedEffect(enScene) {
        if (enScene) {
            barreVisible = false
            panneau = null
            edition = null
            session.pageEntiere() // pas de page agrandie sur scène (§12.10)
        }
    }

    // Un panneau ou un éditeur du lecteur couvre la page : la saisie au stylet se coupe (§12.8).
    val cleMenus = remember { Any() }
    val menuOuvert = panneau != null || edition != null
    LaunchedEffect(serviceAnnotations, menuOuvert) { serviceAnnotations.menu(cleMenus, menuOuvert) }
    DisposableEffect(serviceAnnotations) { onDispose { serviceAnnotations.menu(cleMenus, false) } }
    // Hors annotation, la barre intégrée au calque (bouton « Annoter » flottant) est remplacée par
    // celle du lecteur ; pendant qu'on annote, c'est la barre d'outils du calque qui s'affiche.
    if (!annote) {
        DisposableEffect(serviceAnnotations) {
            serviceAnnotations.barreExterne(true)
            onDispose { serviceAnnotations.barreExterne(false) }
        }
    }

    BackHandler(enabled = !enScene && (panneau != null || edition != null)) {
        panneau = null
        edition = null
    }
    // « Retour » pendant qu'on annote : on revient à la lecture, on ne quitte pas la partition (§12.8).
    BackHandler(enabled = annote && panneau == null && edition == null) {
        if (serviceAnnotations.retour()) rafraichisseur.menuFerme(vue)
    }

    val theme = affichage?.theme ?: reglages.themeLecture
    val pret = etat is EtatSession.Pret && affichage != null
    val titreEcran = stringResource(R.string.lecture_titre)
    val telephoneDroit = ecranEtroit && !ecranBas
    val setlist = contenu as? ContenuLecture.Setlist
    val proposer = setlist != null && setlist.concertDuJour && !enScene && propositionScene && panneau == null
    Box(
        Modifier
            .fillMaxSize()
            .background(if (pret) Color(ThemesLecture.fond(theme)) else MaterialTheme.colorScheme.background)
            .windowInsetsPadding(WindowInsets.safeDrawing)
            .testTag("ecran:$titreEcran"),
    ) {
        // La taille de l'écran de lecture, connue avant la première page (rendu à cette taille).
        MesureZoneLecture(session, enSetlist = cible.setlist != null)
        when (val e = etat) {
            is EtatSession.Probleme -> EcranProbleme(e, surRevenir = { navigateur.retour() })
            else -> {
                val a = affichage
                if (a == null || e !is EtatSession.Pret) {
                    Chargement(texte = stringResource(R.string.lecture_ouverture))
                } else {
                    VueLecture(
                        affichage = a,
                        controleur = controleur,
                        liens = liens,
                        reglages = reglages,
                        enScene = enScene,
                        // Quand le doigt écrit, aucun geste à côté de la page ne la tourne ni n'ouvre la barre :
                        // un trait commencé un peu trop loin est sans effet. « ‹ », « › » et « Terminer » sont
                        // dans la barre d'outils. En « stylet seulement », le doigt tourne toujours les pages.
                        gestesActifs = panneau == null && edition == null && (!annote || reglages.styletSeulement),
                        surBarre = { if (!annote) barreVisible = !barreVisible },
                        annote = annote,
                        // Sur un téléphone, la proposition de scène prend la place du bandeau « Ensuite », le temps
                        // d'y répondre : l'un sur l'autre, ils cacheraient la dernière portée.
                        bandeauVisible = !(proposer && telephoneDroit && barreVisible && !annote),
                        zoomPossible = !enScene && panneau == null && edition == null && a.pages.isNotEmpty(),
                        hautCache = if (barreVisible && !annote) hauteurBarre else 0,
                    )
                }
            }
        }

        // En haut, par-dessus la musique : la barre d'outils, et dessous, pour un concert daté
        // d'aujourd'hui, la proposition d'entrer en scène (sur un téléphone tenu droit : dans le blanc du
        // bas, pour ne pas cacher le début du morceau). Elles s'effacent ensemble à la page tournée.
        val a = affichage
        val proposition: @Composable (Modifier) -> Unit = { m ->
            PropositionScene(
                surEntrer = {
                    propositionScene = false
                    controleur.entrerEnScene()
                },
                surRefuser = { propositionScene = false },
                modifier = m,
                reduit = a?.bandeauReduit == true,
            )
        }
        if (pret && a != null && edition == null && barreVisible && !annote) {
            Column(Modifier.align(Alignment.TopCenter).fillMaxWidth().onSizeChanged { hauteurBarre = it.height }) {
                BarreLecture(
                    affichage = a,
                    contenu = contenu,
                    enScene = enScene,
                    panneau = panneau,
                    surPanneau = { panneau = if (panneau == it) null else it },
                    surFermer = { navigateur.retour() },
                    surScene = {
                        panneau = null
                        controleur.entrerEnScene()
                    },
                    surAnnoter = if (a.partie != null && a.pages.isNotEmpty()) {
                        {
                            panneau = null
                            barreVisible = false
                            serviceAnnotations.choisirOutil(Outil.STYLO)
                        }
                    } else {
                        null
                    },
                )
                if (proposer && !telephoneDroit) proposition(Modifier)
            }
            if (proposer && telephoneDroit) proposition(Modifier.align(Alignment.BottomCenter))
        }
        if (pret && a != null && panneau != null && edition == null) {
            PanneauLecture(
                panneau = panneau!!,
                affichage = a,
                controleur = controleur,
                contenu = contenu,
                reglages = reglages,
                surFermer = { panneau = null },
                surChangerPartie = { uuid ->
                    panneau = null
                    ecritures.enregistrerPosition()
                    cible = RouteLecture(partie = uuid)
                },
                surEdition = {
                    panneau = null
                    edition = it
                },
                sousLaBarre = with(LocalDensity.current) { hauteurBarre.toDp() },
            )
        }
        when (val ed = edition) {
            is EditionPage.Rognage -> EditeurRognage(ed, controleur, surFermer = { edition = null })
            is EditionPage.Ordre -> EditeurOrdreLecture(ed, controleur, surFermer = { edition = null })
            null -> Unit
        }

        // Tourne-page minuté (T5, module tourne-page) : en bas à droite, au-dessus du bandeau « Ensuite ».
        val partieLue = a?.partie
        val contexteNav = a?.contexte
        val etatNav = a?.etatLecture
        if (pret && a != null && partieLue != null && contexteNav != null && etatNav != null && panneau == null && edition == null && !annote) {
            val ligne = a.ligneCoupure
            val place = Modifier.align(Alignment.BottomEnd).padding(bottom = if (a.bandeau != null) 88.dp else 0.dp)
            ApparenceDeLaPage(theme) {
                TourneMinuteLecteur(
                    partie = partieLue.uuid,
                    contexte = contexteNav,
                    etat = etatNav,
                    modifier = place,
                    // En demi-page : la part de la page au-dessus de sa coupure, calculée par le noyau.
                    fractionCoupure = ligne?.let { TourneMinute.fractionCoupure(Boite(0.0, it.min, 1.0, it.max), it.coupurePour(it.y)) } ?: 0.5,
                )
            }
        }

        // Effets du mode scène (écran allumé, barres cachées, retour intercepté, sortie de scène…).
        ApparenceDeLaPage(theme) { EffetsScene() }
    }
}

/** Ce qui empêche de lire, expliqué, avec de quoi revenir (jamais un écran blanc, jamais de plantage). */
@Composable
private fun EcranProbleme(probleme: EtatSession.Probleme, surRevenir: () -> Unit) {
    val (titre, message) = when (probleme.probleme) {
        ProblemeLecture.INTROUVABLE -> stringResource(R.string.lecture_introuvable_titre) to stringResource(R.string.lecture_introuvable_message)
        ProblemeLecture.PAS_TELECHARGEE ->
            stringResource(R.string.lecture_pas_telechargee_titre) to stringResource(R.string.lecture_pas_telechargee_message)
        ProblemeLecture.ILLISIBLE -> stringResource(R.string.lecture_illisible_titre) to (probleme.detail ?: PdfIllisible.TEXTE)
        ProblemeLecture.SETLIST_VIDE -> stringResource(R.string.lecture_setlist_vide_titre) to stringResource(R.string.lecture_setlist_vide_message)
    }
    EcranVide(
        titre = titre,
        message = message,
        action = stringResource(R.string.lecture_revenir),
        surAction = surRevenir,
        modifier = Modifier.testTag("probleme-lecture"),
    )
}

/** Les parties ouvertes par un contenu : la partie lue, ou toutes celles de la setlist lue. */
internal fun partiesOuvertes(contenu: ContenuLecture?): Set<String> = when (contenu) {
    is ContenuLecture.Partie -> setOf(contenu.partie.uuid)
    is ContenuLecture.Setlist -> contenu.parties.keys + contenu.recues.values.map { it.uuid }
    null -> emptySet()
}

/** Des annotations de ces parties attendent-elles d'être envoyées au NAS ? (§12.3 règle 10) */
internal suspend fun annotationsEnAttente(conteneur: Conteneur, parties: Set<String>): Boolean =
    parties.isNotEmpty() && withContext(conteneur.io) {
        conteneur.depot.lignesEnAttente().any { l ->
            l.type == TypesObjet.ANNOTATION && (l.donnees["partie"] as? JsonPrimitive)?.contentOrNull in parties
        }
    }

/** La cible du lecteur, gardée à la recréation de l'écran (navigation typée : rien de plus qu'elle). */
private val SauvegardeRoute = listSaver<RouteLecture, String?>(
    save = { listOf(it.partie, it.setlist, it.element, it.recue, it.position?.toString()) },
    restore = { RouteLecture(partie = it[0], setlist = it[1], element = it[2], recue = it[3], position = it[4]?.toIntOrNull()) },
)

/** Ce que lit le lecteur (sans l'endroit) : la place gardée ne vaut que pour la même cible. */
private fun cleCible(r: RouteLecture): String = "${r.partie}|${r.setlist}|${r.recue}"

/** La place affichée, à garder en scène ([PlaceScene]) : de quoi rouvrir le lecteur et le dire. */
internal fun placeScene(cible: RouteLecture, a: Affichage, contenu: ContenuLecture?): PlaceScene {
    val setlist = contenu as? ContenuLecture.Setlist
    return PlaceScene(
        setlist = cible.setlist,
        partie = cible.partie,
        recue = cible.recue,
        element = a.element,
        position = a.position,
        titre = setlist?.titre ?: a.titre,
        repere = a.repere,
        morceau = if (setlist != null) a.titre.ifBlank { null } else null,
        page = a.pageLue,
    )
}
