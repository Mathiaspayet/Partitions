package fr.partitions.lecteur.ui.bibliotheque

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.coerceAtLeast
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.LocalMargeBasse
import fr.partitions.lecteur.ui.composants.LocalSurTable
import fr.partitions.lecteur.ui.composants.decouperEnPages
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.delay

/** Une case de la page : un morceau, le bandeau des archivés, ou « aucun morceau en cours ». */
private sealed interface Case {
    data object AucunEnCours : Case
    data class Archives(val nombre: Int) : Case
    data class Morceau(val morceau: MorceauFormation) : Case

    /** Le côté de la liste fait partie de la clé : un morceau archivé ne fait pas défiler la liste jusqu'à lui. */
    val cle: String
        get() = when (this) {
            AucunEnCours -> "aucun-en-cours"
            is Archives -> CLE_ARCHIVES
            is Morceau -> (if (morceau.archive) ARCHIVE else "cours:") + morceau.oeuvre.uuid
        }

    companion object {
        const val CLE_ARCHIVES = "archives"
        const val ARCHIVE = "archive:"
    }
}

/** Deux colonnes de morceaux à partir de cette largeur (à taille de texte normale), si chaque morceau n'a qu'une partie. */
internal val LARGEUR_DEUX_COLONNES = 680.dp

/** Le tableau des instruments laisse au moins cette place au titre ; sinon les parties restent en pastilles dessous. */
private val TITRE_MINIMAL = 240.dp

/**
 * TOUT l'écran d'une formation (§7.4, §12.9), haut compris : ses morceaux en cours, puis ceux que la personne a archivés,
 * en liste ou en vignettes, avec une recherche limitée à ce répertoire. Partagé par l'accueil et l'écran « Formation ».
 *
 * Au téléphone, le nom défile avec les morceaux et la recherche reste en haut ; ailleurs, tout le haut reste en place.
 *
 * `surChangerFormation` : toucher le nom propose les autres formations (là où aucune colonne ne les montre déjà) ;
 * `retour` : une flèche devant le nom. Le geste « tirer pour synchroniser » et les marges de l'écran (barres d'Android)
 * restent à l'appelant.
 */
