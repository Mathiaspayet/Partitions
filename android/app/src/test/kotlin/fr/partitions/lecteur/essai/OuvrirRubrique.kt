package fr.partitions.lecteur.essai

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.junit4.ComposeTestRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performSemanticsAction
import fr.partitions.lecteur.ui.bibliotheque.Rubriques

private fun ComposeTestRule.existe(tag: String) = onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

/** Par l'action, et non par un toucher à ses coordonnées : une liste qui se remplit encore peut bouger. */
private fun ComposeTestRule.agir(tag: String) {
    onAllNodesWithTag(tag).onFirst().performSemanticsAction(SemanticsActions.OnClick)
    waitForIdle()
}

/**
 * Ouvre une rubrique de la bibliothèque ([Rubriques]) comme la personne : sa ligne dans la colonne ; sur un écran
 * étroit, l'entrée de la barre du bas, puis la feuille des formations ou le filtre de « Morceaux ».
 */
fun ComposeTestRule.ouvrirRubrique(rubrique: String) {
    waitUntil(10_000) { existe("rubrique:" + Rubriques.ACCUEIL) }
    val barre = existe("rubrique:" + Rubriques.PLUS)
    val formation = Rubriques.ensemble(rubrique) != null
    when {
        barre && formation -> {
            // Le premier toucher montre la dernière formation, le suivant ouvre le choix (une fois la base lue).
            waitUntil(10_000) { existe("feuille-formations").also { if (!it) agir("rubrique:" + Rubriques.FORMATIONS) } }
            agir("rubrique:$rubrique")
        }
        rubrique in Rubriques.FILTRES && (barre || rubrique == Rubriques.RECENTS) -> {
            agir("rubrique:" + Rubriques.TOUTES)
            waitUntil(10_000) { existe("filtre:$rubrique") }
            agir("filtre:$rubrique")
        }
        else -> agir("rubrique:$rubrique")
    }
}
