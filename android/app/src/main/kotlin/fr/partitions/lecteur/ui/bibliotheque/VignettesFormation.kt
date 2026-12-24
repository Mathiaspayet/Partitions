package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.Hyphens
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import kotlin.math.ceil

/** La marge des pages de la bibliothèque : le haut, les morceaux et les archivés s'alignent dessus. */
@Composable
internal fun margePage(largeur: Dp): Dp = if (largeur < LARGEUR_GRANDE) 16.dp else if (estEink) 20.dp else 28.dp

/**
 * Les mesures de la grille. Toutes les vignettes ont la même taille : les pages d'une liseuse sont remplies d'avance, et
 * l'œil suit des rangs droits. `largeur` et `page` : la page dessinée.
 */
@Immutable
internal data class MesuresVignettes(
    val colonnes: Int,
    val largeur: Dp,
    val page: Dp,
    /** Les boutons des autres parties, sous la page ; 0 si chaque morceau n'a qu'une partie. */
    val boutons: Dp,
    /** Le titre sur deux lignes, ou le titre et une ligne de détail. */
    val legende: Dp,
    val marge: Dp,
    /** Au-dessus du premier rang. */
    val haut: Dp,
    val gouttiere: Dp,
    val rang: Dp,
    /** De combien dépassent les feuilles derrière la page : il y a d'autres parties. */
    val pile: Dp,
    /** Le rond de l'étoile. */
    val favori: Dp,
    /** La plus petite largeur de « +n ». */
    val plus: Dp,
    val titre: TextStyle,
    val detail: TextStyle,
    val partie: TextStyle,
) {
    /** Ce qui sépare le haut de la page du haut de la légende. */
    val dessous: Dp get() = page + (if (boutons > 0.dp) ECART_BOUTONS + boutons else 0.dp) + ENTETE

    /** Une vignette entière, sans l'écart avec le rang suivant. */
    val hauteur: Dp get() = pile + dessous + legende
}

/** Entre la page et ses boutons, et entre deux boutons. */
private val ECART_BOUTONS = 6.dp
private val ENTRE_BOUTONS = 4.dp

/** Au-dessus du titre. */
private val ENTETE = 8.dp

/** « ⋮ », et la place que le titre lui laisse. */
private val TAILLE_POINTS = 18.dp
private val PLACE_POINTS = 21.dp

/** « Archivés » ou « Aucun morceau en cours », dans une page de liseuse : la même place, réservée d'avance. */
internal val hauteurTitreGrille: Dp
    @Composable get() = max(48.dp, hauteurTexte(styleDetail(true)) * 2 + 12.dp)

/** Le bouton d'une partie : au moins cette largeur, et de l'air autour de son nom. */
private val PARTIE_MINIMALE = 44.dp
private val AIR_PARTIE = 4.dp

/**
 * Autant de colonnes que l'écran en porte (trois sur un téléphone, deux si les morceaux ont plusieurs parties, jusqu'à
 * sept en grand). Si tout le répertoire tient à l'écran avec moins, moins de colonnes et des pages plus hautes : huit
 * morceaux remplissent l'écran au lieu d'en occuper le haut. Compté sur tout le répertoire, pas sur ce que la recherche
 * garde : la grille ne change pas de forme à chaque lettre.
 */
