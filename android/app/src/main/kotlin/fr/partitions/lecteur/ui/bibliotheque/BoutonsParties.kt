package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/** Marge intérieure : serrée, pour en tenir trois de front sur un téléphone tenu droit. */
private val MARGE_COTES = 12.dp
private val MARGE_BOUTON = PaddingValues(horizontal = MARGE_COTES, vertical = 10.dp)
private val ECART = 8.dp

/** La hauteur d'une ligne de ce style, à la taille de texte choisie dans Android. */
@Composable
fun hauteurTexte(style: TextStyle): Dp = with(LocalDensity.current) { style.lineHeight.toDp() }

/** La hauteur d'un bouton de partie (les pages de la liseuse sont remplies d'avance). */
val hauteurBoutonPartie: Dp
    @Composable get() = max(48.dp, hauteurTexte(MaterialTheme.typography.labelLarge) + 20.dp)

/** L'aspect d'un bouton : ma partie se voit au premier coup d'œil, sauf sur un morceau archivé (plus discret). */
private enum class Aspect { PLEIN, DOUX, ENCADRE }

@Composable
private fun PetitBouton(texte: String, aspect: Aspect, surClic: () -> Unit, modifier: Modifier = Modifier, actif: Boolean = true) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val (fond, encre) = when (aspect) {
        Aspect.PLEIN -> schema.primary to schema.onPrimary
        Aspect.DOUX -> n.accentFond to schema.primary
        Aspect.ENCADRE -> Color.Transparent to schema.primary
    }
    Button(
        onClick = surClic,
        enabled = actif,
        modifier = modifier.heightIn(min = 48.dp),
        contentPadding = MARGE_BOUTON,
        shape = MaterialTheme.shapes.small,
        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp),
        // Désactivé : le texte reste lisible (jamais du gris clair, §12.9), c'est le cadre qui pâlit.
        colors = ButtonDefaults.buttonColors(containerColor = fond, contentColor = encre, disabledContainerColor = Color.Transparent, disabledContentColor = schema.onSurfaceVariant),
        border = when {
            !actif -> BorderStroke(n.bordure, n.ligne)
            aspect == Aspect.ENCADRE || estEink -> BorderStroke(n.bordure, schema.outline)
            else -> null
        },
    ) { Text(texte, style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis) }
}

@Composable
private fun texteBouton(partie: PartieBouton): String =
    if (partie.presente) partie.libelle else stringResource(R.string.bibliotheque_partie_absente, partie.libelle)

/** Le bouton d'une partie : la toucher l'ouvre. Pas sur la tablette : écrit, et sans effet. */
@Composable
private fun BoutonPartie(partie: PartieBouton, archive: Boolean, surOuvrir: (String) -> Unit) {
    PetitBouton(
        texte = texteBouton(partie),
        aspect = when {
            !partie.mienne -> Aspect.ENCADRE
            archive -> Aspect.DOUX
            else -> Aspect.PLEIN
        },
        surClic = { surOuvrir(partie.uuid) },
        modifier = Modifier.testTag("bouton-partie:${partie.uuid}"),
        actif = partie.presente,
    )
}

/** Le dernier bouton, vers la fiche : « Toutes 24 › », ou « Fiche › » quand toutes les parties sont déjà là. */
@Composable
private fun BoutonFiche(morceau: MorceauFormation, texte: String, surFiche: () -> Unit) {
    PetitBouton(texte, Aspect.ENCADRE, surFiche, Modifier.testTag("toutes:${morceau.oeuvre.uuid}"))
}

/**
 * Les parties d'un morceau, en boutons : ma partie d'abord, puis celles de la famille choisie, puis la fiche.
 * Autant de lignes qu'il faut, sauf sur liseuse : une seule, et le bouton « +4 › » mène à celles qui manquent
 * (toutes les lignes ont la même hauteur, les pages se remplissent sans surprise).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun BoutonsParties(morceau: MorceauFormation, surOuvrir: (String) -> Unit, surFiche: () -> Unit, modifier: Modifier = Modifier) {
    // Rien n'est encore copié : une phrase plutôt que six boutons sans effet.
    val parties = if (morceau.parties.any { it.presente }) morceau.parties else emptyList()
    if (estEink) {
        UneSeuleRangee(morceau, parties, surOuvrir, surFiche, modifier)
        return
    }
    FlowRow(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(ECART), verticalArrangement = Arrangement.spacedBy(ECART)) {
        for (p in parties) BoutonPartie(p, morceau.archive, surOuvrir)
        BoutonFiche(morceau, texteFiche(morceau, montrees = parties.size), surFiche)
    }
}

@Composable
private fun texteFiche(morceau: MorceauFormation, montrees: Int): String =
    if (morceau.nbParties > montrees) stringResource(R.string.bibliotheque_toutes_parties, morceau.nbParties) else stringResource(R.string.bibliotheque_fiche)

/** Les boutons qui tiennent dans la largeur, puis « +N › » pour les autres. */
@Composable
private fun UneSeuleRangee(morceau: MorceauFormation, parties: List<PartieBouton>, surOuvrir: (String) -> Unit, surFiche: () -> Unit, modifier: Modifier) {
    val mesureur = rememberTextMeasurer()
    val style = MaterialTheme.typography.labelLarge
    val textes = parties.map { texteBouton(it) }
    // Le dernier bouton, selon le nombre de parties montrées avant lui.
    val suites = (0..parties.size).map { n ->
        if (n == 0 || morceau.nbParties <= n) texteFiche(morceau, n) else stringResource(R.string.bibliotheque_autres_parties, morceau.nbParties - n)
    }
    BoxWithConstraints(modifier.fillMaxWidth()) {
        val densite = LocalDensity.current
        val n = remember(textes, suites, maxWidth, densite, style) {
            fun largeur(texte: String): Dp = with(densite) { max(ButtonDefaults.MinWidth, mesureur.measure(texte, style, maxLines = 1).size.width.toDp() + MARGE_COTES * 2 + 1.dp) }
            val largeurs = textes.map { largeur(it) + ECART }
            // On retire des boutons par la fin jusqu'à ce que tout tienne ; ma partie, la première, part en dernier.
            (parties.size downTo 1).firstOrNull { n -> largeurs.take(n).fold(largeur(suites[n]), Dp::plus) <= maxWidth } ?: 0
        }
        Row(horizontalArrangement = Arrangement.spacedBy(ECART)) {
            for (p in parties.take(n)) BoutonPartie(p, morceau.archive, surOuvrir)
            BoutonFiche(morceau, suites[n], surFiche)
        }
    }
}
