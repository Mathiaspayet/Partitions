package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.ui.bibliotheque.CarreFormation
import fr.partitions.lecteur.ui.bibliotheque.Formats
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import java.time.LocalDate

/** « Prête hors ligne » ou « 2 problèmes » (§12.11), le texte de l'étiquette d'état d'une setlist. */
@Composable
fun texteEtat(etat: EtatSetlistHorsLigne): String =
    if (etat.prete) {
        stringResource(R.string.setlists_prete)
    } else {
        pluralStringResource(R.plurals.setlists_problemes, etat.problemes, etat.problemes)
    }

/** « Prête hors ligne » avec sa coche, ou « 2 problèmes » (rien tant que l'état n'est pas calculé). */
@Composable
fun EtatSetlist(etat: EtatSetlistHorsLigne?, modifier: Modifier = Modifier) {
    if (etat == null) return
    Row(modifier.testTag("etat-setlist"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (etat.prete) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
        Text(texteEtat(etat), style = MaterialTheme.typography.bodyLarge, fontWeight = Graisses.FORT, color = if (etat.prete) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.attention)
    }
}

/**
 * Une setlist dans une liste : le carré de sa formation, son titre, quand et où. Pour celles à venir, une coche si tout est
 * sur la tablette, sinon « 1 problème » (sous le titre au téléphone, où la date n'aurait plus sa place).
 */
@Composable
fun LigneSetlist(setlist: SetlistResume, etat: EtatSetlistHorsLigne?, aujourdHui: LocalDate, formation: Formation?, modifier: Modifier = Modifier, surClic: () -> Unit) {
    val probleme = if (etat != null && !etat.prete) texteEtat(etat) else null
    val sousTitre = probleme?.takeIf { ecranEtroit }
    Rangee(
        setlist.titre.ifBlank { stringResource(R.string.setlists_sans_titre) }, modifier.testTag("setlist:${setlist.uuid}"),
        valeur = listOfNotNull(Formats.quandEtOu(setlist.date, setlist.heure, setlist.lieu.takeUnless { ecranEtroit }.orEmpty(), aujourdHui), sousTitre).joinToString(" · "),
        attention = sousTitre != null,
        debut = { SigleSetlist(formation) },
        largeurDebut = SIGLE,
        fin = {
            Row(if (etat != null) Modifier.testTag("etat-setlist") else Modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (probleme != null && sousTitre == null) {
                    Text(probleme, style = MaterialTheme.typography.bodyMedium, fontWeight = Graisses.FORT, color = LocalNuancier.current.attention, maxLines = 1)
                } else {
                    // La place de la coche est gardée : elle arrive un instant après le reste.
                    Box(Modifier.size(20.dp)) {
                        if (etat != null && etat.prete) Icon(painterResource(R.drawable.accueil_coche), contentDescription = texteEtat(etat), tint = MaterialTheme.colorScheme.primary)
                    }
                }
                Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = LocalNuancier.current.discret, modifier = Modifier.size(20.dp))
            }
        },
        surClic = surClic,
    )
}

internal val SIGLE = 40.dp

/** Le carré de la formation d'une setlist ; sans formation, le dessin des setlists. */
@Composable
internal fun SigleSetlist(formation: Formation?) {
    if (formation != null) {
        // Son nom n'est écrit nulle part ici : TalkBack le dit.
        CarreFormation(formation, SIGLE, Modifier.semantics { contentDescription = formation.nom })
    } else {
        Box(Modifier.size(SIGLE), contentAlignment = Alignment.Center) { Icon(painterResource(R.drawable.accueil_setlists), contentDescription = null, modifier = Modifier.size(24.dp)) }
    }
}
