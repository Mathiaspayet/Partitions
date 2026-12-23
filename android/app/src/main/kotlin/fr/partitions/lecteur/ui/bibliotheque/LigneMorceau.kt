package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/** Ce que l'on peut faire d'un morceau dans la liste d'une formation. `surArchiver` null : en scène, rien à ranger. */
class ActionsMorceau(
    val surOuvrir: () -> Unit,
    val surPartie: (String) -> Unit,
    val surFiche: () -> Unit,
    val surFavori: () -> Unit,
    val surArchiver: (() -> Unit)?,
)

private val MARGE_LIGNE = 6.dp

/** Deux lignes de titre et une de détail : le titre d'un morceau d'harmonie est souvent long. */
@Composable
private fun hauteurTitre(): Dp =
    max(60.dp, hauteurTexte(MaterialTheme.typography.titleMedium) * 2 + hauteurTexte(MaterialTheme.typography.bodyMedium)) + MARGE_LIGNE * 2

/** La hauteur d'un morceau sur liseuse, toujours la même : les pages sont remplies d'avance. */
@Composable
fun hauteurMorceau(archive: Boolean): Dp = if (archive) hauteurTitre() else hauteurTitre() + hauteurBoutonPartie + MARGE_LIGNE

/** Sous le titre : ce qu'il faut savoir avant de toucher la ligne (en premier, s'il faut couper), et le compositeur. */
@Composable
private fun detail(morceau: MorceauFormation): String {
    val o = morceau.oeuvre
    return listOfNotNull(
        stringResource(R.string.bibliotheque_archive).takeIf { morceau.archive },
        when {
            o.maPartie == MaPartie.Tacet -> stringResource(R.string.bibliotheque_tacet)
            morceau.parties.isNotEmpty() && morceau.parties.none { it.presente } -> stringResource(R.string.bibliotheque_pas_sur_tablette)
            o.maPartie == MaPartie.Aucune -> stringResource(R.string.bibliotheque_pas_de_partie)
            else -> null
        },
        o.compositeur.takeIf { it.isNotBlank() },
    ).joinToString(" · ").replaceFirstChar { it.uppercaseChar() }
}

/**
 * Un morceau dans la liste d'une formation : son titre (le toucher ouvre ma partie), l'étoile, « Archiver », puis
 * ses parties en boutons. Archivé, il est plus discret : titre à l'encre secondaire (jamais l'opacité de
 * [OPACITE_ABSENTE], qui veut dire « pas sur la tablette »), et une seule ligne sur liseuse.
 */
@Composable
fun LigneMorceau(morceau: MorceauFormation, actions: ActionsMorceau, modifier: Modifier = Modifier) {
    val o = morceau.oeuvre
    val uneLigne = estEink
    val encre = if (morceau.archive) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface
    Column(modifier.fillMaxWidth().testTag("morceau:${o.uuid}")) {
        Row(
            Modifier
                .fillMaxWidth()
                .heightIn(min = if (estEink) hauteurTitre() else hauteurLigne)
                .clickable(onClick = actions.surOuvrir)
                .padding(start = 16.dp, end = if (ecranEtroit) 4.dp else 8.dp, top = MARGE_LIGNE, bottom = MARGE_LIGNE)
                .testTag("oeuvre:${o.uuid}"),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(if (ecranEtroit) 4.dp else 12.dp),
        ) {
            // Sur un téléphone, la largeur va au titre : les miniatures d'une même famille se ressemblent toutes.
            if (!ecranEtroit) Miniature(morceau.vitrine)
            Column(Modifier.weight(1f)) {
                Text(
                    o.titre,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = if (morceau.archive) FontWeight.Medium else FontWeight.SemiBold,
                    color = encre,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    detail(morceau),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = if (uneLigne) 1 else 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (morceau.archive) {
                actions.surArchiver?.let { BoutonRemettreEnCours(it, Modifier.testTag("remettre:${o.uuid}")) }
                if (uneLigne) {
                    IconButton(onClick = actions.surFiche) {
                        Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = stringResource(R.string.bibliotheque_voir_fiche, o.titre))
                    }
                }
            } else {
                BoutonFavori(o.favori, actions.surFavori)
                actions.surArchiver?.let { BoutonArchiver(o.titre, it, Modifier.testTag("archiver:${o.uuid}")) }
            }
        }
        if (!morceau.archive || !uneLigne) {
            BoutonsParties(
                morceau,
                actions.surPartie,
                actions.surFiche,
                // Sur un grand écran, les boutons sont alignés sous le titre.
                Modifier.padding(start = if (ecranEtroit) 16.dp else 72.dp, end = 16.dp, bottom = MARGE_LIGNE),
            )
        }
    }
}
