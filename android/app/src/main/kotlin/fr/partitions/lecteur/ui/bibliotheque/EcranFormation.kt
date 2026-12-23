package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.decouperEnPages
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.perimetre.Familles

/** Une case de la page : un morceau, le bandeau des archivés, ou « aucun morceau en cours ». */
private sealed interface Case {
    data object AucunEnCours : Case
    data class Archives(val nombre: Int) : Case
    data class Morceau(val morceau: MorceauFormation) : Case

    /** Le côté de la liste fait partie de la clé : un morceau archivé ne fait pas défiler la liste jusqu'à lui. */
    val cle: String
        get() = when (this) {
            AucunEnCours -> "aucun-en-cours"
            is Archives -> "archives"
            is Morceau -> (if (morceau.archive) "archive:" else "cours:") + morceau.oeuvre.uuid
        }
}

/** Deux colonnes de morceaux à partir de cette largeur (à taille de texte normale), si chaque morceau n'a qu'une partie. */
private val LARGEUR_DEUX_COLONNES = 680.dp

/** Le tableau des instruments laisse au moins cette place au titre ; sinon les parties restent en pastilles dessous. */
private val TITRE_MINIMAL = 240.dp

/**
 * TOUT l'écran d'une formation (§7.4, §12.9), haut compris : ses morceaux en cours, puis ceux que la personne a archivés,
 * en liste ou en vignettes, avec une recherche limitée à ce répertoire. Partagé par l'accueil et l'écran « Formation ».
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
    val echelle = LocalDensity.current.fontScale.coerceAtLeast(1f)
    BoxWithConstraints(modifier) {
        val largeur = maxWidth
        val liste = lue
        val vignettes = affichage
        Column(Modifier.fillMaxSize()) {
            HautFormation(
                formation = formation,
                largeur = largeur,
                echelle = echelle,
                filtre = filtre,
                surFiltre = { filtre = it },
                instruments = liste?.takeIf { l -> l.morceaux.any { it.nbParties > 1 } },
                surInstruments = { ReglageInstruments.choisir(conteneur, ensemble, it) },
                vignettes = vignettes == true,
                surAffichage = { ReglageAffichage.choisir(conteneur, it) },
                surChangerFormation = surChangerFormation,
                retour = retour,
            )
            when {
                liste == null || vignettes == null -> Chargement(Modifier.weight(1f))
                liste.morceaux.isEmpty() -> EcranVide(
                    titre = stringResource(R.string.bibliotheque_repertoire_vide_titre),
                    message = stringResource(R.string.bibliotheque_repertoire_vide_message),
                    modifier = Modifier.weight(1f),
                )
                else -> Repertoire(liste, formation, filtre, vignettes, largeur, echelle, navigateur, Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun Repertoire(
    liste: ListeFormation, formation: FormationAccueil, filtre: String, vignettes: Boolean, largeur: Dp, echelle: Float, navigateur: Navigateur, modifier: Modifier,
) {
    val cases = remember(liste, filtre) {
        val filtres = if (filtre.isBlank()) {
            liste.morceaux
        } else {
            Recherche.filtrer(liste.morceaux, filtre, titre = { it.oeuvre.titre }, autres = { listOf(it.oeuvre.compositeur, it.oeuvre.arrangeur) })
        }
        val (archives, enCours) = filtres.partition { it.archive }
        buildList<Case> {
            if (enCours.isEmpty() && archives.isNotEmpty()) add(Case.AucunEnCours)
            enCours.mapTo(this) { Case.Morceau(it) }
            if (archives.isNotEmpty()) add(Case.Archives(archives.size))
            archives.mapTo(this) { Case.Morceau(it) }
        }
    }
    if (cases.isEmpty()) {
        EcranVide(
            titre = stringResource(R.string.bibliotheque_recherche_rien, filtre.trim()),
            message = stringResource(R.string.bibliotheque_recherche_rien_message),
            modifier = modifier,
        )
        return
    }
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val ensemble = formation.formation.uuid
    // Une seule partie par morceau, toujours la mienne : ni pastilles, ni « Saxophone baryton » répété à chaque ligne.
    val plusieurs = remember(liste) { liste.morceaux.any { it.parties.size > 1 } }
    val legende = when (liste.choix) {
        Familles.MES_INSTRUMENTS -> liste.miennes.joinToString(", ").ifEmpty { null }
        Familles.TOUS -> null
        else -> liste.choix
    }
    fun ouvrir(m: MorceauFormation) = ouvrirOeuvre(navigateur, m.oeuvre, ensemble)
    fun actions(m: MorceauFormation): ActionsMorceau {
        val o = m.oeuvre
        return ActionsMorceau(
            surPartie = { navigateur.aller(RouteLecture(partie = it)) },
            surFiche = { navigateur.aller(RouteOeuvre(o.uuid, ensemble)) },
            surFavori = { basculerFavori(conteneur, portee, o.uuid, !o.favori) },
            surArchiver = if (enScene) null else ({ changerArchive(conteneur, MorceauDeFormation(o.uuid, o.titre, ensemble, formation.formation.nom), !m.archive) }),
        )
    }

    if (vignettes) {
        BoxWithConstraints(modifier.fillMaxSize()) {
            val archives = remember(liste) { liste.morceaux.count { it.archive } }
            val mesures = mesuresVignettes(largeur, maxHeight, liste.morceaux.size - archives, archives, plusieurs)
            // Un seul mesureur pour toute la grille : « Ténor 1 » n'est mesuré qu'une fois.
            val mesureur = rememberTextMeasurer(cacheSize = 64)
            val vignette: @Composable (MorceauFormation) -> Unit = { m -> VignetteMorceau(m, plusieurs, formation.mienne, mesures, mesureur, legende, actions(m), { ouvrir(m) }) }
            if (estEink) PagesVignettes(cases, filtre, mesures, vignette) else GrilleVignettes(cases, filtre, mesures, vignette)
        }
        return
    }
    val grand = largeur >= 600.dp
    val simples = mesuresLigne(grand)
    val tableau = if (plusieurs && grand) tableauInstruments(liste.morceaux, largeur, simples, echelle) else null
    val mesures = if (plusieurs && tableau == null) mesuresPastilles(grand) else simples
    val colonnes = if (!plusieurs && largeur >= LARGEUR_DEUX_COLONNES * echelle) 2 else 1
    val ligne: @Composable (MorceauFormation) -> Unit = { m ->
        val a = actions(m)
        LigneMorceau(
            m, plusieurs, formation.mienne, mesures, legende, a, { ouvrir(m) },
            cases = tableau?.let { t ->
                { surPlus ->
                    Spacer(Modifier.width(12.dp))
                    CasesInstruments(t.cases[m.oeuvre.uuid].orEmpty(), t.largeurs, m.oeuvre.uuid, a.surPartie, surPlus)
                    LienParties(m, t.largeurLien, a.surFiche)
                }
            },
        )
    }
    if (estEink) PagesLignes(cases, filtre, mesures.hauteur, colonnes, modifier, ligne) else GrilleLignes(cases, filtre, colonnes, mesures.marge, modifier, ligne)
}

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

/** Une autre recherche repart du haut ; revenir d'une partition retrouve la liste où on l'a laissée. */
@Composable
private fun etatGrille(filtre: String): LazyGridState = rememberSaveable(filtre, saver = LazyGridState.Saver) { LazyGridState() }