@Composable
internal fun mesuresVignettes(largeur: Dp, hauteur: Dp, enCours: Int, archives: Int, plusieurs: Boolean): MesuresVignettes {
    val echelle = LocalDensity.current.fontScale.coerceAtLeast(1f)
    val eink = estEink
    val grand = largeur >= LARGEUR_GRANDE && !eink
    val marge = margePage(largeur)
    fun gouttiere(c: Int) = when {
        grand -> if (c > 5) 16.dp else 24.dp
        plusieurs -> 14.dp
        else -> 12.dp
    }
    fun colonnes(minimum: Dp, bornes: IntRange): Int = (largeur - marge * 2).let { place ->
        (bornes.last downTo bornes.first).firstOrNull { c -> (place - gouttiere(c) * (c - 1)) / c >= minimum * echelle } ?: bornes.first
    }
    val dense = when {
        eink -> if (plusieurs) colonnes(190.dp, 2..5) else colonnes(140.dp, 2..5)
        !grand -> if (plusieurs) 2 else colonnes(100.dp, 2..3)
        plusieurs -> maxOf(colonnes(190.dp, 2..5), colonnes(160.dp, 2..3))
        else -> colonnes(120.dp, 3..7)
    }
    val moins = when {
        largeur < LARGEUR_GRANDE -> 2
        eink || plusieurs -> 3
        else -> 4
    }.coerceAtMost(dense)

    // Les deux tailles possibles, mesurées d'avance : une vignette large porte un titre plus grand.
    val titre = MaterialTheme.typography.titleSmall
    val detail = MaterialTheme.typography.bodySmall
    val petites = stylesVignette(titre.taille(if (eink) 15.5 else if (grand) 15.0 else 14.5, if (eink) 20 else if (grand) 19 else 18), detail.taille(if (eink) 14.0 else if (grand) 13.5 else 13.0, if (eink) 19 else if (grand) 18 else 17), if (grand || eink) 13.5 else 12.5)
    val grandes = if (eink) petites else stylesVignette(titre.taille(if (grand) 16.0 else 15.5, if (grand) 21 else 19), detail.taille(if (grand) 14.5 else 13.5, if (grand) 20 else 18), if (grand) 14.0 else 12.5)

    fun mesures(c: Int): MesuresVignettes {
        val l = (largeur - marge * 2 - gouttiere(c) * (c - 1)) / c
        val large = if (grand) l >= 200.dp else c == 2
        val s = if (large) grandes else petites
        val page = when {
            eink -> l * if (plusieurs) 0.4f else 0.44f // agrandie ensuite, pour remplir la page
            grand -> l * if (c > 5) 0.64f else 0.66f
            plusieurs -> max(l * 0.373f, 62.dp)
            else -> l * if (c > 2) 0.795f else 0.6f
        }
        return MesuresVignettes(
            c, l, page, boutons = if (plusieurs) max(if (eink || (grand && large)) 40.dp else 32.dp, s.boutons) else 0.dp, s.legende, marge,
            haut = if (grand) (if (plusieurs) 16.dp else 14.dp) else if (eink) 12.dp else if (plusieurs) 14.dp else 16.dp,
            gouttiere(c), rang = if (eink) 13.dp else if (grand) 20.dp else if (plusieurs) 8.dp else 14.dp,
            pile = if (!plusieurs) 0.dp else if (grand && large) 8.dp else 6.dp,
            favori = if (grand && large) 26.dp else if (eink) 24.dp else 20.dp, plus = (if (grand && large) 48.dp else if (eink) 36.dp else 28.dp) * echelle, s.titre, s.detail, s.partie,
        )
    }

    fun rangs(c: Int) = (ceil(enCours / c.toFloat()) + ceil(archives / c.toFloat())).coerceAtLeast(1f)
    /** Les mêmes, avec des pages aussi hautes que `place` le permet pour ce nombre de rangs ; null s'ils n'y tiennent pas. */
    fun agrandir(m: MesuresVignettes, rangs: Float, place: Dp): MesuresVignettes? {
        val possible = (place - m.haut) / rangs - m.rang - (m.hauteur - m.page) - 0.5.dp
        return if (possible >= m.page) m.copy(page = min(possible, m.largeur * 0.95f)) else null
    }
    // « Archivés », et « Aucun morceau en cours » au-dessus si tous le sont.
    val titres = if (archives == 0) 0 else if (enCours == 0) 2 else 1
    val hauteurTitres = hauteurTitreGrille
    for (c in moins..dense) mesures(c).let { m -> agrandir(m, rangs(c), hauteur - (hauteurTitres + m.rang) * titres)?.let { return it } }
    val m = mesures(dense)
    if (!eink) return m
    // Une page de liseuse montre des rangs entiers : la hauteur qui reste va aux pages, pas à une bande vide.
    val placePage = hauteur - hauteurBoutonsPage
    val parPage = ((placePage - m.haut) / (m.hauteur + m.rang)).toInt().coerceAtLeast(1)
    return agrandir(m, parPage.toFloat(), placePage) ?: m
}

private fun TextStyle.taille(lettre: Double, interligne: Int) = copy(fontSize = lettre.sp, lineHeight = interligne.sp)

