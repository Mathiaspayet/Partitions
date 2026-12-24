package fr.partitions.lecteur.aide

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onPlaced
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.ScrollAxisRange
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.verticalScrollAxisRange
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonsPages
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.ENTRE_GROUPES
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.largeurCartes
import fr.partitions.lecteur.ui.composants.margeBasse
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Résultat d'une lecture des assets : `null` tant qu'elle n'est pas finie. */
private class Lu<T>(val valeur: T)

/**
 * L'aide intégrée (§12.1) : la liste des sujets, lus dans les fichiers Markdown du dossier
 * `assets/aide` (copiés depuis `aide/` du dépôt à la construction). Tout se lit sans réseau.
 */
@Composable
fun EcranAide(navigateur: Navigateur) {
    val titre = stringResource(R.string.aide_titre)
    val contexte = LocalContext.current
    val source = remember(contexte) { SourceAide(contexte.assets) }
    val sujets by produceState<Lu<List<SujetAide>>?>(null, source) { value = Lu(withContext(Dispatchers.IO) { source.sujets() }) }
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        val liste = sujets?.valeur
        when {
            liste == null -> Chargement()
            liste.isEmpty() -> EcranVide(
                titre = "L'aide est absente",
                message = "Cette version de l'appli ne contient pas les pages d'aide. Elles sont aussi sur le site du NAS, rubrique Aide.",
            )
            // Une carte pour tous les sujets. Sur liseuse, une carte par écran, sans défilement.
            else -> ListeAdaptee(
                if (estEink) liste.chunked(SUJETS_PAR_ECRAN) else listOf(liste), cle = { it.first().sujet }, parPage = 1, separateurs = false,
                remplissage = PaddingValues(top = 4.dp, bottom = 24.dp),
            ) { groupe ->
                CartePage(Modifier.widthIn(max = largeurCartes)) {
                    for (s in groupe) Rangee(s.titre) { navigateur.aller(RouteSujetAide(s.sujet)) }
                }
            }
        }
    }
}

/** Une carte de sujets tient sur l'écran d'une liseuse. */
private const val SUJETS_PAR_ECRAN = 8

/** Un sujet d'aide (`route.sujet` = nom du fichier sans « .md »). Les liens vers un autre sujet l'ouvrent. */
@Composable
fun EcranSujetAide(route: RouteSujetAide, navigateur: Navigateur) {
    val aide = stringResource(R.string.aide_titre)
    val contexte = LocalContext.current
    val source = remember(contexte) { SourceAide(contexte.assets) }
    val page by produceState<Lu<PageAide?>?>(null, source, route.sujet) { value = Lu(withContext(Dispatchers.IO) { source.page(route.sujet) }) }
    val p = page?.valeur
    EcranAvecBarre(
        titre = p?.titre ?: aide,
        sousTitre = if (p != null) aide else null,
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:$aide"),
    ) {
        when {
            page == null -> Chargement()
            p == null -> EcranVide(
                titre = "Page d'aide introuvable",
                message = "Cette page n'existe pas dans cette version de l'appli.",
                action = "Voir tous les sujets",
                surAction = { navigateur.aller(RouteAide) },
            )
            else -> PageDefilee { ContenuPage(p, navigateur) }
        }
    }
}

/** Le contenu d'une page d'aide, bloc par bloc. */
@Composable
fun ContenuPage(page: PageAide, navigateur: Navigateur) {
    val ouvrir: (String) -> Unit = { navigateur.aller(RouteSujetAide(it)) }
    Column(
        Modifier.widthIn(max = largeurCartes).fillMaxWidth().padding(top = 4.dp, bottom = 24.dp).margeBasse(),
        verticalArrangement = Arrangement.spacedBy(ENTRE_GROUPES),
    ) {
        CartePage { Texte(page, ouvrir) }
        BoutonSecondaire("Tous les sujets d'aide", { navigateur.aller(RouteAide) }, Modifier.padding(horizontal = margeCartes).entier())
    }
}

@Composable
private fun Texte(page: PageAide, ouvrir: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        for (bloc in page.blocs) {
            when (bloc) {
                is BlocAide.Titre -> TexteAide(
                    texteMisEnForme(bloc.texte, ouvrir),
                    style = when (bloc.niveau) {
                        2 -> MaterialTheme.typography.titleLarge
                        3 -> MaterialTheme.typography.titleMedium
                        else -> MaterialTheme.typography.titleSmall
                    },
                    modifier = Modifier.padding(top = if (bloc === page.blocs.first()) 0.dp else if (bloc.niveau == 2) 14.dp else 8.dp).semantics { heading() },
                )
                is BlocAide.Paragraphe -> TexteAide(texteMisEnForme(bloc.texte, ouvrir), style = MaterialTheme.typography.bodyLarge)
                is BlocAide.Liste -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    bloc.elements.forEachIndexed { i, element ->
                        Row {
                            Text(
                                if (bloc.numerotee) "${i + 1}." else "•",
                                style = MaterialTheme.typography.bodyLarge.chiffres,
                                textAlign = TextAlign.End,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.widthIn(min = 26.dp).padding(end = 9.dp),
                            )
                            TexteAide(texteMisEnForme(element, ouvrir), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
                        }
                    }
                }
                is BlocAide.Encadre -> Box(
                    Modifier
                        .fillMaxWidth()
                        .background(LocalNuancier.current.doux, LocalFormes.current.bouton)
                        // Sur liseuse le fond est blanc : un cadre gris, ce n'est pas un bouton.
                        .then(if (estEink) Modifier.border(LocalNuancier.current.bordure, LocalNuancier.current.ligne, LocalFormes.current.bouton) else Modifier)
                        .padding(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    TexteAide(texteMisEnForme(bloc.texte, ouvrir), style = MaterialTheme.typography.bodyLarge)
                }
            }
        }
    }
}

