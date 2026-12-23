package fr.partitions.lecteur.ui.bibliotheque

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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
import fr.partitions.lecteur.ui.composants.BarreHaut
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.etat.BandeauEtat
import fr.partitions.lecteur.ui.etat.PlaceDesMessages
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.etat.situationSynchro
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteReglages
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.lecteur.ui.setlists.EtatSetlistHorsLigne
import fr.partitions.lecteur.ui.setlists.EtiquetteEtat
import fr.partitions.lecteur.ui.setlists.LigneSetlist
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.launch
import java.time.Duration
import java.time.Instant
import java.time.LocalDate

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
private class DonneesAccueil(conteneur: Conteneur, source: SourceBibliotheque) {
    val etat = conteneur.bibliotheque.etatSynchro()
    val profils = conteneur.bibliotheque.profils()
    val formations = source.formations()
    val catalogue = source.catalogue()
    val setlists = source.setlistsAVenir()
    val recentes = source.recentes()
    val recues = source.recues()
    val derniereFormation = conteneur.reglages.fluxModule(CLE_DERNIERE_FORMATION, "")
}

/** La base a répondu à tout : ce que la barre, la colonne et les pages se partagent. */
private class Lu(
    val moi: String?,
    val nomMoi: String?,
    val derniereSynchro: Instant?,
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
 * (formations, nombres), sous-titre (nom du compte), bandeaux et contenu arrivent d'un coup. Sinon les formations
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
        derniereSynchro = Formats.instant(etat?.derniereSynchro),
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

/** Les setlists de l'accueil et leur état hors ligne, tenus à jour par la coquille : revenir à l'accueil ne les relit pas. */
private class SetlistsAccueil(val aujourdHui: LocalDate, val duJour: List<SetlistResume>, val suivantes: List<SetlistResume>, val etats: Map<String, EtatSetlistHorsLigne>) {
    val etatsLus: Boolean get() = (duJour + suivantes).all { it.uuid in etats }
}

@Composable
private fun setlistsAccueil(source: SourceBibliotheque, setlists: List<SetlistResume>): SetlistsAccueil {
    val aujourdHui = remember(source) { source.aujourdHui() }
    val duJour = setlists.filter { it.date == aujourdHui }.take(2)
    val suivantes = setlists.filter { it.date != aujourdHui }.take(if (estEink) 2 else 3)
    val montrees = (duJour + suivantes).map { it.uuid }
    val etats by remember(source, montrees) { source.etatsSetlists(montrees) }.collectAsState(initial = emptyMap())
    return SetlistsAccueil(aujourdHui, duJour, suivantes, etats)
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
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val flux = remember(source) { DonneesAccueil(conteneur, source) }
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val maintenant = remember { conteneur.horloges.maintenant() }
    val lue = lire(conteneur, flux, enScene, maintenant)
    val setlists = setlistsAccueil(source, lue?.setlists.orEmpty())
    // Sur une liseuse, le premier affichage attend aussi l'état hors ligne des setlists de l'accueil : un seul
    // rafraîchissement. Ensuite non : une setlist reçue ne doit pas vider la page ouverte.
    var affichee by remember { mutableStateOf(false) }
    val lu = lue.takeIf { affichee || !estEink || setlists.etatsLus }
    val enColonne = navigationEnColonne

    var rubrique by rememberSaveable { mutableStateOf(Rubriques.ACCUEIL) }
    var recherche by rememberSaveable { mutableStateOf("") }
    var feuille by rememberSaveable { mutableStateOf(false) }
    // La formation ouverte ici : connue tout de suite, avant que le réglage soit écrit.
    var ouverte by rememberSaveable { mutableStateOf<String?>(null) }
    val formations = lu?.formations.orEmpty()
    val montree = rubriqueMontree(rubrique, lu?.formations?.map { it.formation.uuid }, ouverte ?: lu?.derniereFormation)
    val ensemble = Rubriques.ensemble(montree)

    fun choisir(cle: String) {
        rubrique = cle
        recherche = ""
        feuille = false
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
    BackHandler(enabled = recherche.isNotEmpty() || montree != Rubriques.ACCUEIL) {
        if (recherche.isNotEmpty()) recherche = "" else choisir(Rubriques.ACCUEIL)
    }

    val liens = LiensAppli(
        synchro = { navigateur.aller(RouteEtatSynchro) },
        recues = { navigateur.aller(RouteRecues) },
        reglages = { navigateur.aller(RouteReglages) },
        aide = { navigateur.aller(RouteAide) },
    )
    val ressources = LocalContext.current.resources
    val synchro = remember(lu?.avis, enScene) { resumeSynchro(ressources, lu?.avis?.situation, lu?.avis?.nasInjoignable == true, enScene, maintenant) }
    // Changer de formation : dans la colonne, elles sont déjà toutes là ; une seule, il n'y a rien à choisir.
    val ouvrirFeuille = if (!enColonne && formations.size > 1) ({ feuille = true }) else null

    // Ce que chaque page a de propre (défilement, page de la liseuse) est retrouvé quand on y revient.
    val pages = rememberSaveableStateHolder()
    val page: @Composable (Modifier) -> Unit = { m ->
        pages.SaveableStateProvider(montree) {
            when {
                montree == Rubriques.SETLISTS -> EcranSetlists(navigateur, dansCoquille = true)
                lu == null -> PageOrdinaire(montree, null, "", {}, maintenant, m) { Chargement() }
                ensemble != null -> Column(m.fillMaxSize()) {
                    // « NAS éteint » n'est pas répété ici (l'accueil le dit) : il l'est chaque soir, et la page est aux morceaux.
                    if (!enScene && lu.avis != null) Bandeaux(lu.avis, navigateur, nas = false)
                    TirerPourSynchroniser(Modifier.weight(1f).fillMaxWidth()) {
                        PageFormation(formations.first { it.formation.uuid == ensemble }, navigateur, Modifier.fillMaxSize(), surChangerFormation = ouvrirFeuille)
                    }
                }
                else -> PageOrdinaire(montree, lu, recherche, { recherche = it }, maintenant, m) {
                    TirerPourSynchroniser(Modifier.fillMaxSize()) {
                        Column(Modifier.fillMaxSize()) {
                            // Tablette pas encore reliée : l'écran vide le dit déjà (et le bouton « Relier la tablette »).
                            // « Plus » dit l'état de la synchronisation sur sa première ligne : pas deux fois.
                            if (!enScene && lu.avis != null) Bandeaux(lu.avis, navigateur, etatSynchro = !lu.vide && montree != Rubriques.PLUS, nas = montree != Rubriques.PLUS)
                            Box(Modifier.weight(1f).fillMaxWidth()) {
                                when {
                                    montree == Rubriques.PLUS -> PagePlus(synchro, lu.recues.size, liens)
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
                                    else -> Accueil(lu, setlists, maintenant, navigateur, ::choisir)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    val schema = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize().testTag("ecran:Bibliothèque")) {
        Surface(color = schema.background, modifier = Modifier.fillMaxSize()) {
            // La feuille ouverte, ce qui est derrière ne se lit plus et ne se touche plus.
            Column(if (feuille) Modifier.fillMaxSize().clearAndSetSemantics {} else Modifier.fillMaxSize()) {
                Spacer(Modifier.fillMaxWidth().background(if (enColonne) schema.surface else schema.background).windowInsetsTopHeight(WindowInsets.safeDrawing))
                Column(
                    Modifier.weight(1f).fillMaxWidth().consumeWindowInsets(WindowInsets.safeDrawing.only(WindowInsetsSides.Top))
                        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)),
                ) {
                    // En scène (relance de l'appli, « Revenir » d'une partie illisible) : le dire, la sortie et
                    // « Reprendre », sans attendre la base (une grande bibliothèque est longue à lire, §12.10).
                    RepereScene(navigateur)
                    if (!enColonne) {
                        val barre = hauteurBarreBas
                        Box(Modifier.weight(1f).fillMaxWidth().consumeWindowInsets(PaddingValues(bottom = barre)).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) {
                            page(Modifier)
                        }
                    } else if (lu == null) {
                        Chargement(Modifier.weight(1f))
                    } else {
                        Row(Modifier.weight(1f)) {
                            ColonneNavigation(montree, ContenuColonne(formations, lu.recues.size, synchro), liens, ::choisir, Modifier.width(LARGEUR_COLONNE).fillMaxHeight())
                            VerticalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
                            Box(Modifier.weight(1f).fillMaxHeight().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) { page(Modifier) }
                        }
                    }
                }
                if (!enColonne) {
                    PlaceDesMessages(hauteurBarreBas)
                    BarreBas(Onglet.de(montree), { onglet ->
                        // Un second toucher sur « Formations » : en choisir une autre.
                        if (onglet == Onglet.FORMATIONS && ensemble != null) ouvrirFeuille?.invoke() else choisir(onglet.cle)
                    })
                }
            }
        }
        if (!enColonne) {
            FeuilleFormations(feuille && lu != null, formations, ensemble, { choisir(Rubriques.formation(it)) }, { feuille = false })
        }
    }
}

private val LARGEUR_COLONNE = 268.dp

/** Le haut d'une page sans haut à elle : titre, ce qu'il y a dessous, et la recherche dans toute la bibliothèque. */
@Composable
private fun PageOrdinaire(rubrique: String, lu: Lu?, recherche: String, surRecherche: (String) -> Unit, maintenant: Instant, modifier: Modifier, contenu: @Composable () -> Unit) {
    val titre = when {
        rubrique == Rubriques.PLUS -> R.string.accueil_onglet_plus
        rubrique in Rubriques.FILTRES -> R.string.accueil_onglet_morceaux
        rubrique == Rubriques.ACCUEIL -> R.string.bibliotheque_titre
        else -> R.string.accueil_onglet_formations
    }
    val sousTitre = when {
        lu == null -> "" // sa ligne est gardée : la barre ne grandit pas ensuite
        lu.moi == null -> stringResource(R.string.bibliotheque_pas_reliee)
        rubrique in Rubriques.FILTRES -> nombreMorceaux(lu.oeuvres.size)
        // La date de la synchronisation est écrite juste dessous.
        rubrique == Rubriques.PLUS -> lu.nomMoi.orEmpty()
        else -> listOfNotNull(
            lu.nomMoi,
            lu.derniereSynchro?.let { stringResource(R.string.bibliotheque_synchronisee, Formats.moment(it, maintenant)) }
                ?: stringResource(R.string.bibliotheque_jamais_synchronisee),
        ).joinToString(" · ")
    }
    // La place du champ est gardée pendant le chargement, comme celle du sous-titre.
    val avecRecherche = rubrique == Rubriques.ACCUEIL || rubrique in Rubriques.FILTRES
    val aCote = avecRecherche && !ecranEtroit
    val champ: @Composable (Modifier) -> Unit = { m -> ChampRecherche(recherche, surRecherche, m, indication = stringResource(R.string.accueil_recherche)) }
    Column(modifier.fillMaxSize()) {
        BarreHaut(stringResource(titre), sousTitre = sousTitre, actions = { if (aCote) champ(Modifier.width(320.dp).padding(top = 8.dp, bottom = 8.dp, end = 8.dp)) })
        if (avecRecherche && !aCote) champ(Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 4.dp))
        Box(Modifier.weight(1f).fillMaxWidth()) { contenu() }
    }
}

/** Ce que disent les bandeaux (et la ligne « Synchronisation » de la navigation). */
private class Avis(val situation: SituationSynchro, val enAttente: Int, val nasInjoignable: Boolean)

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
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (etatSynchro) BandeauEtat(Modifier.fillMaxWidth(), annotationsEtNas = false, situation = avis.situation)
        BandeauMiseAJour(Modifier.fillMaxWidth())
        if (etatSynchro && enAttente > 0) {
            BandeauInfo(
                texte = pluralStringResource(R.plurals.bibliotheque_annotations_en_attente, enAttente, enAttente),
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

/** "#1E88E5" → la couleur ; null si le texte n'est pas une couleur. */
fun lireCouleur(texte: String): Color? {
    val hex = texte.trim().removePrefix("#")
    if (hex.length != 6) return null
    return hex.toLongOrNull(16)?.let { Color(0xFF000000 or it) }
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
                        ListeAdaptee(lu.recentes, cle = { it.partie.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { r ->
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
        Modifier.fillMaxWidth().padding(horizontal = 16.dp).selectableGroup(),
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
            PuceFiltre(texte, filtre == choisi, Modifier.testTag("filtre:$filtre")) { surChoix(filtre) }
        }
    }
}

/** Un filtre : 40 dp de haut à l'écran, 48 sous le doigt (56 sur liseuse). Plein quand c'est celui d'aujourd'hui. */
@Composable
private fun PuceFiltre(texte: String, choisie: Boolean, modifier: Modifier = Modifier, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val (fond, encre) = when {
        !choisie -> schema.surface to schema.onSurface
        estEink -> schema.onSurface to schema.surface
        else -> n.accentFond to schema.primary
    }
    val forme = LocalFormes.current.puce
    Box(
        modifier.selectable(choisie, role = Role.RadioButton, onClick = surClic).minimumInteractiveComponentSize().padding(vertical = 4.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            texte,
            style = MaterialTheme.typography.labelLarge.copy(fontSize = 15.sp, lineHeight = 20.sp),
            fontWeight = if (choisie) FontWeight.Bold else FontWeight.Medium,
            color = encre,
            modifier = Modifier.background(fond, forme)
                .border(n.bordure, if (choisie && !estEink) schema.primary else if (estEink) schema.outline else n.ligne, forme)
                .padding(horizontal = 12.dp, vertical = 9.dp),
        )
    }
}

/** Les partitions reçues pas encore rangées sur le NAS, lisibles tout de suite. */
@Composable
private fun PartitionsRecues(recues: List<EnvoiImport>, maintenant: Instant, navigateur: Navigateur) {
    Column(Modifier.fillMaxSize()) {
        val explication: @Composable (Modifier) -> Unit = { m ->
            Text(
                stringResource(R.string.bibliotheque_recues_explication),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = m,
            )
        }
        val gerer: @Composable () -> Unit = {
            BoutonTexte(stringResource(R.string.bibliotheque_gerer_recues), { navigateur.aller(RouteRecues) })
        }
        if (ecranEtroit) {
            explication(Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp))
            gerer()
        } else {
            Row(
                Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                explication(Modifier.weight(1f))
                gerer()
            }
        }
        if (recues.isEmpty()) {
            EcranVide(stringResource(R.string.bibliotheque_recues_vide_titre), stringResource(R.string.bibliotheque_recues_vide_message))
        } else {
            BoxWithConstraints(Modifier.weight(1f)) {
                ListeAdaptee(recues, cle = { it.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { r ->
                    LigneRecue(r, maintenant, navigateur)
                }
            }
        }
    }
}

/**
 * La rubrique « Accueil » : la setlist du jour en grand, les setlists à venir avec leur état hors
 * ligne, les partitions ouvertes récemment, et un rappel des partitions reçues.
 */
@Composable
private fun Accueil(lu: Lu, setlists: SetlistsAccueil, maintenant: Instant, navigateur: Navigateur, surRubrique: (String) -> Unit) {
    val recentes = lu.recentes
    val recues = lu.recues
    val noms = lu.formations.associate { it.formation.uuid to it.formation.nom }

    // Sur une liseuse, l'accueil attend aussi l'état hors ligne des setlists montrées : chaque changement de
    // l'écran y est un rafraîchissement, il s'affiche donc une seule fois, complet (pas d'étiquettes « Prête
    // hors ligne » qui arrivent après coup).
    if (estEink && !setlists.etatsLus) {
        Chargement()
        return
    }
    if (lu.oeuvres.isEmpty() && lu.setlists.isEmpty() && recues.isEmpty()) {
        EcranVide(stringResource(R.string.bibliotheque_vide_titre), stringResource(R.string.bibliotheque_vide_message))
        return
    }
    Column(Modifier.fillMaxSize().then(defilementVertical()).padding(bottom = 16.dp).testTag("accueil")) {
        for (s in setlists.duJour) {
            CarteDuJour(s, setlists.etats[s.uuid], setlists.aujourdHui, noms[s.ensemble], navigateur)
        }
        EnTeteSection(
            stringResource(R.string.bibliotheque_setlists_a_venir),
            action = stringResource(R.string.bibliotheque_toutes_setlists),
            surAction = { surRubrique(Rubriques.SETLISTS) },
        )
        if (setlists.suivantes.isEmpty()) {
            TexteDiscret(stringResource(R.string.bibliotheque_aucune_setlist_a_venir))
        }
        for (s in setlists.suivantes) {
            LigneSetlist(s, setlists.etats[s.uuid], setlists.aujourdHui, { navigateur.aller(RouteSetlist(s.uuid)) }, formation = noms[s.ensemble])
            HorizontalDivider(Modifier.padding(horizontal = 16.dp), color = LocalNuancier.current.ligne)
        }
        EnTeteSection(
            stringResource(R.string.bibliotheque_ouvertes_recemment),
            action = if (recentes.size > 3) stringResource(R.string.bibliotheque_voir_tout) else null,
            surAction = { surRubrique(Rubriques.RECENTS) },
        )
        if (recentes.isEmpty()) {
            TexteDiscret(stringResource(R.string.bibliotheque_recents_vide_message))
        }
        for (r in recentes.take(3)) {
            LigneRecente(r, maintenant, navigateur)
        }
        if (recues.isNotEmpty()) {
            EnTeteSection(stringResource(R.string.accueil_plus_recues))
            LigneSimple(
                titre = pluralStringResource(R.plurals.bibliotheque_recues_attente, recues.size, recues.size),
                detail = stringResource(R.string.bibliotheque_recues_explication),
                surClic = { surRubrique(Rubriques.RECUES) },
                modifier = Modifier.testTag("rappel-recues"),
            )
        }
    }
}

@Composable
private fun TexteDiscret(texte: String) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

/** La setlist du jour, en grand : quand, où, son état hors ligne, et « Jouer la setlist ». */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CarteDuJour(setlist: SetlistResume, etat: EtatSetlistHorsLigne?, aujourdHui: LocalDate, formation: String?, navigateur: Navigateur) {
    val n = LocalNuancier.current
    Surface(
        shape = MaterialTheme.shapes.medium,
        color = if (estEink) MaterialTheme.colorScheme.surface else n.accentFond,
        border = androidx.compose.foundation.BorderStroke(n.bordure, if (estEink) MaterialTheme.colorScheme.onSurface else n.accentFond),
        modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp).testTag("carte-du-jour"),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                stringResource(R.string.bibliotheque_aujourdhui).uppercase(),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (ecranEtroit) {
                Text(setlist.titre, style = MaterialTheme.typography.headlineSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                EtiquetteEtat(etat)
            } else {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        setlist.titre,
                        style = MaterialTheme.typography.headlineSmall,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    EtiquetteEtat(etat)
                }
            }
            Text(
                listOfNotNull(Formats.quandEtOu(setlist.date, setlist.heure, setlist.lieu, aujourdHui), formation).joinToString(" · "),
                style = MaterialTheme.typography.bodyLarge,
            )
            Spacer(Modifier.height(4.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                val premier = etat?.premier
                BoutonPrincipal(
                    stringResource(R.string.bibliotheque_jouer_setlist),
                    { navigateur.aller(RouteLecture(setlist = setlist.uuid, element = premier?.cle)) },
                    actif = premier != null,
                )
                BoutonSecondaire(stringResource(R.string.bibliotheque_voir_setlist), { navigateur.aller(RouteSetlist(setlist.uuid)) })
            }
        }
    }
}