private class StylesVignette(val titre: TextStyle, val detail: TextStyle, val partie: TextStyle, val legende: Dp, val boutons: Dp)

@Composable
private fun stylesVignette(titre: TextStyle, detail: TextStyle, bouton: Double): StylesVignette {
    val partie = MaterialTheme.typography.labelLarge.taille(bouton, 18)
    return StylesVignette(titre, detail, partie, hauteurTexte(titre) + max(hauteurTexte(titre), hauteurTexte(detail)), hauteurTexte(partie) + 12.dp)
}

/** Ce que la vignette montre à la place de la page. */
private enum class EtatVignette { PAGE, TACET, SANS }

/**
 * Un morceau en vignette : le haut de sa page, jamais entamé, et son titre. Toucher ouvre ma partie, comme sur une ligne ;
 * « ⋮ », au bout du titre, ou un appui long ouvrent la feuille du morceau. Les autres parties ont chacune leur bouton sous la
 * page. La case comprend l'écart avec sa voisine et le rang suivant : « ⋮ » s'y étend jusqu'à 48 dp.
 */
@Composable
internal fun VignetteMorceau(
    morceau: MorceauFormation,
    plusieurs: Boolean,
    jyJoue: Boolean,
    mesures: MesuresVignettes,
    mesureur: TextMeasurer,
    // Sans effet : la feuille du morceau n'a plus de légende. À retirer avec son dernier appelant (`Accueil.kt`).
    @Suppress("UNUSED_PARAMETER") legende: String?,
    actions: ActionsMorceau,
    surOuvrir: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val o = morceau.oeuvre
    var ouverte by rememberSaveable { mutableStateOf(false) }
    val ouvrirFeuille = { ouverte = true }
    val etat = when {
        o.maPartie == MaPartie.Tacet -> EtatVignette.TACET
        o.maPartie == MaPartie.Aucune && jyJoue -> EtatVignette.SANS
        else -> EtatVignette.PAGE
    }
    val autres = remember(morceau) { autresParties(morceau) }
    val aCopier = stringResource(R.string.bibliotheque_a_copier).takeIf { etat == EtatVignette.PAGE && morceau.attendue }
    val source = remember { MutableInteractionSource() }
    // Rien à mettre dessous (pas de partie, ou rien de copié) : la page prend la place des boutons, les titres restent alignés.
    val page = if (autres.isEmpty()) mesures.dessous - ENTETE else mesures.page
    Box(modifier.width(mesures.largeur + mesures.gouttiere).height(mesures.hauteur + mesures.rang).testTag("morceau:${o.uuid}")) {
        Column(
            Modifier.width(mesures.largeur).height(mesures.hauteur)
                // Pas de `clip` : il couperait l'ombre de la page. C'est elle qui répond au toucher.
                .combinedClickable(source, indication = null, onLongClickLabel = stringResource(R.string.bibliotheque_actions), onLongClick = ouvrirFeuille, onClick = surOuvrir)
                .testTag("oeuvre:${o.uuid}")
                // Le nuage et un titre sur deux lignes laissent l'attente sans texte : elle reste dite.
                .then(if (aCopier != null) Modifier.semantics { stateDescription = aCopier } else Modifier),
        ) {
            Box(Modifier.fillMaxWidth().height(mesures.pile + page)) {
                if (mesures.pile > 0.dp && etat == EtatVignette.PAGE && autres.isNotEmpty()) FeuillesDerriere(mesures.pile)
                Page(morceau, etat, mesures, source, Modifier.padding(top = mesures.pile).fillMaxSize())
            }
            Spacer(Modifier.height(mesures.dessous - page))
            Legende(o.titre, detailVignette(morceau, etat, plusieurs, aCopier), mesures, mesureur, morceau.enRetrait)
        }
        if (mesures.boutons > 0.dp && autres.isNotEmpty()) {
            BoutonsAutresParties(morceau, autres, mesures, mesureur, actions.surPartie, ouvrirFeuille, Modifier.offset(y = mesures.pile + mesures.page + ECART_BOUTONS))
        }
        Points(morceau, mesures, ouvrirFeuille, Modifier.offset(y = mesures.pile + mesures.dessous - ENTETE / 2)) {
            if (ouverte) FeuilleMorceau(deFeuille(morceau), actions) { ouverte = false }
        }
    }
}

