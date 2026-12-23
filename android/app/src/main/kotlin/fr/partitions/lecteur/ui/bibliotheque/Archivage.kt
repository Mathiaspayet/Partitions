package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionSignalement
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.launch

/** Un morceau dans une formation, avec les noms à écrire dans les messages. */
data class MorceauDeFormation(val oeuvre: String, val titre: String, val ensemble: String, val nomFormation: String)

/**
 * Archive un morceau pour la personne de la tablette, ou le remet en cours, sans réseau (la synchro l'enverra),
 * puis le dit avec un bouton « Annuler ». Le travail survit à l'écran : on peut quitter la liste aussitôt.
 */
fun changerArchive(conteneur: Conteneur, morceau: MorceauDeFormation, archive: Boolean, avecMessage: Boolean = true) {
    val textes = conteneur.contexte
    conteneur.portee.launch {
        try {
            conteneur.ecritures.definirArchive(morceau.ensemble, morceau.oeuvre, archive)
            if (avecMessage) {
                conteneur.gardien.signaler(
                    Signalement(
                        textes.getString(if (archive) R.string.bibliotheque_archive_fait else R.string.bibliotheque_remis_fait, morceau.titre, morceau.nomFormation),
                        action = ActionSignalement(textes.getString(R.string.bibliotheque_annuler)) {
                            changerArchive(conteneur, morceau, !archive, avecMessage = false)
                        },
                    ),
                )
            }
        } catch (e: Exception) {
            val raison = e.message ?: textes.getString(R.string.bibliotheque_erreur_inconnue)
            conteneur.gardien.signaler(Signalement(textes.getString(R.string.bibliotheque_archive_echec, morceau.titre, raison)))
        }
    }
}

/** Les boutons d'un morceau se serrent : la largeur va à son titre. */
private val placeComptee: Boolean
    @Composable get() = ecranEtroit || ecranBas || estEink

/**
 * « Archiver » : l'icône et son nom, toujours écrit (un pictogramme seul ne se devine pas). Sur un téléphone et sur
 * une liseuse, le nom passe sous l'icône et le titre du morceau garde sa place.
 */
@Composable
fun BoutonArchiver(titre: String, surClic: () -> Unit, modifier: Modifier = Modifier) {
    val texte = stringResource(R.string.bibliotheque_archiver)
    if (!placeComptee) {
        TextButton(onClick = surClic, modifier = modifier.heightIn(min = 48.dp), contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp)) {
            Icon(painterResource(R.drawable.bibliotheque_archiver), contentDescription = null, modifier = Modifier.padding(end = 8.dp))
            Text(texte, style = MaterialTheme.typography.labelLarge)
        }
        return
    }
    val description = stringResource(R.string.bibliotheque_archiver_titre, titre)
    Column(
        modifier
            .clickable(role = Role.Button, onClick = surClic)
            .clearAndSetSemantics {
                contentDescription = description
                role = Role.Button
                onClick { surClic(); true }
            }
            .widthIn(min = 56.dp)
            .heightIn(min = 52.dp)
            .padding(horizontal = 4.dp, vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(painterResource(R.drawable.bibliotheque_archiver), contentDescription = null, modifier = Modifier.size(24.dp), tint = MaterialTheme.colorScheme.primary)
        Text(texte, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary, maxLines = 1, textAlign = TextAlign.Center)
    }
}

/** « Remettre en cours » : sur deux lignes si la place manque, pour ne pas écraser le titre. */
@Composable
fun BoutonRemettreEnCours(surClic: () -> Unit, modifier: Modifier = Modifier) {
    BoutonTexte(stringResource(R.string.bibliotheque_remettre), surClic, if (placeComptee) modifier.width(IntrinsicSize.Min) else modifier)
}