@Composable
fun PageFormation(
    formation: FormationAccueil,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
    surChangerFormation: (() -> Unit)? = null,
    retour: (() -> Unit)? = null,
) {
    val conteneur = LocalConteneur.current
    val ensemble = formation.formation.uuid
    val lue by remember(ensemble) { conteneur.bibliotheque.repertoire(ensemble, ReglageInstruments.flux(conteneur, ensemble)) }.collectAsState(initial = null)
    // null : le réglage n'est pas encore lu ; la liste ne s'affiche pas un instant avant les vignettes.
    val affichage by remember(conteneur) { ReglageAffichage.vignettes(conteneur) }.collectAsState(initial = null)
    var filtre by rememberSaveable(ensemble) { mutableStateOf("") }
    // « Retour » rend d'abord tout le répertoire, comme dans « Morceaux ».
    BackHandler(enabled = filtre.isNotEmpty()) { filtre = "" }
    // Une autre recherche repart du haut ; revenir d'une partition retrouve la liste où on l'a laissée.
    val etat = rememberSaveable(ensemble, filtre, saver = LazyGridState.Saver) { LazyGridState() }
    val echelle = LocalDensity.current.fontScale.coerceAtLeast(1f)
    val liste = lue
    val vignettes = affichage
    val cases = remember(liste, filtre) { liste?.let { rangerCases(it, filtre) }.orEmpty() }
    BoxWithConstraints(modifier) {
        val largeur = maxWidth
        fun commandes(surFiltre: (String) -> Unit) = CommandesFormation(
            formation = formation,
            filtre = filtre,
            surFiltre = surFiltre,
            instruments = liste?.takeIf { l -> l.morceaux.any { it.nbParties > 1 } },
            surInstruments = { ReglageInstruments.choisir(conteneur, ensemble, it) },
            vignettes = vignettes == true,
            surAffichage = { ReglageAffichage.choisir(conteneur, it) },
            surChangerFormation = surChangerFormation,
            retour = retour,
        )
        val morceaux: @Composable (Dp, (@Composable () -> Unit)?, Modifier) -> Unit = { hauteurHaut, haut, place ->
            if (liste != null && vignettes != null) Repertoire(liste, cases, formation, filtre, vignettes, largeur, echelle, etat, hauteurHaut, haut, navigateur, place)
        }
        val montree = liste != null && vignettes != null && cases.isNotEmpty()

        if (estEink || largeur >= LARGEUR_GRANDE) {
            Column(Modifier.fillMaxSize()) {
                HautFixe(commandes { filtre = it }, largeur, echelle)
                if (montree) morceaux(0.dp, null, Modifier.weight(1f)) else SansMorceau(liste, vignettes, filtre, Modifier.weight(1f))
            }
            return@BoxWithConstraints
        }

        // Le même champ de recherche dans tous les cas, posé par-dessus : il garde la main (et le clavier) quand la liste change dessous.
        var hauteurTitre by remember { mutableIntStateOf(0) }
        // Écrire dans la barre repliée ne la déplie pas : le champ ne descend pas sous le doigt.
        var resteReplie by rememberSaveable(ensemble) { mutableStateOf(false) }
        val sansTitre = resteReplie && filtre.isNotEmpty() || !montree && etat.firstVisibleItemIndex > 0
        val replie by remember(etat, sansTitre) { derivedStateOf { sansTitre || etat.firstVisibleItemIndex > 0 || hauteurTitre in 1..etat.firstVisibleItemScrollOffset } }
        val c = commandes {
            if (filtre.isEmpty()) resteReplie = replie
            filtre = it
        }
        val haut: @Composable () -> Unit = {
            Column {
                if (!sansTitre) RangTitre(c, largeur, Modifier.onSizeChanged { hauteurTitre = it.height })
                Spacer(Modifier.height(HAUTEUR_RECHERCHE))
            }
        }
        Box(Modifier.fillMaxSize().clipToBounds()) {
            if (montree) {
                morceaux(hauteurRangTitre + HAUTEUR_RECHERCHE, haut, Modifier.fillMaxSize())
            } else {
                Column(Modifier.fillMaxSize()) {
                    haut()
                    SansMorceau(liste, vignettes, filtre, Modifier.weight(1f))
                }
            }
            // Lu au moment de placer : faire défiler ne recompose rien.
            RangRecherche(c, largeur, replie, Modifier.offset { IntOffset(0, if (replie) 0 else (hauteurTitre - etat.firstVisibleItemScrollOffset).coerceAtLeast(0)) })
        }
    }
}

/** À la place des morceaux : pas encore lus, répertoire vide, ou recherche sans résultat. */
@Composable
private fun SansMorceau(liste: ListeFormation?, vignettes: Boolean?, filtre: String, modifier: Modifier) {
    when {
        liste == null || vignettes == null -> Attente(modifier)
        liste.morceaux.isEmpty() -> EcranVide(
            titre = stringResource(R.string.bibliotheque_repertoire_vide_titre),
            message = stringResource(R.string.bibliotheque_repertoire_vide_message),
            modifier = modifier,
        )
        else -> EcranVide(
            titre = stringResource(R.string.bibliotheque_recherche_rien, filtre.trim()),
            message = stringResource(R.string.bibliotheque_recherche_rien_message),
            modifier = modifier,
        )
    }
}

/** Rien d'abord, puis « Chargement… » si cela dure : une roue qui ne fait que passer se voit comme un clignotement. */
@Composable
internal fun Attente(modifier: Modifier = Modifier) {
    var longue by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay(PATIENCE_CHARGEMENT_MS)
        longue = true
    }
    if (longue) Chargement(modifier) else Box(modifier.fillMaxSize())
}

private const val PATIENCE_CHARGEMENT_MS = 500L

