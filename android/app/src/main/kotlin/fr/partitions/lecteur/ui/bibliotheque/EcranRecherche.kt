package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.composants.ChampRecherche
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.instantDuJour
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.estEink
import java.time.Instant

/** Un résultat de recherche : une œuvre de la bibliothèque, ou une partition reçue pas encore rangée. */
sealed interface Resultat {
    val cle: String

    data class Oeuvre(val oeuvre: OeuvreResume) : Resultat {
        override val cle: String get() = "o:${oeuvre.uuid}"
    }

    data class Recue(val recue: EnvoiImport) : Resultat {
        override val cle: String get() = "r:${recue.uuid}"
    }
}

/**
 * La recherche instantanée, sans réseau : titre (accents et majuscules ignorés, articles aussi),
 * compositeur, arrangeur ; et les partitions reçues par leur nom. Les œuvres d'abord, puis les reçues.
 */
fun rechercher(texte: String, oeuvres: List<OeuvreResume>, recues: List<EnvoiImport>): List<Resultat> =
    Recherche.filtrer(oeuvres, texte, titre = { it.titre }, autres = { listOf(it.compositeur, it.arrangeur) }).map { Resultat.Oeuvre(it) } +
        Recherche.filtrer(recues, texte, titre = { it.nom.substringBeforeLast('.') }).map { Resultat.Recue(it) }

/** Les résultats d'une recherche (liste par pages en e-ink), avec leur nombre au-dessus. */
@Composable
fun ResultatsRecherche(
    texte: String,
    resultats: List<Resultat>,
    parties: Map<String, PartieResume>,
    maintenant: Instant,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val parOeuvre = remember(parties) { parties.values.groupBy { it.oeuvre } }
    Column(modifier.fillMaxSize().testTag("resultats")) {
        if (resultats.isEmpty()) {
            EcranVide(
                titre = stringResource(R.string.bibliotheque_recherche_rien, texte.trim()),
                message = stringResource(R.string.bibliotheque_recherche_rien_message),
            )
            return@Column
        }
        LigneCompte(pluralStringResource(R.plurals.bibliotheque_resultats, resultats.size, resultats.size))
        BoxWithConstraints(Modifier.weight(1f)) {
            // Une partition reçue garde sa ligne ordinaire, plus haute que celle d'un morceau : la page compte la plus haute.
            val parPage = lignesParPage(maxHeight, max(hauteurFixe(2), hauteurLigne) + 4.dp)
            ListeAdaptee(resultats, cle = { it.cle }, parPage = parPage, separateurs = estEink, colonnes = colonnesMorceaux(maxWidth)) { r ->
                when (r) {
                    is Resultat.Oeuvre -> LigneOeuvre(
                        oeuvre = r.oeuvre,
                        partie = partieVitrine(r.oeuvre, parOeuvre, parties),
                        surOuvrir = { ouvrirOeuvre(navigateur, r.oeuvre, null) },
                        surFiche = { navigateur.aller(RouteOeuvre(r.oeuvre.uuid, null)) },
                        surFavori = { basculerFavori(conteneur, portee, r.oeuvre.uuid, !r.oeuvre.favori) },
                        surNouvelleSetlist = { navigateur.aller(RouteEditionSetlist(oeuvre = r.oeuvre.uuid)) },
                        nbParties = parOeuvre[r.oeuvre.uuid].orEmpty().size,
                    )
                    is Resultat.Recue -> LigneRecue(r.recue, maintenant, navigateur)
                }
            }
        }
    }
}

/**
 * L'écran « Rechercher » (L8) : un champ, et la liste qui se filtre à chaque lettre. Tout est local,
 * la recherche marche NAS éteint.
 */
@Composable
fun EcranRecherche(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val catalogue by remember(source) { source.catalogue() }.collectAsState(initial = null)
    val oeuvres = catalogue?.oeuvres
    val parties = catalogue?.parties.orEmpty()
    // null : pas encore lues ; de retour sur une recherche, jamais « Rien ne correspond » à tort (§12.9).
    val recuesLues by remember(source) { source.recues() }.collectAsState(initial = null)
    var texte by rememberSaveable { mutableStateOf("") }
    val maintenant = instantDuJour()
    val focus = remember { FocusRequester() }
    EcranAvecBarre(
        titre = stringResource(R.string.bibliotheque_titre_recherche),
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:Rechercher"),
    ) {
        Column(Modifier.fillMaxSize()) {
            ChampRecherche(texte, { texte = it }, Modifier.padding(horizontal = margeCartes, vertical = 8.dp).focusRequester(focus))
            val liste = oeuvres
            val recues = recuesLues
            when {
                liste == null || recues == null -> Chargement()
                texte.isBlank() -> EcranVide(
                    titre = stringResource(R.string.bibliotheque_recherche_vide_titre),
                    message = stringResource(R.string.bibliotheque_recherche_vide_message),
                )
                else -> {
                    val resultats = remember(texte, liste, recues) { rechercher(texte, liste, recues) }
                    ResultatsRecherche(texte, resultats, parties, maintenant, navigateur)
                }
            }
        }
    }
    LaunchedEffect(Unit) {
        try {
            focus.requestFocus()
        } catch (_: IllegalStateException) {
            // Champ pas encore placé : la personne touchera le champ elle-même.
        }
    }
}
