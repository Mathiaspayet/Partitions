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
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CornerBasedShape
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.Hyphens
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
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
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.ceil

/**
 * Les mesures de la grille. Toutes les vignettes ont la même taille : les pages d'une liseuse sont remplies d'avance, et
 * l'œil suit des rangs droits. `largeur` et `page` : la page dessinée, barre des parties comprise.
 */
@Immutable
internal data class MesuresVignettes(
    val colonnes: Int,
    val largeur: Dp,
    val page: Dp,
    /** La barre des autres parties, au pied de la page ; 0 si chaque morceau n'a qu'une partie. */
    val barre: Dp,
    /** Le titre sur deux lignes, ou le titre et une ligne de détail. */
    val legende: Dp,
    val marge: Dp,
    val gouttiere: Dp,
    val rang: Dp,
    val titre: TextStyle,
    val detail: TextStyle,
    val partie: TextStyle,
) {
    /** Les feuilles qui dépassent derrière la page : il y a d'autres parties. */
    val pile: Dp get() = if (barre > 0.dp) PILE else 0.dp

    /** Une vignette entière, sans l'écart avec le rang suivant. */
    val hauteur: Dp get() = pile + page + ENTETE + legende
}

private val PILE = 6.dp

/** Entre la page et son titre. */
private val ENTETE = 6.dp

/** Ce que « ⋮ » prend au bout du titre. */
private val PLACE_POINTS = 22.dp
private val TAILLE_POINTS = 20.dp

/** Au-dessus du premier rang. */
internal val HAUT_GRILLE = 8.dp

/** « Archivés » ou « Aucun morceau en cours », dans une page de liseuse : la même place, réservée d'avance. */
internal val hauteurTitreGrille: Dp
    @Composable get() = max(48.dp, hauteurTexte(styleDetail(true)) * 2 + 12.dp)

/** Le bouton d'une partie, dans la barre : au moins cette largeur. */
private val PARTIE_MINIMALE = 44.dp
private val PLUS_MINIMAL = 32.dp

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
    val grand = largeur >= 600.dp
    val marge = if (grand && !eink) 24.dp else 12.dp
    fun gouttiere(c: Int) = when {
        eink -> 12.dp
        !grand -> if (c > 2) 8.dp else 12.dp
        c > 5 -> 16.dp
        else -> 18.dp
    }
    fun colonnes(minimum: Dp, bornes: IntRange): Int = (largeur - marge * 2).let { place ->
        (bornes.last downTo bornes.first).firstOrNull { c -> (place - gouttiere(c) * (c - 1)) / c >= minimum * echelle } ?: bornes.first
    }
    val dense = when {
        !grand && !eink -> if (plusieurs) 2 else colonnes(105.dp, 2..3)
        eink -> if (plusieurs) colonnes(190.dp, 2..5) else colonnes(140.dp, 2..5)
        plusieurs -> maxOf(colonnes(190.dp, 2..5), colonnes(160.dp, 2..3))
        else -> colonnes(120.dp, 3..7)
    }
    val moins = when {
        !grand -> 2
        eink || plusieurs -> 3
        else -> 4
    }.coerceAtMost(dense)

    // Les deux tailles possibles, mesurées d'avance : une vignette large porte un titre plus grand.
    val petites = stylesVignette(if (eink || grand) 15.sp to 20.sp else 14.5.sp to 18.sp, grand || eink)
    val grandes = stylesVignette(if (eink) 15.sp to 20.sp else if (grand) 16.sp to 22.sp else 15.5.sp to 20.sp, grand || eink)
    val barre = if (plusieurs) max(if (grand || eink) 38.dp else 36.dp, hauteurTexte(petites.partie) + 14.dp) else 0.dp

    fun mesures(c: Int): MesuresVignettes {
        val l = (largeur - marge * 2 - gouttiere(c) * (c - 1)) / c
        val s = if (if (grand) l >= 200.dp else c == 2) grandes else petites
        val page = when {
            !grand && !eink -> if (plusieurs) l * 0.35f + barre else l * if (c > 2) 0.63f else 0.545f
            eink -> if (plusieurs) max(l * 0.6f, barre + 60.dp) else l * 0.56f // agrandie ensuite, pour remplir la page
            else -> max(l * if (c > 5) 0.62f else 0.66f, if (plusieurs) barre + 60.dp else 0.dp)
        }
        return MesuresVignettes(c, l, page, barre, s.legende, marge, gouttiere(c), if (grand && !eink) 20.dp else 13.dp, s.titre, s.detail, s.partie)
    }

    fun rangs(c: Int) = (ceil(enCours / c.toFloat()) + ceil(archives / c.toFloat())).coerceAtLeast(1f)
    /** Les mêmes, avec des pages aussi hautes que `place` le permet pour ce nombre de rangs ; null s'ils n'y tiennent pas. */
    fun agrandir(m: MesuresVignettes, rangs: Float, place: Dp): MesuresVignettes? {
        val possible = place / rangs - m.rang - (m.hauteur - m.page) - 0.5.dp
        return if (possible >= m.page) m.copy(page = min(possible, m.largeur * 0.95f)) else null
    }
    // « Archivés », et « Aucun morceau en cours » au-dessus si tous le sont.
    val titres = if (archives == 0) 0 else if (enCours == 0) 2 else 1
    val hauteurTitres = hauteurTitreGrille
    for (c in moins..dense) mesures(c).let { m -> agrandir(m, rangs(c), hauteur - HAUT_GRILLE - (hauteurTitres + m.rang) * titres)?.let { return it } }
    val m = mesures(dense)
    if (!eink) return m
    // Une page de liseuse montre des rangs entiers : la hauteur qui reste va aux pages, pas à une bande vide.
    val placePage = hauteur - hauteurBoutonsPage - HAUT_GRILLE
    val parPage = (placePage / (m.hauteur + m.rang)).toInt().coerceAtLeast(1)
    return agrandir(m, parPage.toFloat(), placePage) ?: m
}

