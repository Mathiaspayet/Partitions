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
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.ceil

/**
 * Une liste adaptée à l'écran : défilement ordinaire sur tablette classique, PAGES avec des boutons
 * « Précédente » / « Suivante » sur liseuse e-ink (§12.9 : un défilement lancé y est illisible).
 *
 * `parPage` : nombre de lignes par page en e-ink (choisir pour que la page tienne à l'écran).
 */
@Composable
fun <T> ListeAdaptee(
    elements: List<T>,
    cle: (T) -> Any,
    modifier: Modifier = Modifier,
    parPage: Int = 8,
    separateurs: Boolean = true,
    remplissage: PaddingValues = PaddingValues(vertical = 4.dp),
    element: @Composable (T) -> Unit,
) {
    if (estEink) {
        ListePaginee(elements, modifier, parPage, separateurs, remplissage, element)
    } else {
        LazyColumn(modifier = modifier.fillMaxSize(), contentPadding = remplissage + PaddingValues(bottom = LocalMargeBasse.current)) {
            items(elements, key = cle) { e ->
                element(e)
                if (separateurs) HorizontalDivider(color = LocalNuancier.current.ligne)
            }
        }
    }
}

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
    PagesPreparees(elements.chunked(parPage.coerceAtLeast(1)), modifier, remplissage, { separateurs }, element)
}

/**
 * Une liste dont les lignes n'ont pas toutes la même hauteur : titres de section, morceaux avec leurs boutons,
 * lignes courtes. Défilement ordinaire, ou pages remplies selon `hauteur` sur liseuse. `titre` : cette ligne
 * annonce la suivante, elle n'est jamais seule en bas d'une page, et n'a pas de trait dessous.
 */
@Composable
fun <T> ListeInegale(
    elements: List<T>,
    cle: (T) -> Any,
    titre: (T) -> Boolean,
    hauteur: @Composable (T) -> Dp,
    modifier: Modifier = Modifier,
    element: @Composable (T) -> Unit,
) {
    val n = LocalNuancier.current
    if (!estEink) {
        LazyColumn(modifier = modifier.fillMaxSize(), contentPadding = PaddingValues(top = 4.dp, bottom = 4.dp + LocalMargeBasse.current)) {
            items(elements, key = cle) { e ->
                element(e)
                if (!titre(e)) HorizontalDivider(color = n.ligne)
            }
        }
        return
    }
    val hauteurs = elements.map { e -> (hauteur(e) + if (titre(e)) 0.dp else n.bordure).value }
    val reserve = reservePages
    BoxWithConstraints(modifier.fillMaxSize()) {
        val pages = remember(elements, hauteurs, maxHeight, reserve) {
            decouperEnPages(hauteurs, (maxHeight - reserve).value) { titre(elements[it]) }.map { elements.slice(it) }
        }
        PagesPreparees(pages, Modifier, PaddingValues(vertical = 4.dp), { !titre(it) }, element)
    }
}

/** Ce que prennent les boutons « Précédente » et « Suivante » (zone tactile ou texte agrandi), leurs marges et celles de la liste. */
private val reservePages: Dp
    @Composable get() = max(LocalMinimumInteractiveComponentSize.current, hauteurTexte(MaterialTheme.typography.labelLarge) + 24.dp) + 16.dp + 8.dp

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

/** Des pages déjà remplies, et les boutons pour passer de l'une à l'autre. */
@Composable
private fun <T> PagesPreparees(
    pages: List<List<T>>,
    modifier: Modifier,
    remplissage: PaddingValues,
    separateur: (T) -> Boolean,
    element: @Composable (T) -> Unit,
) {
    val nbPages = pages.size.coerceAtLeast(1)
    var page by rememberSaveable { mutableIntStateOf(0) }
    if (page >= nbPages) page = nbPages - 1
    Column(modifier.fillMaxSize().padding(remplissage)) {
        Column(Modifier.weight(1f).fillMaxWidth()) {
            for (e in pages.getOrNull(page).orEmpty()) {
                element(e)
                if (separateur(e)) HorizontalDivider(thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)
            }
        }
        if (nbPages > 1) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                BoutonSecondaire("Précédente", { page -= 1 }, actif = page > 0)
                Text(
                    "Page ${page + 1} sur $nbPages",
                    style = MaterialTheme.typography.bodyMedium,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f),
                )
                BoutonSecondaire("Suivante", { page += 1 }, actif = page < nbPages - 1)
            }
        }
    }
}
