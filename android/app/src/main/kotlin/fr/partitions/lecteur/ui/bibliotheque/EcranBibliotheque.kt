package fr.partitions.lecteur.ui.bibliotheque

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.maj.BandeauMiseAJour
import fr.partitions.lecteur.scene.RepereScene
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.ChampRecherche
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.LocalMargeBasse
import fr.partitions.lecteur.ui.composants.LocalSurTable
import fr.partitions.lecteur.ui.composants.Puce
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.TitrePage
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.composants.instantDuJour
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.composants.placeBarreFlottante
import fr.partitions.lecteur.ui.etat.BandeauEtat
import fr.partitions.lecteur.ui.etat.PlaceDesMessages
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.etat.situationSynchro
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.lecteur.ui.setlists.EtatSetlistHorsLigne
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlinx.coroutines.launch

/**
 * Les rubriques de l'appli : les entrées de la barre du bas ou de la colonne de gauche, et les filtres de
 * « Morceaux ». Gardées sous forme de texte pour survivre à une rotation de l'écran.
 */
object Rubriques {
    const val ACCUEIL = "accueil"
    /** « Formations », avant de savoir laquelle ([rubriqueMontree]). */
    const val FORMATIONS = "formations"
    const val SETLISTS = "setlists"
    const val TOUTES = "toutes"
    const val FAVORIS = "favoris"
    const val RECENTS = "recents"
    const val RECUES = "recues"
    const val PLUS = "plus"
    private const val PREFIXE_FORMATION = "formation:"

    /** Les filtres de « Morceaux », dans l'ordre d'affichage. */
    val FILTRES = listOf(TOUTES, FAVORIS, RECENTS, RECUES)

    fun formation(uuid: String) = PREFIXE_FORMATION + uuid
    fun ensemble(rubrique: String): String? = rubrique.removePrefix(PREFIXE_FORMATION).takeIf { rubrique.startsWith(PREFIXE_FORMATION) }
}

/**
 * La rubrique vraiment à l'écran. « Formations » montre la dernière formation ouverte sur cet appareil, sinon la
 * première (les miennes d'abord). Une formation disparue (archivée, retirée du périmètre) ramène à l'accueil.
 * `formations` : null tant que la base n'a pas répondu.
 */
internal fun rubriqueMontree(rubrique: String, formations: List<String>?, derniere: String?): String {
    if (formations == null) return rubrique
    val ensemble = Rubriques.ensemble(rubrique)
    return when {
        rubrique == Rubriques.FORMATIONS -> (derniere?.takeIf { it in formations } ?: formations.firstOrNull())?.let(Rubriques::formation) ?: rubrique
        ensemble != null && ensemble !in formations -> Rubriques.ACCUEIL
        else -> rubrique
    }
}

/** La dernière formation ouverte, retenue sur l'appareil : presque toujours celle qu'on rouvre. */
internal const val CLE_DERNIERE_FORMATION = "bibliotheque.derniere_formation"

/** Au-delà de ce délai, une annotation pas encore envoyée au NAS mérite un bandeau (L1). */
val DELAI_ANNOTATIONS: Duration = Duration.ofHours(24)

/** Tout ce que la coquille et l'accueil affichent, lu en continu dans la base locale (jamais sur le réseau). */
private class DonneesAccueil(conteneur: Conteneur, source: SourceBibliotheque, aujourdHui: LocalDate) {
    val etat = conteneur.bibliotheque.etatSynchro()
    val profils = conteneur.bibliotheque.profils()
    val formations = source.formations()
    val catalogue = source.catalogue()
    val setlists = source.setlistsAVenir(aujourdHui)
    val recentes = source.recentes()
    val recues = source.recues()
    val derniereFormation = conteneur.reglages.fluxModule(CLE_DERNIERE_FORMATION, "")
}

