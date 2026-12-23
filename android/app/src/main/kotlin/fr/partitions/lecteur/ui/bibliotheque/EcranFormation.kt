package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteFormation

/** « Mon pupitre : Clarinette 2 · 12 œuvres » (ou seulement le nombre d'œuvres si je n'y joue pas). */
@Composable
fun detailFormation(formation: FormationAccueil): String = listOfNotNull(
    formation.mesPupitres.takeIf { it.isNotEmpty() }?.let { p ->
        pluralStringResource(R.plurals.bibliotheque_mon_pupitre, p.size, p.joinToString(", ") { it.libelle })
    },
    pluralStringResource(R.plurals.bibliotheque_nb_oeuvres, formation.nbOeuvres, formation.nbOeuvres),
).joinToString(" · ")

/**
 * Le répertoire d'une formation, avec « ma partie » de cette formation (L8), filtré par `filtre`
 * (vide : tout). Partagé par l'écran « Formation » et la rubrique de l'accueil.
 */
@Composable
fun RepertoireFormation(ensemble: String, filtre: String, navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val catalogue by remember(ensemble) { source.catalogue(ensemble) }.collectAsState(initial = null)
    val liste = catalogue?.oeuvres
    val parties = catalogue?.parties.orEmpty()
    when {
        liste == null -> Chargement(modifier)
        liste.isEmpty() -> EcranVide(
            titre = stringResource(R.string.bibliotheque_repertoire_vide_titre),
            message = stringResource(R.string.bibliotheque_repertoire_vide_message),
            modifier = modifier,
        )
        else -> {
            val filtrees = remember(liste, filtre) {
                if (filtre.isBlank()) liste else Recherche.filtrer(liste, filtre, titre = { it.titre }, autres = { listOf(it.compositeur, it.arrangeur) })
            }
            ListeOeuvres(filtrees, parties, ensemble, navigateur, modifier.testTag("repertoire")) {
                EcranVide(
                    titre = stringResource(R.string.bibliotheque_recherche_rien, filtre.trim()),
                    message = stringResource(R.string.bibliotheque_recherche_rien_message),
                )
            }
        }
    }
}

/**
 * L'écran d'une formation : son répertoire, avec MA partie dans cette formation (ma clarinette de
 * l'harmonie, mon saxo du big band), et une recherche limitée à ce répertoire.
 */
@Composable
fun EcranFormation(route: RouteFormation, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val formations by remember(source) { source.formations() }.collectAsState(initial = null)
    val formation = formations?.firstOrNull { it.formation.uuid == route.ensemble }
    var filtre by rememberSaveable { mutableStateOf("") }
    EcranAvecBarre(
        titre = formation?.formation?.nom ?: stringResource(R.string.bibliotheque_titre_formation),
        sousTitre = formation?.let { detailFormation(it) },
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:Formation"),
    ) {
        TirerPourSynchroniser(Modifier.fillMaxSize()) {
            when {
                formations == null -> Chargement()
                formation == null -> EcranVide(
                    titre = stringResource(R.string.bibliotheque_formation_absente_titre),
                    message = stringResource(R.string.bibliotheque_formation_absente_message),
                    action = stringResource(R.string.bibliotheque_retour_bibliotheque),
                    surAction = navigateur::retour,
                )
                else -> Column(Modifier.fillMaxSize()) {
                    ChampRecherche(
                        filtre,
                        { filtre = it },
                        Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                        indication = stringResource(R.string.bibliotheque_recherche_formation, formation.formation.nom),
                    )
                    RepertoireFormation(route.ensemble, filtre, navigateur, Modifier.weight(1f))
                }
            }
        }
    }
}