private fun rangerCases(liste: ListeFormation, filtre: String): List<Case> {
    val filtres = if (filtre.isBlank()) {
        liste.morceaux
    } else {
        Recherche.filtrer(liste.morceaux, filtre, titre = { it.oeuvre.titre }, autres = { listOf(it.oeuvre.compositeur, it.oeuvre.arrangeur) })
    }
    val (archives, enCours) = filtres.partition { it.archive }
    return buildList {
        if (enCours.isEmpty() && archives.isNotEmpty()) add(Case.AucunEnCours)
        enCours.mapTo(this) { Case.Morceau(it) }
        if (archives.isNotEmpty()) add(Case.Archives(archives.size))
        archives.mapTo(this) { Case.Morceau(it) }
    }
}

/** Les morceaux. `haut` : ce qui défile au-dessus d'eux (au téléphone), haut de `hauteurHaut` à peu près. */
@Composable
private fun Repertoire(
    liste: ListeFormation, cases: List<Case>, formation: FormationAccueil, filtre: String, vignettes: Boolean, largeur: Dp, echelle: Float,
    etat: LazyGridState, hauteurHaut: Dp, haut: (@Composable () -> Unit)?, navigateur: Navigateur, modifier: Modifier,
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val ensemble = formation.formation.uuid
    // Une seule partie par morceau, toujours la mienne : ni boutons, ni « Saxophone baryton » répété à chaque ligne.
    val plusieurs = remember(liste) { liste.morceaux.any { it.parties.size > 1 } }
    fun ouvrir(m: MorceauFormation) = ouvrirOeuvre(navigateur, m.oeuvre, ensemble)
    fun actions(m: MorceauFormation): ActionsMorceau {
        val o = m.oeuvre
        return ActionsMorceau(
            surPartie = { navigateur.aller(RouteLecture(partie = it)) },
            surFiche = { navigateur.aller(RouteOeuvre(o.uuid, ensemble)) },
            surFavori = { basculerFavori(conteneur, portee, o.uuid, !o.favori) },
            surNouvelleSetlist = { navigateur.aller(RouteEditionSetlist(oeuvre = o.uuid, ensemble = ensemble)) },
            surArchiver = if (enScene) null else ({ changerArchive(conteneur, MorceauDeFormation(o.uuid, o.titre, ensemble, formation.formation.nom), !m.archive) }),
        )
    }

    if (vignettes) {
        BoxWithConstraints(modifier.fillMaxSize()) {
            val archives = remember(liste) { liste.morceaux.count { it.archive } }
            val mesures = mesuresVignettes(largeur, maxHeight - hauteurHaut - LocalMargeBasse.current, liste.morceaux.size - archives, archives, plusieurs)
            // Un seul mesureur pour toute la grille : « Ténor 1 » n'est mesuré qu'une fois.
            val mesureur = rememberTextMeasurer(cacheSize = 64)
            val vignette: @Composable (MorceauFormation) -> Unit = { m -> VignetteMorceau(m, plusieurs, formation.mienne, mesures, mesureur, actions(m), { ouvrir(m) }) }
            when {
                estEink -> PagesVignettes(cases, filtre, mesures, vignette)
                !miniaturesPretes(mesures.largeur) { aMontrer(cases, etat, mesures.colonnes, maxHeight, mesures.hauteur + mesures.rang) } -> EnAttendant(haut)
                else -> GrilleVignettes(cases, filtre, etat, mesures, haut, vignette)
            }
        }
        return
    }
    val grand = largeur >= LARGEUR_GRANDE
    val simples = mesuresLigne(grand)
    val tableau = if (plusieurs && grand) tableauInstruments(liste.morceaux, largeur, simples, echelle) else null
    val mesures = if (plusieurs && tableau == null) mesuresPastilles(grand) else simples
    val colonnes = if (!plusieurs && largeur >= LARGEUR_DEUX_COLONNES * echelle) 2 else 1
    val ligne: @Composable (MorceauFormation) -> Unit = { m ->
        val a = actions(m)
        LigneMorceau(
            m, plusieurs, formation.mienne, mesures, a, { ouvrir(m) },
            cases = tableau?.let { t ->
                { surPlus ->
                    Spacer(Modifier.width(12.dp))
                    CasesInstruments(t.cases[m.oeuvre.uuid].orEmpty(), t.largeurs, m.oeuvre.uuid, a.surPartie, surPlus)
                    LienParties(m, t.largeurLien, a.surFiche)
                }
            },
        )
    }
    if (estEink) {
        PagesLignes(cases, filtre, mesures.hauteur, colonnes, mesures.marge, modifier, ligne)
        return
    }
    BoxWithConstraints(modifier.fillMaxSize()) {
        if (miniaturesPretes(mesures.vignette.width) { aMontrer(cases, etat, colonnes, maxHeight, mesures.hauteur) }) {
            GrilleLignes(cases, filtre, etat, colonnes, mesures.marge, haut, ligne)
        } else {
            EnAttendant(haut)
        }
    }
}

