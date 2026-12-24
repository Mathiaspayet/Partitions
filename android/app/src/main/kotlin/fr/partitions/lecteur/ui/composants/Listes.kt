package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.plus
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.ceil

/**
 * Une liste adaptée à l'écran : défilement ordinaire sur tablette classique, PAGES avec des boutons
 * « Précédente » / « Suivante » sur liseuse e-ink (§12.9 : un défilement lancé y est illisible).
 *
 * `parPage` : nombre de lignes par page en e-ink (choisir pour que la page tienne à l'écran).
 * `colonnes` : côte à côte sur un grand écran, sauf sur liseuse.
 */
@Composable
fun <T> ListeAdaptee(
    elements: List<T>,
    cle: (T) -> Any,
    modifier: Modifier = Modifier,
    parPage: Int = 8,
    separateurs: Boolean = true,
    remplissage: PaddingValues = PaddingValues(vertical = 4.dp),
    colonnes: Int = 1,
    element: @Composable (T) -> Unit,
) {
    if (estEink) {
        ListePaginee(elements, modifier, parPage, separateurs, remplissage, element)
    } else if (colonnes > 1) {
        LazyVerticalGrid(GridCells.Fixed(colonnes), modifier.fillMaxSize(), contentPadding = remplissage + PaddingValues(bottom = LocalMargeBasse.current)) {
            items(elements, key = cle) { element(it) }
        }
    } else {
        LazyColumn(modifier = modifier.fillMaxSize(), contentPadding = remplissage + PaddingValues(bottom = LocalMargeBasse.current)) {
            itemsIndexed(elements, key = { _, e -> cle(e) }) { i, e ->
                element(e)
                if (separateurs && i < elements.lastIndex) FiletListe()
            }
        }
    }
}

/** Entre deux lignes, à l'aplomb des cartes ; dans un panneau, à celui de ses rangées. */
@Composable
private fun FiletListe() = HorizontalDivider(
    Modifier.padding(horizontal = LocalMargePage.current ?: margeCartes), thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne,
)

/** La liste par pages (profil e-ink, ou partout où l'on veut des pages). */
@Composable
fun <T> ListePaginee(
    elements: List<T>,
    modifier: Modifier = Modifier,
    parPage: Int = 8,
    separateurs: Boolean = true,
    remplissage: PaddingValues = PaddingValues(vertical = 4.dp),
    element: @Composable (T) -> Unit,
) {
    PagesPreparees(elements.chunked(parPage.coerceAtLeast(1)), modifier, remplissage) { LignesDePage(it, { separateurs }, element) }
}

/**
 * Une liste dans des cartes blanches. `horsCarte` : un titre de groupe ou une pause, posé sur la table entre deux cartes.
 * Au doigt, chaque ligne est une tranche de sa carte : seules celles qu'on voit sont composées. Sur liseuse, une carte
 * s'arrête en bas de la page et reprend sur la suivante ; un titre y reste avec la ligne qu'il annonce.
 */
@Composable
fun <T> ListeEnCartes(
    elements: List<T>,
    cle: (T) -> Any,
    modifier: Modifier = Modifier,
    parPage: Int = 8,
    horsCarte: (T) -> Boolean = { false },
    element: @Composable (T) -> Unit,
) {
    val marge = Modifier.padding(horizontal = margeCartes)
    if (!estEink) {
        LazyColumn(modifier = modifier.fillMaxSize(), contentPadding = PaddingValues(top = 4.dp, bottom = 16.dp + LocalMargeBasse.current)) {
            itemsIndexed(elements, key = { _, e -> cle(e) }) { i, e ->
                if (horsCarte(e)) {
                    element(e)
                } else {
                    Tranche(marge, haut = i == 0 || horsCarte(elements[i - 1]), bas = i == elements.lastIndex || horsCarte(elements[i + 1])) { element(e) }
                }
            }
        }
        return
    }
    val pages = decouperEnPages(List(elements.size) { 1f }, parPage.coerceAtLeast(2).toFloat()) { horsCarte(elements[it]) }.map { elements.slice(it) }
    PagesPreparees(pages, modifier, PaddingValues(vertical = 4.dp)) { page ->
        var i = 0
        while (i < page.size) {
            if (horsCarte(page[i])) {
                element(page[i++])
                continue
            }
            val lignes = page.drop(i).takeWhile { !horsCarte(it) }
            Carte(marge) { for (e in lignes) element(e) }
            i += lignes.size
        }
    }
}

/**
 * Sur liseuse, une liste dont les lignes n'ont pas toutes la même hauteur : les pages sont remplies selon `hauteur`.
 * `titre` : cette ligne annonce la suivante, elle n'est jamais seule en bas d'une page, et n'a pas de trait dessous.
 */