@Composable
private fun GrilleLignes(cases: List<Case>, filtre: String, colonnes: Int, marge: Dp, modifier: Modifier, ligne: @Composable (MorceauFormation) -> Unit) {
    LazyVerticalGrid(GridCells.Fixed(colonnes), modifier.fillMaxSize().testTag("repertoire"), etatGrille(filtre), PaddingValues(top = 4.dp, bottom = 16.dp)) {
        items(cases, key = { it.cle }, span = { GridItemSpan(if (it is Case.Morceau) 1 else maxLineSpan) }, contentType = { it is Case.Morceau }) { case ->
            when (case) {
                Case.AucunEnCours -> AucunEnCours(filtre, Modifier.padding(horizontal = marge, vertical = 12.dp))
                is Case.Archives -> SeparateurArchives(case.nombre, marge, Modifier.padding(top = 10.dp, bottom = 6.dp), filets = true)
                is Case.Morceau -> ligne(case.morceau)
            }
        }
    }
}

/** Chaque case comprend l'écart à sa droite et dessous (la zone tactile de « ⋮ » y déborde) : la grille n'en ajoute pas. */
@Composable
private fun GrilleVignettes(cases: List<Case>, filtre: String, mesures: MesuresVignettes, vignette: @Composable (MorceauFormation) -> Unit) {
    val etat = etatGrille(filtre)
    LazyVerticalGrid(
        GridCells.Fixed(mesures.colonnes),
        Modifier.fillMaxSize().zoneArchives(etat, cases).testTag("repertoire"),
        etat,
        PaddingValues(start = mesures.marge, end = mesures.marge - mesures.gouttiere, top = HAUT_GRILLE, bottom = 16.dp),
    ) {
        items(cases, key = { it.cle }, span = { GridItemSpan(if (it is Case.Morceau) 1 else maxLineSpan) }, contentType = { it is Case.Morceau }) { case ->
            when (case) {
                Case.AucunEnCours -> AucunEnCours(filtre, Modifier.padding(top = 8.dp, bottom = 20.dp, end = mesures.gouttiere))
                is Case.Archives -> SeparateurArchives(case.nombre, 0.dp, Modifier.padding(end = mesures.gouttiere, bottom = 8.dp), bande = false)
                is Case.Morceau -> vignette(case.morceau)
            }
        }
    }
}

