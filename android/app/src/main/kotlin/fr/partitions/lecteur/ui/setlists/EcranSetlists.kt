package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.scene.RepereScene
import fr.partitions.lecteur.ui.bibliotheque.EnTeteSection
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.hauteurLigne
import fr.partitions.lecteur.ui.bibliotheque.lignesParPage
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.theme.estEink
import java.time.LocalDate

/** Les groupes de la liste des setlists, dans l'ordre d'affichage. */
enum class GroupeSetlists { AUJOURD_HUI, A_VENIR, SANS_DATE, PASSEES }

/**
 * Range les setlists : aujourd'hui, à venir (la plus proche d'abord), sans date, puis passées (la
 * plus récente d'abord).
 */
fun grouperSetlists(setlists: List<SetlistResume>, aujourdHui: LocalDate): Map<GroupeSetlists, List<SetlistResume>> {
    val groupes = setlists.groupBy { s ->
        when {
            s.date == null -> GroupeSetlists.SANS_DATE
            s.date == aujourdHui -> GroupeSetlists.AUJOURD_HUI
            s.date.isAfter(aujourdHui) -> GroupeSetlists.A_VENIR
            else -> GroupeSetlists.PASSEES
        }
    }
    val parDate = compareBy<SetlistResume>({ it.date }, { it.heure ?: "" }, { it.titre.lowercase() })
    return GroupeSetlists.entries.associateWith { g ->
        val liste = groupes[g].orEmpty()
        when (g) {
            GroupeSetlists.PASSEES -> liste.sortedWith(parDate.reversed())
            GroupeSetlists.SANS_DATE -> liste.sortedBy { it.titre.lowercase() }
            else -> liste.sortedWith(parDate)
        }
    }.filterValues { it.isNotEmpty() }
}

/** Une ligne de la liste : un titre de groupe ou une setlist. */
private sealed interface LigneListe {
    val cle: String

    data class Titre(val groupe: GroupeSetlists) : LigneListe {
        override val cle: String get() = "groupe:$groupe"
    }

    data class Setlist(val setlist: SetlistResume, val passee: Boolean) : LigneListe {
        override val cle: String get() = setlist.uuid
    }
}

/**
 * La liste des setlists (L10) : aujourd'hui, à venir avec leur état hors ligne (« Prête hors
 * ligne » ou « N problèmes »), sans date, passées. « Nouvelle setlist » est absent en mode scène.
 *
 * `dansCoquille` : une page de la bibliothèque, avec sa barre ou sa colonne ; la coquille porte alors le repère
 * « Mode scène », et il n'y a pas d'écran précédent où revenir.
 */
@Composable
fun EcranSetlists(navigateur: Navigateur, dansCoquille: Boolean = false) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val setlists by remember(source) { conteneur.bibliotheque.setlists() }.collectAsState(initial = null)
    // null : pas encore lues ; la liste attend les noms des formations de ses lignes (§12.9).
    val formations by remember(source) { source.formations() }.collectAsState(initial = null)
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val aujourdHui = remember(source) { source.aujourdHui() }
    val groupes = remember(setlists, aujourdHui) { grouperSetlists(setlists.orEmpty(), aujourdHui) }
    // L'état hors ligne n'est calculé que pour les setlists qui comptent encore (pas les passées).
    val aSuivre = remember(groupes) { groupes.filterKeys { it != GroupeSetlists.PASSEES }.values.flatten().map { it.uuid } }
    val etats by remember(aSuivre) { source.etatsSetlists(aSuivre) }.collectAsState(initial = emptyMap())
    val noms = formations.orEmpty().associate { it.formation.uuid to it.formation.nom }
    val lignes = remember(groupes) {
        groupes.flatMap { (g, liste) -> listOf(LigneListe.Titre(g)) + liste.map { LigneListe.Setlist(it, g == GroupeSetlists.PASSEES) } }
    }
    EcranAvecBarre(
        titre = stringResource(R.string.setlists_titre),
        retour = if (dansCoquille) null else navigateur::retour,
        modifier = Modifier.testTag("ecran:Setlists"),
        actions = {
            if (!enScene) BoutonTexte(stringResource(R.string.setlists_nouvelle), { navigateur.aller(RouteEditionSetlist()) }, Modifier.testTag("nouvelle-setlist"))
        },
    ) {
        Column(Modifier.fillMaxSize()) {
            // En scène : le repère « Mode scène » et sa sortie (§12.10).
            if (!dansCoquille) RepereScene(navigateur)
            TirerPourSynchroniser(Modifier.weight(1f).fillMaxWidth()) {
                when {
                    // Sur une liseuse, la liste n'apparaît qu'avec l'état hors ligne de chaque setlist : un seul
                    // rafraîchissement de l'écran, sans étiquettes qui arrivent après coup.
                    setlists == null || formations == null || (estEink && !aSuivre.all { it in etats }) -> Chargement()
                    lignes.isEmpty() -> EcranVide(
                        titre = stringResource(R.string.setlists_vide_titre),
                        message = stringResource(R.string.setlists_vide_message),
                        action = if (enScene) null else stringResource(R.string.setlists_nouvelle),
                        surAction = { navigateur.aller(RouteEditionSetlist()) },
                    )
                    else -> BoxWithConstraints(Modifier.fillMaxSize()) {
                        ListeAdaptee(lignes, cle = { it.cle }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp), separateurs = false) { l ->
                            when (l) {
                                is LigneListe.Titre -> EnTeteSection(titreGroupe(l.groupe))
                                is LigneListe.Setlist -> LigneSetlist(
                                    setlist = l.setlist,
                                    etat = if (l.passee) null else etats[l.setlist.uuid],
                                    aujourdHui = aujourdHui,
                                    surClic = { navigateur.aller(RouteSetlist(l.setlist.uuid)) },
                                    formation = noms[l.setlist.ensemble],
                                    estompee = l.passee,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun titreGroupe(groupe: GroupeSetlists): String = stringResource(
    when (groupe) {
        GroupeSetlists.AUJOURD_HUI -> R.string.setlists_groupe_aujourdhui
        GroupeSetlists.A_VENIR -> R.string.setlists_groupe_a_venir
        GroupeSetlists.SANS_DATE -> R.string.setlists_groupe_sans_date
        GroupeSetlists.PASSEES -> R.string.setlists_groupe_passees
    },
)