/** Deux feuilles qui dépassent derrière la page : ce morceau a d'autres parties. Seul leur haut se voit. */
@Composable
private fun FeuillesDerriere(pile: Dp) {
    val n = LocalNuancier.current
    val trait = if (estEink) n.bordure else 0.75.dp
    val rayon = LocalFormes.current.page
    Box(
        Modifier.fillMaxSize().drawBehind {
            fun feuille(cote: Dp, haut: Dp, couleur: Color) {
                val coin = Offset(cote.toPx() + trait.toPx() / 2, haut.toPx() + trait.toPx() / 2)
                val taille = Size(size.width - coin.x * 2, 24.dp.toPx())
                val arrondi = CornerRadius(rayon.topStart.toPx(taille, this))
                drawRoundRect(couleur, coin, taille, arrondi)
                drawRoundRect(n.bordPage, coin, taille, arrondi, Stroke(trait.toPx()))
            }
            // La vraie page couvre le bas des deux feuilles, sauf ses coins arrondis.
            clipRect(bottom = pile.toPx() + 4.dp.toPx()) {
                feuille(pile * 1.75f, 0.dp, n.feuilleLointaine)
                feuille(pile * 0.85f, pile / 2, n.feuilleProche)
            }
        },
    )
}

@Composable
private fun Page(morceau: MorceauFormation, etat: EtatVignette, mesures: MesuresVignettes, source: MutableInteractionSource, modifier: Modifier) {
    val n = LocalNuancier.current
    val formes = LocalFormes.current
    val schema = MaterialTheme.colorScheme
    Box(
        modifier.then(if (etat == EtatVignette.SANS) Modifier.clip(formes.page).pointilles(n.bordFort, n.bordure, formes.page) else Modifier.feuille())
            .indication(source, LocalIndication.current),
        contentAlignment = Alignment.Center,
    ) {
        when (etat) {
            EtatVignette.PAGE -> {
                ImageTitre(morceau.vitrine, mesures.largeur, Modifier.matchParentSize(), pale = morceau.enRetrait || morceau.attendue)
                // Sur un rond de papier : la page dessous, elle, n'est pas pâlie sur une liseuse.
                if (morceau.attendue) Box(Modifier.background(n.page, formes.puce).padding(6.dp)) { Nuage(24.dp) }
            }
            EtatVignette.TACET -> Text(
                stringResource(R.string.bibliotheque_tacet_page).uppercase(), style = mesures.titre.copy(letterSpacing = 0.14.em), color = schema.onSurfaceVariant, maxLines = 1,
            )
            EtatVignette.SANS -> Text(
                stringResource(R.string.bibliotheque_pas_de_partie), style = mesures.detail, color = n.attention, fontWeight = Graisses.CHOIX, textAlign = TextAlign.Center,
                maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 8.dp),
            )
        }
        if (morceau.oeuvre.favori) {
            Box(
                Modifier.align(Alignment.TopEnd).padding(5.dp).size(mesures.favori).background(n.feuilleProche, formes.puce)
                    .border(if (estEink) n.bordure else 0.75.dp, if (estEink) n.cadre else n.bordPage, formes.puce),
                contentAlignment = Alignment.Center,
            ) { EtoileFavori(taille = mesures.favori * 0.65f) }
        }
    }
}

/** « **Alto 1** · Maurice Ravel » ; ce qui manque avant le compositeur, qui peut être coupé. */
@Composable
private fun detailVignette(morceau: MorceauFormation, etat: EtatVignette, nommerMaPartie: Boolean, aCopier: String?): AnnotatedString {
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = Graisses.FORT)
    val nePasJouer = stringResource(R.string.bibliotheque_tacet_court)
    return buildAnnotatedString {
        fun suite(texte: String) = if (length > 0) append(aere(" · $texte")) else append(texte)
        if (etat == EtatVignette.TACET) return@buildAnnotatedString append(nePasJouer)
        if (nommerMaPartie) morceau.parties.firstOrNull { it.mienne }?.let { withStyle(fort) { append(it.libelle) } }
        if (aCopier != null) suite(if (length > 0) aCopier else aCopier.replaceFirstChar(Char::uppercaseChar))
        if (morceau.oeuvre.compositeur.isNotBlank()) suite(morceau.oeuvre.compositeur)
    }
}