private class StylesVignette(val titre: TextStyle, val detail: TextStyle, val partie: TextStyle, val legende: Dp)

@Composable
private fun stylesVignette(titre: Pair<TextUnit, TextUnit>, grand: Boolean): StylesVignette {
    val t = styleTitre(grand).copy(fontSize = titre.first, lineHeight = titre.second)
    val d = styleDetail(grand)
    val p = stylePastille(grand).let { if (grand) it else it.copy(fontSize = 12.5.sp) }
    return StylesVignette(t, d, p, hauteurTexte(t) + max(hauteurTexte(t), hauteurTexte(d)))
}

/** Ce que la vignette montre à la place de la page. */
private enum class EtatVignette { PAGE, TACET, SANS }

/**
 * Un morceau en vignette : le haut de sa page, jamais entamé, et son titre. Toucher ouvre ma partie, comme sur une ligne ;
 * « ⋮ », au bout du titre, ou un appui long ouvrent la feuille du morceau. Les autres parties sont dans une barre au pied
 * de la page. La case comprend l'écart avec sa voisine et le rang suivant : « ⋮ » s'y étend jusqu'à 48 dp.
 */
@Composable
internal fun VignetteMorceau(
    morceau: MorceauFormation,
    plusieurs: Boolean,
    jyJoue: Boolean,
    mesures: MesuresVignettes,
    mesureur: TextMeasurer,
    legende: String?,
    actions: ActionsMorceau,
    surOuvrir: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val o = morceau.oeuvre
    val n = LocalNuancier.current
    var ouverte by rememberSaveable { mutableStateOf(false) }
    val ouvrirFeuille = { ouverte = true }
    val etat = when {
        o.maPartie == MaPartie.Tacet -> EtatVignette.TACET
        o.maPartie == MaPartie.Aucune && jyJoue -> EtatVignette.SANS
        else -> EtatVignette.PAGE
    }
    val autres = remember(morceau) { autresParties(morceau) }
    val aCopier = stringResource(R.string.bibliotheque_a_copier).takeIf { etat == EtatVignette.PAGE && morceau.attendue }
    val formePage = LocalFormes.current.page
    Box(modifier.width(mesures.largeur + mesures.gouttiere).height(mesures.hauteur + mesures.rang).testTag("morceau:${o.uuid}")) {
        Column(
            Modifier.width(mesures.largeur).height(mesures.hauteur).clip(LocalFormes.current.vignette)
                .combinedClickable(onLongClickLabel = stringResource(R.string.bibliotheque_actions), onLongClick = ouvrirFeuille, onClick = surOuvrir)
                .testTag("oeuvre:${o.uuid}")
                // Le nuage et un titre sur deux lignes laissent l'attente sans texte : elle reste dite.
                .then(if (aCopier != null) Modifier.semantics { stateDescription = aCopier } else Modifier)
                .then(if (etat == EtatVignette.PAGE && autres.isNotEmpty()) Modifier.pile(n.fondDiscret, n.page, n.bordPage, n.bordure, formePage) else Modifier)
                .padding(top = mesures.pile),
        ) {
            Page(morceau, etat, mesures, barre = if (plusieurs && autres.isNotEmpty()) mesures.barre else 0.dp)
            Spacer(Modifier.height(ENTETE))
            Legende(o.titre, detailVignette(morceau, etat, plusieurs, aCopier), mesures, mesureur, morceau.enRetrait)
        }
        if (plusieurs && autres.isNotEmpty()) {
            val cible = max(LocalMinimumInteractiveComponentSize.current, mesures.barre)
            BarreParties(
                morceau, autres, mesures, mesureur, actions.surPartie, ouvrirFeuille,
                Modifier.offset(y = mesures.pile + mesures.page - cible).width(mesures.largeur + mesures.gouttiere).height(cible),
            )
        }
        Points(morceau, mesures, ouvrirFeuille, Modifier.offset(y = mesures.pile + mesures.page)) {
            if (ouverte) FeuilleMorceau(deFeuille(morceau, legende), actions) { ouverte = false }
        }
    }
}