/** La base a répondu à tout : ce que la barre, la colonne et les pages se partagent. */
internal class Lu(
    val moi: String?,
    val nomMoi: String?,
    val formations: List<FormationAccueil>,
    val derniereFormation: String,
    val oeuvres: List<OeuvreResume>,
    val parties: Map<String, PartieResume>,
    val recues: List<EnvoiImport>,
    val setlists: List<SetlistResume>,
    val recentes: List<Recente>,
    /** Null en scène seulement : les bandeaux ne s'y affichent pas, la page ne les attend pas. */
    val avis: Avis?,
) {
    /** Tablette pas encore reliée, et rien dessus. */
    val vide: Boolean get() = moi == null && oeuvres.isEmpty()
}

/**
 * Null tant que la base n'a pas tout répondu. Un écran ne s'affiche pas par morceaux (§12.9) : rubriques
 * (formations, nombres), sous-titre, bandeaux et contenu arrivent d'un coup. Sinon les formations
 * s'insèrent dans la colonne après coup : second rafraîchissement sur une liseuse, et les lignes descendent sous
 * le doigt ; des bandeaux tardifs feraient descendre « Jouer la setlist ».
 */
@Composable
private fun lire(conteneur: Conteneur, flux: DonneesAccueil, enScene: Boolean, maintenant: Instant): Lu? {
    val etat by flux.etat.collectAsState(initial = null)
    val profils by flux.profils.collectAsState(initial = null)
    val formations by flux.formations.collectAsState(initial = null)
    val catalogue by flux.catalogue.collectAsState(initial = null)
    val recues by flux.recues.collectAsState(initial = null)
    val setlists by flux.setlists.collectAsState(initial = null)
    val recentes by flux.recentes.collectAsState(initial = null)
    val derniereFormation by flux.derniereFormation.collectAsState(initial = null)
    val avis = lireAvis(conteneur, maintenant)
    if (avis == null && !enScene) return null
    val moi = (etat ?: return null).utilisateur
    return Lu(
        moi = moi,
        nomMoi = (profils ?: return null).firstOrNull { it.uuid == moi }?.nomAffiche,
        formations = formations ?: return null,
        derniereFormation = derniereFormation ?: return null,
        oeuvres = (catalogue ?: return null).oeuvres,
        parties = catalogue?.parties.orEmpty(),
        recues = recues ?: return null,
        setlists = setlists ?: return null,
        recentes = recentes ?: return null,
        avis = avis,
    )
}

/**
 * Les setlists de l'accueil et leur état hors ligne ([SourceBibliotheque.setlistsAccueil]), tenus à jour par la coquille :
 * passer d'une page à l'autre ne les relit pas. `une` : la prochaine à jouer, à la une ; une setlist sans date n'y est
 * jamais, elle attend parmi les suivantes.
 */
internal class SetlistsAccueil(val aujourdHui: LocalDate, val une: SetlistResume?, val suivantes: List<SetlistResume>, val etats: Map<String, EtatSetlistHorsLigne> = emptyMap()) {
    val montrees: List<String> get() = (listOfNotNull(une) + suivantes).map { it.uuid }

    fun avec(etats: Map<String, EtatSetlistHorsLigne>) = SetlistsAccueil(aujourdHui, une, suivantes, etats)

    companion object {
        /** Celles à montrer parmi les setlists à venir, `suivantes` au plus sous celle à la une. Leur état n'est pas encore lu. */
        fun choisir(aVenir: List<SetlistResume>, aujourdHui: LocalDate, suivantes: Int): SetlistsAccueil {
            val une = aVenir.firstOrNull { it.date != null }
            return SetlistsAccueil(aujourdHui, une, (aVenir - setOfNotNull(une)).take(suivantes))
        }
    }
}