/** Jusqu'où réduire un titre plutôt que d'en couper un mot : en dessous, il jurerait avec ses voisins. */
private const val TITRE_REDUIT = 0.9f

/** Le titre, deux lignes au plus, puis une ligne de détail s'il reste sa place : toutes les vignettes ont la même hauteur. */
@Composable
private fun Legende(titre: String, detail: AnnotatedString, mesures: MesuresVignettes, mesureur: TextMeasurer, discret: Boolean) {
    val schema = MaterialTheme.colorScheme
    val placeTitre = with(LocalDensity.current) { (mesures.largeur - PLACE_POINTS).roundToPx() }
    // Un mot à peine trop large : le titre entier un peu plus petit. Bien trop large : le mot est coupé, avec son trait d'union.
    val style = remember(titre, mesures, placeTitre) {
        val mot = titre.split(' ').maxByOrNull { it.length }.orEmpty()
        val voulue = if (mot.length > 7) mesureur.measure(mot, mesures.titre, maxLines = 1).size.width else 0
        val part = placeTitre / voulue.coerceAtLeast(1).toFloat()
        when {
            part >= 1f -> mesures.titre
            part >= TITRE_REDUIT -> mesures.titre.copy(fontSize = mesures.titre.fontSize * (part * 0.99f))
            else -> mesures.titre.copy(hyphens = Hyphens.Auto)
        }
    }
    Layout(
        content = {
            Text(
                titreAllege(titre), style = style,
                color = if (discret) schema.onSurfaceVariant else schema.onSurface, fontWeight = if (discret) Graisses.CHOIX else null,
                maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
            Text(detail, style = mesures.detail, color = schema.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        },
        modifier = Modifier.fillMaxWidth().height(mesures.legende),
    ) { (texteTitre, texteDetail), place ->
        val haut = texteTitre.measure(place.copy(minWidth = 0, minHeight = 0, maxWidth = placeTitre.coerceAtLeast(0)))
        val reste = place.maxHeight - haut.height
        val bas = texteDetail.measure(place.copy(minWidth = 0, minHeight = 0, maxHeight = Constraints.Infinity))
        layout(place.maxWidth, place.maxHeight) {
            haut.place(0, 0)
            if (bas.height <= reste) bas.place(0, haut.height)
        }
    }
}

/** « ⋮ » au bout de la première ligne du titre ; sa zone tactile, elle, va jusqu'à la vignette voisine. */
@Composable
private fun Points(morceau: MorceauFormation, mesures: MesuresVignettes, surClic: () -> Unit, modifier: Modifier, feuille: @Composable () -> Unit) {
    val cible = LocalMinimumInteractiveComponentSize.current
    val debord = min(mesures.gouttiere, 12.dp)
    val ligne = hauteurTexte(mesures.titre)
    val description = stringResource(R.string.bibliotheque_actions_titre, morceau.oeuvre.titre)
    Box(
        modifier.offset(x = mesures.largeur + debord - cible).size(cible)
            .clickable(role = Role.Button, onClick = surClic).testTag("actions:${morceau.oeuvre.uuid}").semantics { contentDescription = description }
            .padding(top = ENTETE / 2 + max((ligne - TAILLE_POINTS) / 2, 0.dp), end = debord),
        contentAlignment = Alignment.TopEnd,
    ) {
        // Le dessin a de l'air à droite : décalé d'autant, ses points finissent au bord de la page.
        Icon(painterResource(R.drawable.bibliotheque_points), contentDescription = null, tint = LocalNuancier.current.discret, modifier = Modifier.size(TAILLE_POINTS))
        feuille()
    }
}

/**
 * Les autres parties, chacune son bouton sous la page : toutes celles qui tiennent entières, « +2 » pour le reste (dans la
 * feuille du morceau). Dessinés sur 32 dp, touchés sur 48 : la zone tactile monte sur le bas de la page.
 */
@Composable
private fun BoutonsAutresParties(
    morceau: MorceauFormation, autres: List<PartieBouton>, mesures: MesuresVignettes, mesureur: TextMeasurer, surPartie: (String) -> Unit, surPlus: () -> Unit, modifier: Modifier,
) {
    val conteneur = LocalConteneur.current
    val densite = LocalDensity.current
    val n = LocalNuancier.current
    val simples = remember(morceau) { ColonnesInstruments.simples(morceau) }
    // Les largeurs dessinées, et combien sont des parties : la dernière est celle de « +n » s'il en manque.
    val (largeurs, visibles) = remember(morceau, mesures, densite) {
        val voulues = simples.map { p ->
            val texte = with(densite) { mesureur.measure(p.libelle, mesures.partie, maxLines = 1).size.width.toDp() } + AIR_PARTIE * 2 + 1.dp
            max(PARTIE_MINIMALE, texte + if (p.presente) 0.dp else TAILLE_NUAGE + 3.dp)
        }
        // L'écart qui suit chaque bouton est compté avec lui ; il n'y en a pas après le dernier.
        val visibles = combienTiennent(voulues.map { it + ENTRE_BOUTONS }, autres.size, mesures.plus + ENTRE_BOUTONS, mesures.largeur + ENTRE_BOUTONS)
        val boutons = voulues.take(visibles) + if (autres.size > visibles) listOf(mesures.plus) else emptyList()
        val libre = mesures.largeur - boutons.fold(0.dp, Dp::plus) - ENTRE_BOUTONS * (boutons.size - 1)
        (if (visibles == 0) listOf(mesures.largeur) else boutons.mapIndexed { i, l -> if (i < visibles) l + libre / visibles else l }) to visibles
    }
    val cible = max(LocalMinimumInteractiveComponentSize.current, mesures.boutons)
    val zone = modifier.offset(y = mesures.boutons + ENTETE / 2 - cible).height(cible)
    var x = 0.dp
    Box(Modifier) {
        for ((i, l) in largeurs.withIndex()) {
            val debut = x
            x += l + ENTRE_BOUTONS
            if (i < visibles) {
                val p = simples[i]
                BoutonBas(
                    mesures, dessin = l, avant = 0.dp, description = if (p.presente) null else stringResource(R.string.bibliotheque_partie_absente, p.libelle), absente = !p.presente,
                    surClic = { if (p.presente) surPartie(p.uuid) else direAbsente(conteneur, p.libelle) },
                    modifier = zone.offset(x = debut).width(l + ENTRE_BOUTONS).testTag("bouton-partie:${p.uuid}"),
                ) {
                    if (!p.presente) Nuage(TAILLE_NUAGE)
                    Text(p.libelle, style = mesures.partie, color = if (p.presente) n.surPartie else MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                }
            } else {
                val reste = autres.size - visibles
                // Petit : sa zone tactile prend l'écart avant lui et la gouttière.
                val large = max(cible, l + mesures.gouttiere)
                // Jamais négatif : à 130 %, l'arrondi des dp donnait -0,000001 et l'écran tombait.
                val avant = max(large - l - mesures.gouttiere, 0.dp)
                BoutonBas(
                    mesures, dessin = l, avant = avant, description = pluralStringResource(R.plurals.bibliotheque_autres_parties, reste, reste), absente = false, surClic = surPlus,
                    modifier = zone.offset(x = debut - avant).width(large).testTag("plus:${morceau.oeuvre.uuid}"),
                ) { Text(stringResource(R.string.bibliotheque_plus, reste), style = mesures.partie, color = n.surPartie, maxLines = 1) }
            }
        }
    }
}

@Composable
private fun BoutonBas(
    mesures: MesuresVignettes, dessin: Dp, avant: Dp, description: String?, absente: Boolean, surClic: () -> Unit, modifier: Modifier, contenu: @Composable () -> Unit,
) {
    val source = remember { MutableInteractionSource() }
    Box(
        modifier.clickable(source, indication = null, role = Role.Button, onClick = surClic)
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier)
            .padding(start = avant, bottom = ENTETE / 2),
        contentAlignment = Alignment.BottomStart,
    ) {
        Row(
            Modifier.width(dessin).height(mesures.boutons).fondPartie(absente).indication(source, LocalIndication.current),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterHorizontally),
        ) { contenu() }
    }
}
