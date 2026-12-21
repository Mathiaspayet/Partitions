package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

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
        LazyColumn(modifier = modifier.fillMaxSize(), contentPadding = remplissage) {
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
    val taille = parPage.coerceAtLeast(1)
    val nbPages = ((elements.size + taille - 1) / taille).coerceAtLeast(1)
    var page by rememberSaveable { mutableIntStateOf(0) }
    if (page >= nbPages) page = nbPages - 1
    Column(modifier.fillMaxSize().padding(remplissage)) {
        Column(Modifier.weight(1f).fillMaxWidth()) {
            for (e in elements.drop(page * taille).take(taille)) {
                element(e)
                if (separateurs) HorizontalDivider(thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)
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