/** Deux feuilles qui dépassent derrière la page : ce morceau a d'autres parties. */
private fun Modifier.pile(fond: Color, page: Color, bord: Color, epaisseur: Dp, forme: CornerBasedShape): Modifier = drawBehind {
    val trait = epaisseur.toPx()
    fun feuille(cote: Dp, haut: Dp, couleur: Color) {
        val coin = Offset(cote.toPx() + trait / 2, haut.toPx() + trait / 2)
        val taille = Size(size.width - coin.x * 2, 20.dp.toPx())
        val rayon = CornerRadius(forme.topStart.toPx(taille, this))
        drawRoundRect(couleur, coin, taille, rayon)
        drawRoundRect(bord, coin, taille, rayon, Stroke(trait))
    }
    // La vraie page couvre le bas des deux feuilles.
    clipRect(bottom = PILE.toPx() + 4.dp.toPx()) {
        feuille(9.dp, 0.dp, fond)
        feuille(4.dp, 3.dp, page)
    }
}

@Composable
private fun Page(morceau: MorceauFormation, etat: EtatVignette, mesures: MesuresVignettes, barre: Dp) {
    val n = LocalNuancier.current
    val formes = LocalFormes.current
    val schema = MaterialTheme.colorScheme
    val sans = etat == EtatVignette.SANS
    Box(
        Modifier.fillMaxWidth().height(mesures.page).clip(formes.vignette)
            .then(if (sans) Modifier.background(schema.background).pointilles(n.bordFort, n.bordure, formes.vignette) else Modifier.background(n.page).border(n.bordure, n.bordPage, formes.vignette)),
    ) {
        Box(Modifier.fillMaxWidth().height(mesures.page - barre), contentAlignment = Alignment.Center) {
            when (etat) {
                EtatVignette.PAGE -> {
                    ImageTitre(morceau.vitrine, mesures.largeur, Modifier.matchParentSize(), pale = morceau.enRetrait || morceau.attendue)
                    // Sur un rond de papier : la page dessous, elle, n'est pas pâlie sur une liseuse.
                    if (morceau.attendue) Box(Modifier.background(n.page, formes.puce).padding(6.dp)) { Nuage(24.dp) }
                }
                EtatVignette.TACET -> Text(
                    stringResource(R.string.bibliotheque_tacet_page).uppercase(), style = styleTitre(false).copy(letterSpacing = 0.14.em), color = schema.onSurfaceVariant, maxLines = 1,
                )
                EtatVignette.SANS -> Text(
                    stringResource(R.string.bibliotheque_pas_de_partie), style = mesures.detail, color = n.attention, fontWeight = FontWeight.Medium, textAlign = TextAlign.Center,
                    maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 8.dp),
                )
            }
        }
        if (barre > 0.dp) {
            Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(barre).background(n.accentFond)) {
                Box(Modifier.fillMaxWidth().height(n.bordure).background(n.accentTrait))
            }
        }
        if (morceau.oeuvre.favori) {
            Box(
                Modifier.align(Alignment.TopEnd).size(24.dp, 22.dp).background(schema.surface, formes.onglet).border(n.bordure, n.bordPage, formes.onglet),
                contentAlignment = Alignment.Center,
            ) { EtoileFavori(taille = 15.dp) }
        }
    }
}