/** Le temps de lire les premières miniatures : le haut est déjà là, à sa place. */
@Composable
private fun EnAttendant(haut: (@Composable () -> Unit)?) = Column(Modifier.fillMaxSize()) {
    haut?.invoke()
    Attente(Modifier.weight(1f))
}

/** Les pages du premier écran, là où la liste va s'ouvrir. */
private fun aMontrer(cases: List<Case>, etat: LazyGridState, colonnes: Int, hauteur: Dp, rang: Dp): List<String?> =
    cases.drop((etat.firstVisibleItemIndex - 1).coerceAtLeast(0)).take(colonnes * (hauteur / rang + 1).toInt()).filterIsInstance<Case.Morceau>().map { it.morceau.vitrine }

// --- Le tableau des instruments (grand écran) ---

private class Tableau(val cases: Map<String, List<CaseInstrument>>, val largeurs: List<Dp>, val largeurLien: Dp)

/**
 * Les colonnes d'instruments qui tiennent à côté des titres, chacune aussi large que son plus long nom ; null s'il n'y a
 * pas la place d'au moins trois (tablette tenue droite) : des pastilles sous le titre en montrent alors plus. Calculé sur tout le répertoire : les colonnes ne bougent pas pendant une recherche.
 */
@Composable
private fun tableauInstruments(morceaux: List<MorceauFormation>, largeur: Dp, mesures: MesuresLigne, echelle: Float): Tableau? {
    val style = stylePastille(true)
    val densite = LocalDensity.current
    val mesureur = rememberTextMeasurer(cacheSize = 64)
    val lien = 104.dp * echelle
    return remember(morceaux, largeur, mesures, densite, style) {
        val connues = HashMap<String, Dp>()
        fun largeurDe(case: CaseInstrument): Dp = when (case) {
            is CaseInstrument.Partie -> connues.getOrPut(case.partie.libelle) { with(densite) { mesureur.measure(case.partie.libelle, style, maxLines = 1).size.width.toDp() } } +
                26.dp + if (case.partie.presente) 0.dp else 19.dp
            is CaseInstrument.Plus -> 64.dp
            CaseInstrument.Vide -> 0.dp
        }
        val place = largeur - mesures.marge - mesures.vignette.width - mesures.ecart - TITRE_MINIMAL * echelle - 12.dp - lien - 60.dp
        val toutes = ColonnesInstruments.nombre(morceaux)
        (toutes downTo minOf(toutes, 3)).firstNotNullOfOrNull { garder ->
            val cases = ColonnesInstruments.ranger(morceaux, garder)
            val largeurs = List(cases.values.firstOrNull()?.size ?: 0) { j -> max(84.dp, cases.values.maxOf { largeurDe(it[j]) }) }
            if (largeurs.fold(0.dp, Dp::plus) <= place) Tableau(cases, largeurs, lien) else null
        }
    }
}

