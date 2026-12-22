package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.ui.bibliotheque.Etiquette
import fr.partitions.lecteur.ui.bibliotheque.Formats
import fr.partitions.lecteur.ui.bibliotheque.LigneSimple
import java.time.LocalDate

/** « Prête hors ligne » ou « 2 problèmes » (§12.11), le texte de l'étiquette d'état d'une setlist. */
@Composable
fun texteEtat(etat: EtatSetlistHorsLigne): String =
    if (etat.prete) {
        stringResource(R.string.setlists_prete)
    } else {
        pluralStringResource(R.plurals.setlists_problemes, etat.problemes, etat.problemes)
    }

/** L'étiquette d'état d'une setlist (rien tant que l'état n'est pas calculé). */
@Composable
fun EtiquetteEtat(etat: EtatSetlistHorsLigne?, modifier: Modifier = Modifier) {
    if (etat == null) return
    Etiquette(texteEtat(etat), ok = etat.prete, modifier = modifier.testTag("etat-setlist"))
}

/** « Aujourd'hui à 20 h 30 · Salle des fêtes · 6 morceaux ». */
@Composable
fun detailSetlist(setlist: SetlistResume, aujourdHui: LocalDate, formation: String? = null): String = listOfNotNull(
    Formats.quandEtOu(setlist.date, setlist.heure, setlist.lieu, aujourdHui),
    formation?.takeIf { it.isNotBlank() },
    pluralStringResource(R.plurals.setlists_morceaux, setlist.nbMorceaux, setlist.nbMorceaux),
).joinToString(" · ")

/** Une setlist dans une liste : titre, quand et où, et (pour celles à venir) son état hors ligne. */
@Composable
fun LigneSetlist(
    setlist: SetlistResume,
    etat: EtatSetlistHorsLigne?,
    aujourdHui: LocalDate,
    surClic: () -> Unit,
    modifier: Modifier = Modifier,
    formation: String? = null,
    estompee: Boolean = false,
) {
    LigneSimple(
        titre = setlist.titre.ifBlank { stringResource(R.string.setlists_sans_titre) },
        detail = detailSetlist(setlist, aujourdHui, formation),
        surClic = surClic,
        modifier = modifier.testTag("setlist:${setlist.uuid}"),
        estompee = estompee,
        fin = if (etat != null) {
            { EtiquetteEtat(etat) }
        } else {
            null
        },
        finDessous = true,
    )
}
