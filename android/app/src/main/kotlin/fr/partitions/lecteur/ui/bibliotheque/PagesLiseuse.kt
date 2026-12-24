package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.hauteurTexte

/** La place des boutons « Page précédente » et « Page suivante », sous les pages. */
internal val hauteurBoutonsPage: Dp
    @Composable get() = max(LocalMinimumInteractiveComponentSize.current, hauteurTexte(MaterialTheme.typography.labelLarge) + 24.dp) + 16.dp

/**
 * Les pages d'une liseuse, remplies d'avance : `decouper` range le contenu pour une hauteur donnée, `page` en dessine une.
 * Tout tient en une page : pas de boutons, et la hauteur entière. `cle` : une autre recherche repart de la première page.
 */
@Composable
internal fun <P> PagesLiseuse(cle: String, decouper: (Dp) -> List<P>, modifier: Modifier = Modifier, page: @Composable (P) -> Unit) {
    val reserve = hauteurBoutonsPage
    BoxWithConstraints(modifier.fillMaxSize()) {
        val hauteur = maxHeight
        val pages = remember(decouper, hauteur, reserve) { decouper(hauteur).takeIf { it.size <= 1 } ?: decouper(hauteur - reserve) }
        var numero by rememberSaveable(cle) { mutableIntStateOf(0) }
        if (numero > pages.lastIndex) numero = pages.lastIndex.coerceAtLeast(0)
        Column(Modifier.fillMaxSize()) {
            Box(Modifier.weight(1f).fillMaxWidth()) { pages.getOrNull(numero)?.let { page(it) } }
            if (pages.size > 1) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = margePage(this@BoxWithConstraints.maxWidth), vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    BoutonSecondaire(stringResource(R.string.bibliotheque_page_precedente), { numero -= 1 }, actif = numero > 0)
                    Text(
                        stringResource(R.string.bibliotheque_page_sur, numero + 1, pages.size),
                        style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center, modifier = Modifier.weight(1f),
                    )
                    BoutonSecondaire(stringResource(R.string.bibliotheque_page_suivante), { numero += 1 }, actif = numero < pages.lastIndex)
                }
            }
        }
    }
}

/**
 * Range des cases de même hauteur dans des pages de `colonnes` colonnes, lues de haut en bas comme un index. Une case qui
 * annonce la suivante (« Archivés ») n'est jamais la dernière d'une colonne : une case vide la pousse à la suivante.
 */
internal fun <T> rangerEnColonnes(cases: List<T>, parColonne: Int, colonnes: Int, annonce: (T) -> Boolean): List<List<List<T?>>> {
    val hauteur = parColonne.coerceAtLeast(1)
    val rangees = ArrayList<T?>(cases.size + 1)
    cases.forEachIndexed { i, case ->
        if (hauteur > 1 && annonce(case) && i < cases.lastIndex && rangees.size % hauteur == hauteur - 1) rangees += null
        rangees += case
    }
    return rangees.chunked(hauteur).chunked(colonnes.coerceAtLeast(1))
}
