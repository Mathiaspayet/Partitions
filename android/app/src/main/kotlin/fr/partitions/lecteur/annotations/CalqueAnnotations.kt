package fr.partitions.lecteur.annotations

import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.commun.PageAffichee

/**
 * Le calque d'annotations posé par le lecteur sur chaque page affichée : il dessine les annotations
 * de la partie (conteneur.bibliotheque.annotations(page.partie)) avec `page.matricePageVersEcran()`,
 * et, si `verrouille` est faux, gère les outils (stylo, surligneur, gomme, texte, symboles, liens).
 * `verrouille` est vrai en scène (annotations verrouillées, §12.10).
 *
 * PROVISOIRE (socle) : ne dessine rien. Le module « annotations » remplace ce corps.
 */
@Composable
fun CalqueAnnotations(page: PageAffichee, modifier: Modifier = Modifier, verrouille: Boolean = false) {
    Box(modifier)
}