/** « 44 parties › » : toutes les parties du morceau, dans sa fiche. */
@Composable
private fun RowScope.LienParties(morceau: MorceauFormation, largeur: Dp, surClic: () -> Unit) {
    val encre = MaterialTheme.colorScheme.onSurfaceVariant
    Row(
        Modifier.width(largeur).heightIn(min = 48.dp).align(Alignment.CenterVertically).clickable(role = Role.Button, onClick = surClic).testTag("parties:${morceau.oeuvre.uuid}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.End,
    ) {
        Text(pluralStringResource(R.plurals.bibliotheque_nb_parties, morceau.nbParties, morceau.nbParties), style = styleDetail(true), color = encre, maxLines = 1, textAlign = TextAlign.End)
        Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = encre, modifier = Modifier.size(20.dp))
    }
}

// --- Tablette et téléphone : une liste qui défile ---

/** Une case sur toute la largeur : le haut de la page, un titre. */
private fun LazyGridScope.casePleine(cle: String, contenu: @Composable () -> Unit) = item(key = cle, span = { GridItemSpan(maxLineSpan) }, contentType = cle) { contenu() }

@Composable
private fun GrilleLignes(cases: List<Case>, filtre: String, etat: LazyGridState, colonnes: Int, marge: Dp, haut: (@Composable () -> Unit)?, ligne: @Composable (MorceauFormation) -> Unit) {
    LazyVerticalGrid(GridCells.Fixed(colonnes), Modifier.fillMaxSize().zoneArchives(etat, AVANT_ARCHIVES).testTag("repertoire"), etat, PaddingValues(bottom = 16.dp + LocalMargeBasse.current)) {
        if (haut != null) casePleine("haut", haut)
        items(cases, key = { it.cle }, span = { GridItemSpan(if (it is Case.Morceau) 1 else maxLineSpan) }, contentType = { it is Case.Morceau }) { case ->
            when (case) {
                Case.AucunEnCours -> AucunEnCours(filtre, Modifier.padding(horizontal = marge, vertical = 12.dp))
                is Case.Archives -> SeparateurArchives(case.nombre, Modifier.padding(start = marge, end = marge, top = AVANT_ARCHIVES + 18.dp, bottom = 8.dp))
                is Case.Morceau -> ligne(case.morceau)
            }
        }
    }
}

/** Chaque case comprend l'écart à sa droite et dessous (la zone tactile de « ⋮ » y déborde) : la grille n'en ajoute pas. */
@Composable
private fun GrilleVignettes(cases: List<Case>, filtre: String, etat: LazyGridState, mesures: MesuresVignettes, haut: (@Composable () -> Unit)?, vignette: @Composable (MorceauFormation) -> Unit) {
    val avant = (AVANT_ARCHIVES - mesures.rang).coerceAtLeast(0.dp)
    LazyVerticalGrid(
        GridCells.Fixed(mesures.colonnes),
        Modifier.fillMaxSize().zoneArchives(etat, avant).testTag("repertoire"),
        etat,
        PaddingValues(start = mesures.marge, end = mesures.marge - mesures.gouttiere, bottom = 8.dp + LocalMargeBasse.current),
    ) {
        casePleine("haut") {
            // Le haut va d'un bord à l'autre de l'écran, les morceaux entre les marges.
            Column(Modifier.horsMarges(mesures.marge, mesures.marge - mesures.gouttiere)) {
                haut?.invoke()
                Spacer(Modifier.height(if (haut == null) mesures.haut else mesures.haut - AIR_RECHERCHE))
            }
        }
        items(cases, key = { it.cle }, span = { GridItemSpan(if (it is Case.Morceau) 1 else maxLineSpan) }, contentType = { it is Case.Morceau }) { case ->
            when (case) {
                Case.AucunEnCours -> AucunEnCours(filtre, Modifier.padding(top = 8.dp, bottom = 20.dp, end = mesures.gouttiere))
                is Case.Archives -> SeparateurArchives(case.nombre, Modifier.padding(end = mesures.gouttiere, top = avant + 18.dp, bottom = 14.dp - mesures.pile))
                is Case.Morceau -> vignette(case.morceau)
            }
        }
    }
}