@Composable
fun <T> ListeInegale(
    elements: List<T>,
    titre: (T) -> Boolean,
    hauteur: @Composable (T) -> Dp,
    modifier: Modifier = Modifier,
    element: @Composable (T) -> Unit,
) {
    val filet = LocalNuancier.current.bordure
    val hauteurs = elements.map { e -> (hauteur(e) + if (titre(e)) 0.dp else filet).value }
    val reserve = hauteurBoutonsPage + 8.dp
    BoxWithConstraints(modifier.fillMaxSize()) {
        val pages = remember(elements, hauteurs, maxHeight, reserve) {
            decouperEnPages(hauteurs, (maxHeight - reserve).value) { titre(elements[it]) }.map { elements.slice(it) }
        }
        PagesPreparees(pages, Modifier, PaddingValues(vertical = 4.dp)) { LignesDePage(it, { e -> !titre(e) }, element) }
    }
}

/**
 * La hauteur d'une ligne de ce style, à la taille de texte choisie dans Android. Un texte agrandi grandit moins s'il est
 * déjà gros (Android 14) ; l'interligne suit alors la lettre, et non sa propre valeur : on part donc de la lettre.
 * Arrondie au pixel supérieur, comme à l'affichage.
 */
@Composable
fun hauteurTexte(style: TextStyle): Dp = with(LocalDensity.current) { ceil(style.fontSize.toPx() * (style.lineHeight.value / style.fontSize.value)).toDp() }

/**
 * Range des lignes de hauteurs différentes dans des pages de hauteur `disponible`, dans l'ordre. Un titre passe
 * à la page suivante avec la ligne qu'il annonce. Une page a toujours au moins une ligne, même trop haute.
 */
fun decouperEnPages(hauteurs: List<Float>, disponible: Float, titre: (Int) -> Boolean = { false }): List<IntRange> {
    val pages = mutableListOf<IntRange>()
    var debut = 0
    var i = 0
    var occupe = 0f
    while (i < hauteurs.size) {
        // Un titre et la ligne qu'il annonce sont placés ensemble.
        var fin = i
        while (fin < hauteurs.lastIndex && titre(fin)) fin++
        val bloc = (i..fin).sumOf { hauteurs[it].toDouble() }.toFloat()
        if (i > debut && occupe + bloc > disponible) {
            pages += debut until i
            debut = i
            occupe = 0f
        }
        occupe += bloc
        i = fin + 1
    }
    if (debut < hauteurs.size) pages += debut..hauteurs.lastIndex
    return pages
}

@Composable
private fun <T> LignesDePage(lignes: List<T>, separateur: (T) -> Boolean, element: @Composable (T) -> Unit) {
    lignes.forEachIndexed { i, e ->
        element(e)
        if (i < lignes.lastIndex && separateur(e)) FiletListe()
    }
}

/** Des pages déjà remplies, et les boutons pour passer de l'une à l'autre. */
@Composable
private fun <T> PagesPreparees(
    pages: List<List<T>>,
    modifier: Modifier,
    remplissage: PaddingValues,
    contenu: @Composable (List<T>) -> Unit,
) {
    val nbPages = pages.size.coerceAtLeast(1)
    var page by rememberSaveable { mutableIntStateOf(0) }
    if (page >= nbPages) page = nbPages - 1
    Column(modifier.fillMaxSize().padding(remplissage)) {
        Column(Modifier.weight(1f).fillMaxWidth()) {
            contenu(pages.getOrNull(page).orEmpty())
        }
        if (nbPages > 1) {
            BoutonsPages(page, nbPages) { page = it }
        }
    }
}

/** Au bas des pages d'une liseuse : la précédente, où l'on en est, la suivante. `page` commence à 0. */
@Composable
fun BoutonsPages(page: Int, nombre: Int, modifier: Modifier = Modifier, marge: Dp = margeCartes, surPage: (Int) -> Unit) {
    Row(modifier.fillMaxWidth().padding(horizontal = marge, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        BoutonSecondaire(stringResource(R.string.bibliotheque_page_precedente), { surPage(page - 1) }, actif = page > 0)
        Text(stringResource(R.string.bibliotheque_page_sur, page + 1, nombre), style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
        BoutonSecondaire(stringResource(R.string.bibliotheque_page_suivante), { surPage(page + 1) }, actif = page < nombre - 1)
    }
}

/** La hauteur de [BoutonsPages] (zone tactile ou texte agrandi, et leurs marges) : à garder pour eux quand on remplit les pages d'avance. */
val hauteurBoutonsPage: Dp
    @Composable get() = max(LocalMinimumInteractiveComponentSize.current, hauteurTexte(MaterialTheme.typography.labelLarge) + 24.dp) + 16.dp