/** Les archivés sont dans une zone un ton plus sombre, de leur titre jusqu'en bas de l'écran. */
@Composable
private fun Modifier.zoneArchives(etat: LazyGridState, cases: List<Case>): Modifier {
    val n = LocalNuancier.current
    val debut = remember(cases) { cases.indexOfFirst { it is Case.Archives } }
    if (debut < 0) return this
    // Lu au moment de dessiner : faire défiler ne recompose rien.
    return drawBehind {
        val vues = etat.layoutInfo
        val titre = vues.visibleItemsInfo.firstOrNull { it.index == debut }
        val haut = when {
            titre != null -> (titre.offset.y - vues.viewportStartOffset).toFloat()
            (vues.visibleItemsInfo.firstOrNull()?.index ?: 0) > debut -> 0f
            else -> return@drawBehind
        }.coerceAtLeast(0f)
        drawRect(n.fondDiscret, Offset(0f, haut), Size(size.width, size.height - haut))
        drawRect(n.bordFort, Offset(0f, haut), Size(size.width, n.bordure.toPx()))
    }
}

// --- Liseuse : des pages, des lignes toutes de la même hauteur ---

@Composable
private fun PagesLignes(cases: List<Case>, filtre: String, hauteur: Dp, colonnes: Int, modifier: Modifier, ligne: @Composable (MorceauFormation) -> Unit) {
    val n = LocalNuancier.current
    val decouper = remember(cases, hauteur, colonnes, n.bordure) {
        { place: Dp -> rangerEnColonnes(cases, (place / (hauteur + n.bordure)).toInt(), colonnes) { it is Case.Archives } }
    }
    PagesLiseuse(filtre, decouper, modifier.testTag("repertoire")) { page ->
        Row(Modifier.fillMaxSize()) {
            for (c in 0 until colonnes) {
                if (c > 0) VerticalDivider(Modifier.fillMaxHeight(), thickness = n.bordure, color = n.ligne)
                Column(Modifier.weight(1f)) {
                    for (case in page.getOrNull(c).orEmpty()) {
                        when (case) {
                            null -> Box(Modifier.height(hauteur))
                            Case.AucunEnCours -> Box(Modifier.height(hauteur).padding(horizontal = 12.dp), contentAlignment = Alignment.CenterStart) { AucunEnCours(filtre) }
                            is Case.Archives -> Box(Modifier.height(hauteur), contentAlignment = Alignment.Center) { SeparateurArchives(case.nombre, 12.dp) }
                            is Case.Morceau -> ligne(case.morceau)
                        }
                        HorizontalDivider(thickness = n.bordure, color = n.ligne)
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
        ({ place: Dp -> decouperEnPages(hauteurs, (place - HAUT_GRILLE).value, ::titre).map { rangs.slice(it) } })
    }
    PagesLiseuse(filtre, decouper, Modifier.testTag("repertoire")) { page ->
        Column(Modifier.fillMaxWidth().padding(start = mesures.marge, top = HAUT_GRILLE)) {
            for (rang in page) {
                val titre = Modifier.padding(end = mesures.marge, bottom = mesures.rang).height(hauteurTitre)
                when (val premiere = rang.first()) {
                    Case.AucunEnCours -> Box(titre, contentAlignment = Alignment.CenterStart) { AucunEnCours(filtre) }
                    is Case.Archives -> Box(titre, contentAlignment = Alignment.Center) { SeparateurArchives(premiere.nombre, 0.dp, filets = true) }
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

/**
 * « Archivés 4 … pour moi seulement » : le reste de la formation les voit toujours en cours. `bande` : son propre fond, dans
 * une liste (en vignettes, toute la zone est plus sombre) ; `filets` : faux dans une case qui a déjà les siens.
 */
@Composable
private fun SeparateurArchives(nombre: Int, marge: Dp, modifier: Modifier = Modifier, bande: Boolean = true, filets: Boolean = false) {
    val n = LocalNuancier.current
    val encre = MaterialTheme.colorScheme.onSurfaceVariant
    Column(modifier.fillMaxWidth().testTag("archives")) {
        if (filets) HorizontalDivider(thickness = n.bordure, color = n.ligne)
        Row(
            Modifier.fillMaxWidth().then(if (bande) Modifier.background(n.fondDiscret) else Modifier).heightIn(min = 44.dp).padding(horizontal = marge, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Icon(painterResource(R.drawable.bibliotheque_archiver), contentDescription = null, tint = encre, modifier = Modifier.size(20.dp))
            Text(
                stringResource(R.string.bibliotheque_archives), style = styleDetail(true), fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.semantics { heading() },
            )
            Text("$nombre", style = styleDetail(false), color = encre)
            Text(stringResource(R.string.bibliotheque_archives_explication), style = styleDetail(false), color = encre, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
        }
        if (filets) HorizontalDivider(thickness = n.bordure, color = n.ligne)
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
            PageFormation(formation, navigateur, Modifier.fillMaxSize(), retour = navigateur::retour)
        }
    }
}