/** Mesure et place ce contenu comme si la grille n'avait pas de marges. */
private fun Modifier.horsMarges(debut: Dp, fin: Dp): Modifier = layout { mesurable, place ->
    val largeur = place.maxWidth + debut.roundToPx() + fin.roundToPx()
    val contenu = mesurable.measure(place.copy(minWidth = largeur, maxWidth = largeur))
    layout(place.maxWidth, contenu.height) { contenu.placeRelative(-debut.roundToPx(), 0) }
}

/** L'air entre le dernier morceau en cours et la zone des archivés. */
private val AVANT_ARCHIVES = 22.dp

/** Les archivés sont dans une zone un ton plus sombre, de `avant` sous le haut de leur titre jusqu'en bas de l'écran. */
@Composable
private fun Modifier.zoneArchives(etat: LazyGridState, avant: Dp): Modifier {
    val fond = LocalNuancier.current.fondDiscret
    val coin = LocalFormes.current.barre.topStart
    // Lu au moment de dessiner : faire défiler ne recompose rien.
    return drawBehind {
        val vues = etat.layoutInfo
        val titre = vues.visibleItemsInfo.firstOrNull { it.key == Case.CLE_ARCHIVES }
        val haut = when {
            titre != null -> (titre.offset.y - vues.viewportStartOffset + avant.toPx())
            // Le titre est passé : la zone prend tout l'écran, coins compris.
            (vues.visibleItemsInfo.firstOrNull()?.key as? String).orEmpty().startsWith(Case.ARCHIVE) -> -coin.toPx(size, this)
            else -> return@drawBehind
        }
        // Le bas de la forme, arrondi lui aussi, reste sous l'écran ; son haut défile avec le titre, sans déborder sur ce qui précède.
        val rayon = coin.toPx(size, this)
        clipRect { drawRoundRect(fond, Offset(0f, haut), Size(size.width, size.height - haut + rayon), CornerRadius(rayon)) }
    }
}

// --- Liseuse : des pages, des lignes toutes de la même hauteur ---

@Composable
private fun PagesLignes(cases: List<Case>, filtre: String, hauteur: Dp, colonnes: Int, marge: Dp, modifier: Modifier, ligne: @Composable (MorceauFormation) -> Unit) {
    val n = LocalNuancier.current
    val decouper = remember(cases, hauteur, colonnes, n.bordure) {
        { place: Dp -> rangerEnColonnes(cases, (place / (hauteur + n.bordure)).toInt(), colonnes) { it is Case.Archives } }
    }
    PagesLiseuse(filtre, decouper, modifier.testTag("repertoire")) { page ->
        Row(Modifier.fillMaxSize()) {
            for (c in 0 until colonnes) {
                val colonne = page.getOrNull(c).orEmpty()
                Column(Modifier.weight(1f)) {
                    colonne.forEachIndexed { i, case ->
                        when (case) {
                            null -> Box(Modifier.height(hauteur))
                            Case.AucunEnCours -> Box(Modifier.height(hauteur).padding(horizontal = marge), contentAlignment = Alignment.CenterStart) { AucunEnCours(filtre) }
                            is Case.Archives -> Box(Modifier.height(hauteur).padding(horizontal = marge), contentAlignment = Alignment.CenterStart) { SeparateurArchives(case.nombre) }
                            is Case.Morceau -> ligne(case.morceau)
                        }
                        // Entre deux morceaux seulement : ni sous le dernier, ni autour d'une place vide.
                        val entre = case != null && colonne.getOrNull(i + 1) != null
                        HorizontalDivider(Modifier.padding(horizontal = marge), thickness = n.bordure, color = if (entre) n.ligne else Color.Transparent)
                    }
                }
            }
        }
    }
}