/** Gras, italique, code, et liens vers un autre sujet (soulignés, dans la couleur d'accent). */
@Composable
fun texteMisEnForme(segments: List<Segment>, ouvrir: (String) -> Unit): AnnotatedString {
    val lien = TextLinkStyles(SpanStyle(color = MaterialTheme.colorScheme.primary, textDecoration = TextDecoration.Underline, fontWeight = Graisses.CHOIX))
    val fondCode = LocalNuancier.current.doux
    return buildAnnotatedString {
        for (s in segments) {
            val style = SpanStyle(
                fontWeight = if (s.gras) Graisses.FORT else null,
                fontStyle = if (s.italique) FontStyle.Italic else null,
                fontFamily = if (s.code) FontFamily.Monospace else null,
                background = if (s.code) fondCode else Color.Unspecified,
            )
            val sujet = s.sujet
            if (sujet != null) {
                withLink(LinkAnnotation.Clickable(sujet, lien) { ouvrir(sujet) }) { withStyle(style) { append(s.texte) } }
            } else {
                withStyle(style) { append(s.texte) }
            }
        }
    }
}

/**
 * Une page qui défile sur tablette classique. Sur liseuse, pas de défilement lancé (illisible en
 * e-ink) : des boutons « Précédente » / « Suivante » sautent d'un écran à l'autre, sans animation, et
 * l'écran s'arrête entre deux lignes.
 */
@Composable
internal fun PageDefilee(contenu: @Composable () -> Unit) {
    if (!estEink) {
        Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopStart) { contenu() }
        return
    }
    val lignes = remember { LignesAide() }
    var page by rememberSaveable { mutableIntStateOf(0) }
    var vue by remember { mutableIntStateOf(0) }
    var total by remember { mutableIntStateOf(0) }
    val ecrans = lignes.ecrans(vue, total)
    val ici = page.coerceAtMost(ecrans.lastIndex)
    val ecran = ecrans[ici]
    Column(Modifier.fillMaxSize()) {
        Box(
            Modifier.weight(1f).fillMaxWidth().clipToBounds().onSizeChanged { vue = it.height }
                .semantics { verticalScrollAxisRange = ScrollAxisRange({ ecran.first.toFloat() }, { ecrans.last().first.toFloat() }) }
                .drawWithContent { clipRect(bottom = (ecran.last - ecran.first).toFloat()) { this@drawWithContent.drawContent() } },
        ) {
            Box(
                Modifier.fillMaxWidth().wrapContentHeight(Alignment.Top, unbounded = true).offset { IntOffset(0, -ecran.first) }
                    .onSizeChanged { total = it.height }.onPlaced { lignes.page = it },
            ) { CompositionLocalProvider(LocalLignesAide provides lignes, contenu) }
        }
        if (ecrans.size > 1) BoutonsPages(ici, ecrans.size) { page = it }
    }
}

private val LocalLignesAide = compositionLocalOf<LignesAide?> { null }

/** Où sont, sur liseuse, les lignes d'une page d'aide : un écran n'en coupe aucune. */
private class LignesAide {
    /** La page entière : les lignes sont mesurées depuis son haut. */
    var page: LayoutCoordinates? = null
    private val lignes = mutableStateMapOf<Any, List<IntRange>>()

    fun noter(cle: Any, place: LayoutCoordinates, texte: TextLayoutResult?) {
        val haut = page?.localPositionOf(place, Offset.Zero)?.y ?: return
        val ici = if (texte == null) listOf(haut.roundToInt()..(haut + place.size.height).roundToInt())
        else List(texte.lineCount) { (haut + texte.getLineTop(it)).roundToInt()..(haut + texte.getLineBottom(it)).roundToInt() }
        if (lignes[cle] != ici) lignes[cle] = ici
    }

    /** Ce que montre chaque écran, haut de `vue`. La dernière ligne d'un écran revient en haut du suivant : on ne perd pas le fil. */
    fun ecrans(vue: Int, total: Int): List<IntRange> {
        val toutes = lignes.values.flatten().sortedBy { it.first }
        val ecrans = mutableListOf<IntRange>()
        var debut = 0
        while (vue > 0 && debut + vue < total) {
            val coupee = toutes.indexOfFirst { it.last > debut + vue }
            val fin = toutes.getOrNull(coupee)?.first?.takeIf { it > debut } ?: (debut + vue)
            ecrans += debut..fin
            debut = toutes.getOrNull(coupee - 1)?.first?.takeIf { it > debut } ?: fin
        }
        return ecrans.apply { add(debut..maxOf(total, debut + vue)) }
    }
}

/** Ne sera pas coupé par le bas d'un écran de liseuse : chaque ligne du texte mesuré, ou tout l'élément. */
@Composable
private fun Modifier.entier(texte: () -> TextLayoutResult? = { null }): Modifier {
    val lignes = LocalLignesAide.current ?: return this
    val cle = remember { Any() }
    return onPlaced { lignes.noter(cle, it, texte()) }
}

@Composable
private fun TexteAide(texte: AnnotatedString, style: TextStyle, modifier: Modifier = Modifier) {
    val mesure = remember { arrayOfNulls<TextLayoutResult>(1) }
    Text(texte, style = style, onTextLayout = { mesure[0] = it }, modifier = modifier.entier { mesure[0] })
}