/**
 * La coquille de l'appli (L1, L8) : la navigation, et la page choisie. Moins de [LARGEUR_COLONNE_DP] de large, une
 * barre en bas à cinq entrées ([BarreBas]) ; au-delà, une colonne à gauche ([ColonneNavigation]). Tout vient de la
 * tablette : elle marche NAS éteint.
 *
 * - « Formations » ouvre la dernière formation ouverte ; la toucher encore ouvre [FeuilleFormations].
 * - Les bandeaux discrets (état de la synchro, mise à jour, annotations en attente) ne s'affichent jamais en mode
 *   scène ; à leur place, le repère « Mode scène » et sa sortie ([RepereScene]).
 * - « Retour » efface la recherche, puis ramène à l'accueil, puis quitte l'appli.
 */
@Composable
fun EcranBibliotheque(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val maintenant = instantDuJour()
    val aujourdHui = remember(maintenant) { maintenant.atZone(ZoneId.systemDefault()).toLocalDate() }
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val flux = remember(source, aujourdHui) { DonneesAccueil(conteneur, source, aujourdHui) }
    val lue = lire(conteneur, flux, enScene, maintenant)
    val suivantes = if (estEink) 2 else 3
    // Null jusqu'à la première réponse ; ensuite toujours complètes, jamais une setlist sans son état.
    val setlistsLues by remember(source, suivantes, aujourdHui) { source.setlistsAccueil(suivantes, aujourdHui) }.collectAsState(initial = null)
    val enColonne = navigationEnColonne

    var rubrique by rememberSaveable { mutableStateOf(Rubriques.ACCUEIL) }
    var recherche by rememberSaveable { mutableStateOf("") }
    // La loupe de l'accueil a été touchée (téléphone) : le champ est ouvert, même encore vide.
    var cherche by rememberSaveable { mutableStateOf(false) }
    var feuille by rememberSaveable { mutableStateOf(false) }
    // La formation ouverte ici : connue tout de suite, avant que le réglage soit écrit.
    var ouverte by rememberSaveable { mutableStateOf<String?>(null) }
    val montree = rubriqueMontree(rubrique, lue?.formations?.map { it.formation.uuid }, ouverte ?: lue?.derniereFormation)
    // L'accueil arrive entier : à chaque ouverture (retour d'une partition compris), il attend l'état des setlists et leurs
    // pages, un instant au plus. Une fois la coquille affichée, plus jamais : une setlist reçue ne vide pas la page ouverte.
    var affichee by remember { mutableStateOf(false) }
    val prete = premierAffichagePret(lue != null) { if (lue == null) null else setlistsLues?.let { miniaturesAccueil(lue, it) } }
    val lu = lue.takeIf { affichee || prete || montree != Rubriques.ACCUEIL }
    val formations = lu?.formations.orEmpty()
    val ensemble = Rubriques.ensemble(montree)

    fun choisir(cle: String) {
        rubrique = cle
        recherche = ""
        cherche = false
        feuille = false
    }
    // Tablette couchée pendant le choix d'une formation : la colonne les montre déjà toutes.
    LaunchedEffect(enColonne) { if (enColonne) feuille = false }
    fun ouvrirRecherche(ouverte: Boolean) {
        cherche = ouverte
        if (!ouverte) recherche = ""
    }

    LaunchedEffect(montree, lu == null) {
        if (lu == null) return@LaunchedEffect
        affichee = true
        // Une formation disparue puis revenue ne reprend pas l'écran d'elle-même.
        if (montree == Rubriques.ACCUEIL) rubrique = montree
        if (ensemble != null) {
            ouverte = ensemble
            // Sur la portée de l'appli : l'écriture va au bout même si l'écran se ferme aussitôt.
            if (ensemble != lu.derniereFormation) conteneur.portee.launch { conteneur.reglages.ecrireModule(CLE_DERNIERE_FORMATION, ensemble) }
        }
    }
    val enRecherche = cherche || recherche.isNotEmpty()
    BackHandler(enabled = enRecherche || montree != Rubriques.ACCUEIL) {
        if (enRecherche) ouvrirRecherche(false) else choisir(Rubriques.ACCUEIL)
    }

    val ressources = LocalContext.current.resources
    val synchro = remember(lu?.avis, enScene, maintenant) { resumeSynchro(ressources, lu?.avis?.situation, lu?.avis?.nasInjoignable == true, enScene, maintenant) }
    // Ce que « Plus » a à dire se voit sans l'ouvrir ; jamais en scène.
    val attente = lu != null && !enScene && (synchro.attention || lu.recues.isNotEmpty())
    // Changer de formation : dans la colonne, elles sont déjà toutes là ; une seule, il n'y a rien à choisir.
    val ouvrirFeuille = if (!enColonne && formations.size > 1) ({ feuille = true }) else null

    val haut: @Composable () -> Unit = {
        // La date ne dépend pas de la base : elle est là dès la première image.
        if (montree == Rubriques.ACCUEIL) HautAccueil(aujourdHui, enRecherche, recherche, { recherche = it }, ::ouvrirRecherche) else HautPage(montree, lu, recherche) { recherche = it }
    }
    // Ce que chaque page a de propre (défilement, page de la liseuse) est retrouvé quand on y revient.
    val pages = rememberSaveableStateHolder()
    val page: @Composable (Modifier) -> Unit = { m ->
        pages.SaveableStateProvider(montree) {
            when {
                montree == Rubriques.SETLISTS -> EcranSetlists(navigateur, dansCoquille = true)
                lu == null -> PageOrdinaire(haut, m) { Attente() }
                ensemble != null -> Column(m.fillMaxSize()) {
                    // « NAS éteint » n'est pas répété ici (l'accueil le dit) : il l'est chaque soir, et la page est aux morceaux.
                    if (!enScene && lu.avis != null) Bandeaux(lu.avis, navigateur, nas = false)
                    TirerPourSynchroniser(Modifier.weight(1f).fillMaxWidth()) {
                        PageFormation(formations.first { it.formation.uuid == ensemble }, navigateur, Modifier.fillMaxSize(), surChangerFormation = ouvrirFeuille)
                    }
                }
                else -> PageOrdinaire(haut, m) {
                    TirerPourSynchroniser(Modifier.fillMaxSize()) {
                        Column(Modifier.fillMaxSize()) {
                            // Tablette pas encore reliée : l'écran vide le dit déjà (et le bouton « Relier la tablette »).
                            // « Plus » dit l'état de la synchronisation sur sa première ligne : pas deux fois.
                            if (!enScene && lu.avis != null) Bandeaux(lu.avis, navigateur, etatSynchro = !lu.vide && montree != Rubriques.PLUS, nas = montree != Rubriques.PLUS)
                            Box(Modifier.weight(1f).fillMaxWidth()) {
                                when {
                                    montree == Rubriques.PLUS -> PagePlus(synchro, lu.recues.size, navigateur)
                                    recherche.isNotBlank() -> {
                                        val resultats = remember(recherche, lu.oeuvres, lu.recues) { rechercher(recherche, lu.oeuvres, lu.recues) }
                                        ResultatsRecherche(recherche, resultats, lu.parties, maintenant, navigateur)
                                    }
                                    lu.vide -> EcranVide(
                                        titre = stringResource(R.string.bibliotheque_pas_reliee_titre),
                                        message = stringResource(R.string.bibliotheque_pas_reliee_message),
                                        action = stringResource(R.string.bibliotheque_relier),
                                        surAction = { navigateur.aller(RouteAppairage()) },
                                    )
                                    montree == Rubriques.FORMATIONS -> EcranVide(
                                        titre = stringResource(R.string.accueil_aucune_formation_titre),
                                        message = stringResource(R.string.accueil_aucune_formation_message),
                                    )
                                    montree in Rubriques.FILTRES -> PageMorceaux(montree, lu, maintenant, navigateur, ::choisir)
                                    // Venu d'une autre page avant que l'état soit lu : jamais « Jouer la setlist » éteint en attendant.
                                    setlistsLues == null && !prete -> Attente()
                                    else -> Accueil(lu, setlistsLues ?: SetlistsAccueil.choisir(lu.setlists, aujourdHui, suivantes), navigateur, ::choisir)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // La page de la formation ouverte et la navigation prennent sa couleur ; ailleurs, l'accent de l'appli.
    AccentFormation(formations.firstOrNull { it.formation.uuid == ensemble }?.formation?.couleur) {
        Box(Modifier.fillMaxSize().testTag("ecran:Bibliothèque")) {
            Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.fillMaxSize()) {
                Row {
                    if (enColonne) ColonneNavigation(montree, lu?.formations, ::choisir, attente = attente)
                    // La feuille ouverte, ce qui est derrière ne se lit plus et ne se touche plus.
                    Box(Modifier.weight(1f).fillMaxHeight().then(if (feuille) Modifier.clearAndSetSemantics {} else Modifier)) {
                        val barre: @Composable (Modifier) -> Unit = { m ->
                            BarreBas(Onglet.de(montree), { onglet ->
                                // Un second toucher sur « Formations » : en choisir une autre.
                                if (onglet == Onglet.FORMATIONS && ensemble != null) ouvrirFeuille?.invoke() else choisir(onglet.cle)
                            }, m, attente = attente)
                        }
                        // La barre flotte : la page va jusqu'en bas et défile dessous. Sur liseuse, elle s'arrête au-dessus.
                        val flotte = !enColonne && !estEink
                        val bas = WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)
                        Column(Modifier.fillMaxSize()) {
                            val bords = if (enColonne) WindowInsets.safeDrawing.only(WindowInsetsSides.End) else WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)
                            Spacer(Modifier.fillMaxWidth().windowInsetsTopHeight(WindowInsets.safeDrawing))
                            Column(
                                Modifier.weight(1f).fillMaxWidth().windowInsetsPadding(bords)
                                    .consumeWindowInsets(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top)),
                            ) {
                                // En scène (relance de l'appli, « Revenir » d'une partie illisible) : le dire, la sortie et
                                // « Reprendre », sans attendre la base (une grande bibliothèque est longue à lire, §12.10).
                                RepereScene(navigateur)
                                val dessous = when {
                                    flotte -> Modifier.windowInsetsPadding(WindowInsets.ime).consumeWindowInsets(bas)
                                    enColonne -> Modifier.windowInsetsPadding(bas)
                                    else -> Modifier.consumeWindowInsets(PaddingValues(bottom = placeBarreFlottante)).windowInsetsPadding(bas)
                                }
                                Box(Modifier.weight(1f).fillMaxWidth().then(dessous)) {
                                    CompositionLocalProvider(LocalMargeBasse provides if (flotte) placeBarreFlottante + SOUS_LA_PAGE else 0.dp, LocalSurTable provides true) { page(Modifier) }
                                }
                            }
                            if (!enColonne && !flotte) barre(Modifier)
                        }
                        if (flotte) barre(Modifier.align(Alignment.BottomCenter))
                        if (!enColonne) PlaceDesMessages(placeBarreFlottante)
                    }
                }
            }
            if (!enColonne) {
                FeuilleFormations(feuille && lu != null, formations, ensemble, { choisir(Rubriques.formation(it)) }, { feuille = false })
            }
        }
    }
}

/** L'air entre le dernier élément d'une page et la barre flottante. */
private val SOUS_LA_PAGE = 16.dp

@Composable
private fun PageOrdinaire(haut: @Composable () -> Unit, modifier: Modifier, contenu: @Composable () -> Unit) {
    Column(modifier.fillMaxSize()) {
        haut()
        Box(Modifier.weight(1f).fillMaxWidth()) { contenu() }
    }
}

/** Le haut de « Morceaux », de « Plus » et de « Formations » vide : un titre, un mot dessous pour situer, et la recherche. */
@Composable
private fun HautPage(rubrique: String, lu: Lu?, recherche: String, surRecherche: (String) -> Unit) {
    val morceaux = rubrique in Rubriques.FILTRES
    val titre = when {
        rubrique == Rubriques.PLUS -> R.string.accueil_onglet_plus
        morceaux -> R.string.accueil_onglet_morceaux
        else -> R.string.accueil_onglet_formations
    }
    // Pas encore lu : sa ligne est gardée, la page ne descend pas ensuite.
    val sousTitre = when {
        morceaux -> lu?.let { nombreMorceaux(it.oeuvres.size) }.orEmpty()
        // À qui est la tablette : dit nulle part ailleurs dans l'appli.
        rubrique == Rubriques.PLUS -> lu?.nomMoi.orEmpty()
        else -> null
    }
    // La place du champ est gardée pendant le chargement, comme celle du sous-titre.
    val aCote = morceaux && !ecranEtroit
    val champ: @Composable (Modifier) -> Unit = { m -> ChampRecherche(recherche, surRecherche, m, indication = stringResource(R.string.accueil_recherche)) }
    TitrePage(stringResource(titre), sousTitre = sousTitre, actions = { if (aCote) champ(Modifier.width(320.dp).padding(top = 8.dp, bottom = 8.dp, end = margeCartes - 8.dp)) })
    if (morceaux && !aCote) champ(Modifier.padding(start = margeCartes, end = margeCartes, top = 4.dp, bottom = 4.dp))
}

/** Ce que disent les bandeaux (et la ligne « Synchronisation » de la navigation). */
internal class Avis(val situation: SituationSynchro, val enAttente: Int, val nasInjoignable: Boolean)

/** Lit ce que disent les bandeaux ; null : tout n'est pas encore lu. */
@Composable
private fun lireAvis(conteneur: Conteneur, maintenant: Instant): Avis? {
    val situation = situationSynchro(conteneur)
    val enAttente by remember(conteneur, maintenant) {
        conteneur.bibliotheque.annotationsEnAttenteDepuis(maintenant.minus(DELAI_ANNOTATIONS))
    }.collectAsState(initial = null)
    val nasInjoignable by remember(conteneur) { ServicesBibliotheque.synchro(conteneur).nasInjoignable }.collectAsState(initial = null)
    return Avis(situation ?: return null, enAttente ?: return null, nasInjoignable ?: return null)
}

/**
 * Les bandeaux discrets (jamais rouges, jamais en scène). `etatSynchro = false` : sans ce que la page dit déjà de
 * la synchro. `nas = false` : sans « NAS éteint », qui ne demande rien.
 */
@Composable
private fun Bandeaux(avis: Avis, navigateur: Navigateur, etatSynchro: Boolean = true, nas: Boolean = true) {
    val enAttente = avis.enAttente
    // L'air avant la page, seulement s'il y a un bandeau : chacun décide lui-même de se montrer ou non.
    val dessous = if (ecranEtroit) ENTRE_CARTES else 4.dp
    val bandeaux = Modifier.fillMaxWidth().padding(horizontal = margeCartes).layout { contenu, place ->
        val pose = contenu.measure(place)
        layout(pose.width, if (pose.height == 0) 0 else pose.height + dessous.roundToPx()) { pose.placeRelative(0, 0) }
    }
    Column(bandeaux, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (etatSynchro) BandeauEtat(Modifier.fillMaxWidth(), annotationsEtNas = false, situation = avis.situation)
        BandeauMiseAJour(Modifier.fillMaxWidth())
        if (etatSynchro && enAttente > 0) {
            BandeauInfo(
                texte = pluralStringResource(R.plurals.accueil_bandeau_annotations, enAttente, enAttente),
                ton = TonBandeau.ATTENTION,
                action = stringResource(R.string.bibliotheque_details),
                surAction = { navigateur.aller(RouteEtatSynchro) },
                modifier = Modifier.testTag("bandeau-annotations"),
            )
        }
        if (nas && avis.nasInjoignable) {
            BandeauInfo(
                texte = stringResource(R.string.bibliotheque_nas_injoignable),
                ton = TonBandeau.INFO,
                modifier = Modifier.testTag("bandeau-nas"),
            )
        }
    }
}

/**
 * « Morceaux » : tout ce qui est sur la tablette, les formations mélangées, et ses filtres (favoris, ouverts
 * récemment, partitions reçues pas encore rangées).
 */
@Composable
private fun PageMorceaux(filtre: String, lu: Lu, maintenant: Instant, navigateur: Navigateur, surFiltre: (String) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        Filtres(filtre, lu.recues.size, surFiltre)
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (filtre) {
                Rubriques.FAVORIS -> ListeOeuvres(remember(lu.oeuvres) { lu.oeuvres.filter { it.favori } }, lu.parties, null, navigateur, Modifier.testTag("favoris")) {
                    EcranVide(stringResource(R.string.bibliotheque_favoris_vide_titre), stringResource(R.string.bibliotheque_favoris_vide_message))
                }
                Rubriques.RECENTS -> if (lu.recentes.isEmpty()) {
                    EcranVide(stringResource(R.string.bibliotheque_recents_vide_titre), stringResource(R.string.bibliotheque_recents_vide_message))
                } else {
                    BoxWithConstraints(Modifier.fillMaxSize()) {
                        ListeAdaptee(lu.recentes, cle = { it.partie.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp), separateurs = estEink, colonnes = colonnesMorceaux(maxWidth)) { r ->
                            LigneRecente(r, maintenant, navigateur)
                        }
                    }
                }
                Rubriques.RECUES -> PartitionsRecues(lu.recues, maintenant, navigateur)
                else -> ListeOeuvres(lu.oeuvres, lu.parties, null, navigateur, Modifier.testTag("toutes")) {
                    EcranVide(stringResource(R.string.bibliotheque_vide_titre), stringResource(R.string.bibliotheque_vide_message))
                }
            }
        }
    }
}

/** Les filtres de « Morceaux » ; le nombre de partitions reçues est écrit : c'est ce qui reste à ranger. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Filtres(choisi: String, nbRecues: Int, surChoix: (String) -> Unit) {
    FlowRow(
        Modifier.fillMaxWidth().padding(horizontal = margeCartes).selectableGroup(),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        for (filtre in Rubriques.FILTRES) {
            val libelle = stringResource(
                when (filtre) {
                    Rubriques.TOUTES -> R.string.accueil_filtre_tous
                    Rubriques.FAVORIS -> R.string.bibliotheque_rubrique_favoris
                    Rubriques.RECENTS -> R.string.accueil_filtre_recents
                    else -> R.string.accueil_filtre_recues
                },
            )
            val texte = if (filtre == Rubriques.RECUES && nbRecues > 0) stringResource(R.string.accueil_filtre_nombre, libelle, nbRecues) else libelle
            Puce(texte, filtre == choisi, Modifier.testTag("filtre:$filtre")) { surChoix(filtre) }
        }
    }
}

/** Les partitions reçues pas encore rangées sur le NAS, lisibles tout de suite, et l'écran qui s'en occupe. */
@Composable
private fun PartitionsRecues(recues: List<EnvoiImport>, maintenant: Instant, navigateur: Navigateur) {
    Column(Modifier.fillMaxSize()) {
        Carte(Modifier.padding(horizontal = margeCartes, vertical = 8.dp)) {
            Rangee(stringResource(R.string.bibliotheque_gerer_recues), icone = R.drawable.accueil_recues) { navigateur.aller(RouteRecues) }
        }
        if (recues.isEmpty()) {
            EcranVide(stringResource(R.string.bibliotheque_recues_vide_titre), stringResource(R.string.bibliotheque_recues_vide_message))
        } else {
            BoxWithConstraints(Modifier.weight(1f)) {
                ListeAdaptee(recues, cle = { it.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp), separateurs = estEink, colonnes = colonnesMorceaux(maxWidth)) { r ->
                    LigneRecue(r, maintenant, navigateur)
                }
            }
        }
    }
}