@Composable
private fun PagesVignettes(cases: List<Case>, filtre: String, mesures: MesuresVignettes, vignette: @Composable (MorceauFormation) -> Unit) {
    val hauteurTitre = hauteurTitreGrille
    val decouper = remember(cases, mesures, hauteurTitre) {
        val rangs = buildList<List<Case>> {
            for (case in cases) {
                val dernier = lastOrNull()
                if (case is Case.Morceau && dernier != null && dernier.first() is Case.Morceau && dernier.size < mesures.colonnes) set(lastIndex, dernier + case) else add(listOf(case))
            }
        }
        fun titre(i: Int) = rangs[i].first() !is Case.Morceau
        val hauteurs = rangs.indices.map { i -> ((if (titre(i)) hauteurTitre else mesures.hauteur) + mesures.rang).value }
        ({ place: Dp -> decouperEnPages(hauteurs, (place - mesures.haut).value, ::titre).map { rangs.slice(it) } })
    }
    PagesLiseuse(filtre, decouper, Modifier.testTag("repertoire")) { page ->
        Column(Modifier.fillMaxWidth().padding(start = mesures.marge, top = mesures.haut)) {
            for (rang in page) {
                val titre = Modifier.padding(end = mesures.marge, bottom = mesures.rang).height(hauteurTitre)
                when (val premiere = rang.first()) {
                    Case.AucunEnCours -> Box(titre, contentAlignment = Alignment.CenterStart) { AucunEnCours(filtre) }
                    is Case.Archives -> Box(titre, contentAlignment = Alignment.CenterStart) { SeparateurArchives(premiere.nombre) }
                    is Case.Morceau -> Row { for (case in rang) if (case is Case.Morceau) vignette(case.morceau) }
                }
            }
        }
    }
}

@Composable
private fun AucunEnCours(filtre: String, modifier: Modifier = Modifier) {
    Text(
        stringResource(if (filtre.isBlank()) R.string.bibliotheque_aucun_en_cours else R.string.bibliotheque_aucun_en_cours_recherche),
        style = styleDetail(true), maxLines = if (estEink) 3 else Int.MAX_VALUE, overflow = TextOverflow.Ellipsis, modifier = modifier,
    )
}

/** « Archivés 4 … pour moi seulement » : le reste de la formation les voit toujours en cours. */
@Composable
private fun SeparateurArchives(nombre: Int, modifier: Modifier = Modifier) {
    val encre = MaterialTheme.colorScheme.onSurfaceVariant
    Row(modifier.fillMaxWidth().testTag("archives"), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            stringResource(R.string.bibliotheque_archives), style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.alignByBaseline().semantics { heading() },
        )
        Text("$nombre", style = styleDetail(true), fontWeight = Graisses.FORT, color = encre, modifier = Modifier.alignByBaseline())
        Text(stringResource(R.string.bibliotheque_archives_explication), style = styleDetail(true), color = encre, textAlign = TextAlign.End, modifier = Modifier.weight(1f).alignByBaseline())
    }
}

/**
 * L'écran d'une formation, ouvert seul (depuis une fiche, un lien) : son répertoire, avec MA partie dans cette formation
 * (ma clarinette de l'harmonie, mon saxo du big band).
 */
@Composable
fun EcranFormation(route: RouteFormation, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val formations by remember(source) { source.formations() }.collectAsState(initial = null)
    val formation = formations?.firstOrNull { it.formation.uuid == route.ensemble }
    if (formation == null) {
        EcranAvecBarre(titre = stringResource(R.string.bibliotheque_titre_formation), retour = navigateur::retour, modifier = Modifier.testTag("ecran:Formation")) {
            if (formations == null) {
                Chargement()
            } else {
                EcranVide(
                    titre = stringResource(R.string.bibliotheque_formation_absente_titre),
                    message = stringResource(R.string.bibliotheque_formation_absente_message),
                    action = stringResource(R.string.bibliotheque_retour_bibliotheque),
                    surAction = navigateur::retour,
                )
            }
        }
        return
    }
    Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.fillMaxSize().testTag("ecran:Formation")) {
        TirerPourSynchroniser(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing)) {
            CompositionLocalProvider(LocalSurTable provides true) {
                AccentFormation(formation.formation.couleur) { PageFormation(formation, navigateur, Modifier.fillMaxSize(), retour = navigateur::retour) }
            }
        }
    }
}
