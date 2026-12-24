package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionSignalement
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.ui.bibliotheque.Formats
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.Rangee
import java.time.LocalDate
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

/**
 * Ajoute un morceau à la fin d'une setlist, sans réseau (la synchro l'enverra), puis le dit avec un bouton « Annuler ».
 * Comme pour une partition reçue, un morceau déjà dans la setlist n'y est pas mis deux fois. Le travail survit à l'écran.
 */
fun ajouterASetlist(conteneur: Conteneur, setlist: SetlistResume, oeuvre: String, titreOeuvre: String) {
    val textes = conteneur.contexte
    val titre = setlist.titre.ifBlank { textes.getString(R.string.setlists_sans_titre) }
    fun ecrire(echec: Int, action: suspend () -> Signalement?) = conteneur.portee.launch {
        val message = try {
            action()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Signalement(textes.getString(echec, titre, e.message ?: textes.getString(R.string.bibliotheque_erreur_inconnue)))
        }
        message?.let(conteneur.gardien::signaler)
    }
    val enregistrement = EnregistrementSetlist(conteneur)
    ecrire(R.string.setlists_ajout_a_echec) {
        when (val ajout = enregistrement.ajouterMorceau(setlist.uuid, oeuvre)) {
            is AjoutMorceau.Fait -> Signalement(
                textes.getString(R.string.setlists_ajoute_a, titre),
                action = ActionSignalement(textes.getString(R.string.bibliotheque_annuler)) {
                    ecrire(R.string.setlists_annulation_echec) { enregistrement.retirerMorceau(setlist.uuid, ajout.cle, oeuvre); null }
                },
            )
            AjoutMorceau.Deja -> Signalement(textes.getString(R.string.setlists_deja_dans, titreOeuvre, titre))
            AjoutMorceau.Pleine -> Signalement(textes.getString(R.string.setlists_pleine, titre, EditionSetlist.MAX_ELEMENTS))
            AjoutMorceau.Absente -> Signalement(textes.getString(R.string.setlists_ajout_a_absente, titre))
        }
    }
}

/** Les setlists où mettre un morceau : à venir (aujourd'hui compris) puis sans date, et les passées à part. `deja` : celles qui l'ont. */
class SetlistsProposees(val aujourdHui: LocalDate, val aVenir: List<SetlistResume>, val passees: List<SetlistResume>, val deja: Set<String>, val formations: Map<String, Formation>)

/** Lues dès l'ouverture de la feuille, pour s'afficher d'un coup quand on touche « Setlist ». Null jusqu'à la première réponse. */
@Composable
fun setlistsProposees(oeuvre: String): SetlistsProposees? {
    val conteneur = LocalConteneur.current
    val lues by remember(conteneur, oeuvre) {
        val source = SourceBibliotheque(conteneur)
        val aujourdHui = source.aujourdHui()
        combine(conteneur.bibliotheque.setlists(), source.setlistsAvec(oeuvre), conteneur.bibliotheque.formations(archivees = true)) { setlists, deja, formations ->
            val groupes = grouperSetlists(setlists, aujourdHui)
            val passees = groupes[GroupeSetlists.PASSEES].orEmpty()
            SetlistsProposees(aujourdHui, groupes.values.flatten() - passees.toSet(), passees, deja, formations.associateBy { it.uuid })
        }
    }.collectAsState(initial = null)
    return lues
}

/**
 * À quelle setlist ajouter ce morceau : le contenu d'une feuille ([fr.partitions.lecteur.ui.composants.Feuille]), dans le même
 * ordre que sur le site : à venir, sans date, une nouvelle, et les passées, repliées. En toucher une l'y ajoute ; celle qui l'a
 * déjà le dit. `surRetour` : revenir à ce que la feuille montrait avant ; null s'il n'y avait rien.
 */
@Composable
fun ChoixSetlist(proposees: SetlistsProposees?, surRetour: (() -> Unit)?, surNouvelle: () -> Unit, surChoisir: (SetlistResume) -> Unit) {
    var avecPassees by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(bottom = 8.dp).testTag("choix-setlist")) {
        Row(Modifier.heightIn(min = 56.dp).padding(start = if (surRetour != null) 6.dp else 18.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            if (surRetour != null) {
                IconButton(surRetour, Modifier.testTag("retour-feuille")) { Icon(painterResource(R.drawable.ic_retour), contentDescription = stringResource(R.string.setlists_retour), modifier = Modifier.size(24.dp)) }
            }
            Text(stringResource(R.string.setlists_ajouter_a), style = MaterialTheme.typography.titleLarge, modifier = Modifier.semantics { heading() })
        }
        // La feuille a déjà son cadre.
        Carte(cadre = false) {
            if (proposees != null) for (s in proposees.aVenir) RangeeProposee(s, proposees, surChoisir)
            Rangee(
                stringResource(R.string.setlists_nouvelle), Modifier.testTag("nouvelle-setlist"),
                debut = { Box(Modifier.size(SIGLE), contentAlignment = Alignment.Center) { Icon(painterResource(R.drawable.setlists_plus), contentDescription = null, modifier = Modifier.size(24.dp)) } },
                largeurDebut = SIGLE, surClic = surNouvelle,
            )
            if (proposees != null && proposees.passees.isNotEmpty()) {
                val etat = stringResource(if (avecPassees) R.string.setlists_depliees else R.string.setlists_repliees)
                Rangee(
                    stringResource(R.string.setlists_groupe_passees), Modifier.testTag("setlists-passees").semantics { stateDescription = etat },
                    fin = {
                        Text("${proposees.passees.size}", style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Icon(painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = null, modifier = Modifier.size(20.dp).rotate(if (avecPassees) 180f else 0f))
                    },
                    surClic = { avecPassees = !avecPassees },
                )
                if (avecPassees) for (s in proposees.passees) RangeeProposee(s, proposees, surChoisir)
            }
        }
    }
}

@Composable
private fun RangeeProposee(s: SetlistResume, proposees: SetlistsProposees, surChoisir: (SetlistResume) -> Unit) {
    val deja = s.uuid in proposees.deja
    Rangee(
        s.titre.ifBlank { stringResource(R.string.setlists_sans_titre) },
        // Pas touchable quand elle l'a déjà : le lecteur d'écran la lit quand même d'une traite.
        Modifier.testTag("choisir-setlist:${s.uuid}").semantics(mergeDescendants = true) {},
        valeur = if (deja) stringResource(R.string.setlists_deja_dans_setlist).replaceFirstChar { it.uppercase() } else Formats.quandEtOu(s.date, s.heure, s.lieu, proposees.aujourdHui),
        debut = { SigleSetlist(s.ensemble?.let { proposees.formations[it] }) }, largeurDebut = SIGLE,
        // Pas de chevron : la toucher ajoute le morceau, elle n'ouvre rien.
        fin = { if (deja) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp)) },
        surClic = if (deja) null else ({ surChoisir(s) }),
    )
}
