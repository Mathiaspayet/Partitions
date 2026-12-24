package fr.partitions.lecteur.essai

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasAnyDescendant
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.junit4.ComposeTestRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.performSemanticsAction
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import java.io.File

/** La place libre qu'écrit « Plus » (`LocalPlaceLibre`) : celle de la machine changerait la photo d'un poste à l'autre. */
val PLACE_LIBRE_ESSAI: (File) -> Long = { 12_500_000_000L }

private fun ComposeTestRule.existe(tag: String) = onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

/** Par l'action, et non par un toucher à ses coordonnées : une liste qui se remplit encore peut bouger. */
private fun ComposeTestRule.agir(tag: String) {
    onAllNodesWithTag(tag).onFirst().performSemanticsAction(SemanticsActions.OnClick)
    waitForIdle()
}

/**
 * Ouvre une rubrique de la bibliothèque ([Rubriques]) comme la personne : son entrée dans la colonne ou dans la barre du
 * bas, puis le filtre de « Morceaux » ou, sur un écran étroit, la feuille des formations.
 */
fun ComposeTestRule.ouvrirRubrique(rubrique: String) {
    waitUntil(10_000) { existe("rubrique:" + Rubriques.ACCUEIL) }
    val barre = existe("barre-bas")
    val formation = Rubriques.ensemble(rubrique) != null
    when {
        barre && formation -> {
            // Le premier toucher montre la dernière formation, le suivant ouvre le choix (une fois la base lue).
            waitUntil(10_000) { existe("feuille-formations").also { if (!it) agir("rubrique:" + Rubriques.FORMATIONS) } }
            agir("rubrique:$rubrique")
        }
        rubrique in Rubriques.FILTRES -> {
            agir("rubrique:" + Rubriques.TOUTES)
            waitUntil(10_000) { existe("filtre:$rubrique") }
            agir("filtre:$rubrique")
        }
        else -> agir("rubrique:$rubrique")
    }
}

/**
 * Fait défiler la page jusqu'à ce que `element` soit entier au-dessus de la barre flottante, comme la personne avant de le
 * toucher : la page passe dessous ([fr.partitions.lecteur.ui.composants.LocalMargeBasse]). Rien à faire s'il l'est déjà.
 */
fun ComposeTestRule.degager(element: SemanticsMatcher) {
    val barre = onAllNodesWithTag("barre-bas").fetchSemanticsNodes().firstOrNull()?.boundsInRoot ?: return
    // Pas `boundsInRoot` : hors de l'écran, il est vide.
    val bas = onAllNodes(element).fetchSemanticsNodes().first().let { it.positionInRoot.y + it.size.height }
    if (bas <= barre.top) return
    onAllNodes(hasScrollAction() and hasAnyDescendant(element)).onLast().performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, bas - barre.top) }
    waitForIdle()
}