/** « **Alto 1** · Maurice Ravel » ; ce qui manque avant le compositeur, qui peut être coupé. */
@Composable
private fun detailVignette(morceau: MorceauFormation, etat: EtatVignette, nommerMaPartie: Boolean, aCopier: String?): AnnotatedString {
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Medium)
    val nePasJouer = stringResource(R.string.bibliotheque_tacet_court)
    return buildAnnotatedString {
        fun suite(texte: String) = append(if (length > 0) " · $texte" else texte)
        if (etat == EtatVignette.TACET) return@buildAnnotatedString append(nePasJouer)
        if (nommerMaPartie) morceau.parties.firstOrNull { it.mienne }?.let { withStyle(fort) { append(it.libelle) } }
        if (aCopier != null) suite(if (length > 0) aCopier else aCopier.replaceFirstChar(Char::uppercaseChar))
        if (morceau.oeuvre.compositeur.isNotBlank()) suite(morceau.oeuvre.compositeur)
    }
}

/** Le titre, deux lignes au plus, puis une ligne de détail s'il reste sa place : toutes les vignettes ont la même hauteur. */
@Composable
private fun Legende(titre: String, detail: AnnotatedString, mesures: MesuresVignettes, mesureur: TextMeasurer, discret: Boolean) {
    val schema = MaterialTheme.colorScheme
    val placeTitre = with(LocalDensity.current) { (mesures.largeur - PLACE_POINTS).roundToPx() }
    // Couper les mots seulement si l'un d'eux est plus large que sa place : ailleurs, un titre se lit mieux entier.
    val couper = remember(titre, mesures, placeTitre) {
        titre.split(' ').maxByOrNull { it.length }.orEmpty().let { mot -> mot.length > 7 && mesureur.measure(mot, mesures.titre, maxLines = 1).size.width > placeTitre }
    }
    Layout(
        content = {
            Text(
                titreAllege(titre), style = if (couper) mesures.titre.copy(hyphens = Hyphens.Auto) else mesures.titre,
                color = if (discret) schema.onSurfaceVariant else schema.onSurface, fontWeight = if (discret) FontWeight.Normal else null,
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
    val debord = min(mesures.gouttiere, 10.dp)
    val ligne = hauteurTexte(mesures.titre)
    val description = stringResource(R.string.bibliotheque_actions_titre, morceau.oeuvre.titre)
    Box(
        modifier.offset(x = mesures.largeur + debord - cible).size(cible)
            .clickable(role = Role.Button, onClick = surClic).testTag("actions:${morceau.oeuvre.uuid}").semantics { contentDescription = description }
            .padding(top = ENTETE + max((ligne - TAILLE_POINTS) / 2, 0.dp), end = debord),
        contentAlignment = Alignment.TopEnd,
    ) {
        Icon(painterResource(R.drawable.bibliotheque_points), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(TAILLE_POINTS))
        feuille()
    }
}

/**
 * Les autres parties, sur le pied de la page : toutes celles qui tiennent entières, « +2 » pour le reste (dans la feuille du
 * morceau). Seul le bas de chaque case est dessiné ; elle se touche sur 48 dp de haut.
 */
@Composable
private fun BarreParties(
    morceau: MorceauFormation, autres: List<PartieBouton>, mesures: MesuresVignettes, mesureur: TextMeasurer, surPartie: (String) -> Unit, surPlus: () -> Unit, modifier: Modifier,
) {
    val conteneur = LocalConteneur.current
    val densite = LocalDensity.current
    val schema = MaterialTheme.colorScheme
    val simples = remember(morceau) { ColonnesInstruments.simples(morceau) }
    val plus = PLUS_MINIMAL * densite.fontScale.coerceAtLeast(1f)
    val largeurs = remember(morceau, mesures, densite) {
        val voulues = simples.map { p ->
            val texte = with(densite) { mesureur.measure(p.libelle, mesures.partie, maxLines = 1).size.width.toDp() } + 9.dp
            max(PARTIE_MINIMALE, texte + if (p.presente) 0.dp else TAILLE_NUAGE + 3.dp)
        }
        val visibles = combienTiennent(voulues, autres.size, plus, mesures.largeur)
        val libre = mesures.largeur - voulues.take(visibles).fold(if (autres.size > visibles) plus else 0.dp, Dp::plus)
        voulues.take(visibles).map { it + libre / visibles }
    }
    val reste = autres.size - largeurs.size
    Row(modifier) {
        for ((i, p) in simples.take(largeurs.size).withIndex()) {
            CaseBarre(
                mesures, trait = i > 0, description = if (p.presente) null else stringResource(R.string.bibliotheque_partie_absente, p.libelle),
                surClic = { if (p.presente) surPartie(p.uuid) else direAbsente(conteneur, p.libelle) },
                modifier = Modifier.width(largeurs[i]).testTag("bouton-partie:${p.uuid}"),
            ) {
                if (!p.presente) Nuage(TAILLE_NUAGE)
                Text(p.libelle, style = mesures.partie, color = if (p.presente) schema.primary else schema.onSurfaceVariant, maxLines = 1)
            }
        }
        if (reste > 0) {
            CaseBarre(
                mesures, trait = largeurs.isNotEmpty(), description = pluralStringResource(R.plurals.bibliotheque_autres_parties, reste, reste), surClic = surPlus,
                modifier = Modifier.weight(1f).testTag("plus:${morceau.oeuvre.uuid}"), debord = mesures.gouttiere,
            ) { Text(stringResource(R.string.bibliotheque_plus, reste), style = mesures.partie, color = schema.onSurfaceVariant, maxLines = 1) }
        }
    }
}

@Composable
private fun CaseBarre(
    mesures: MesuresVignettes, trait: Boolean, description: String?, surClic: () -> Unit, modifier: Modifier, debord: Dp = 0.dp, contenu: @Composable () -> Unit,
) {
    val n = LocalNuancier.current
    val source = remember { MutableInteractionSource() }
    Box(
        modifier.fillMaxHeight().clickable(source, indication = null, role = Role.Button, onClick = surClic)
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier).padding(end = debord),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Row(
            Modifier.fillMaxWidth().height(mesures.barre).indication(source, LocalIndication.current)
                .then(if (trait) Modifier.drawBehind { drawRect(n.accentTrait, size = Size(n.bordure.toPx(), size.height)) } else Modifier),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterHorizontally),
        ) { contenu() }
    }
}
