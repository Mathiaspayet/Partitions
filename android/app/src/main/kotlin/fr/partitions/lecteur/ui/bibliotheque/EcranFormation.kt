package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeInegale
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.estEink

/**
 * « Mon pupitre : Clarinette 2 · 12 en cours · 34 archivés » ; rien d'archivé : « 12 œuvres ». Seulement les
 * nombres si je n'y joue pas.
 */
@Composable
fun detailFormation(formation: FormationAccueil): String = listOfNotNull(
    formation.mesPupitres.takeIf { it.isNotEmpty() }?.let { p ->
        pluralStringResource(R.plurals.bibliotheque_mon_pupitre, p.size, p.joinToString(", ") { it.libelle })
    },
    if (formation.nbArchives == 0) {
        pluralStringResource(R.plurals.bibliotheque_nb_oeuvres, formation.nbOeuvres, formation.nbOeuvres)
    } else {
        stringResource(R.string.bibliotheque_nb_en_cours, formation.nbEnCours)
    },
    formation.nbArchives.takeIf { it > 0 }?.let { pluralStringResource(R.plurals.bibliotheque_nb_archives, it, it) },
).joinToString(" · ")

/** Une ligne de la liste : un morceau, le séparateur des archivés, ou « aucun morceau en cours ». */
private sealed interface LigneListe {
    data object EnTete : LigneListe
    data object AucunEnCours : LigneListe
    data class Archives(val nombre: Int) : LigneListe
    data class Morceau(val morceau: MorceauFormation) : LigneListe

    /** Le côté de la liste fait partie de la clé : un morceau archivé ne fait pas défiler la liste jusqu'à lui. */
    val cle: Any
        get() = when (this) {
            EnTete -> "en-tete"
            AucunEnCours -> "aucun-en-cours"
            is Archives -> "archives"
            is Morceau -> (if (morceau.archive) "archive:" else "cours:") + morceau.oeuvre.uuid
        }
}

/**
 * Le répertoire d'une formation (§7.4, §12.9), filtré par `filtre` (vide : tout) : les morceaux en cours, puis,
 * sous un séparateur, ceux que la personne a archivés. Chaque morceau montre ma partie et celles de ma famille
 * d'instruments, ou d'une autre choisie dans le sélecteur. Partagé par l'écran « Formation » et la rubrique de
 * l'accueil.
 *
 * `enTete` : ce qui s'affiche au-dessus. Il défile avec la liste (la place va aux morceaux), sauf sur liseuse où il
 * reste au-dessus des pages.
 */
@Composable
fun RepertoireFormation(
    ensemble: String,
    nomFormation: String,
    filtre: String,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
    enTete: @Composable () -> Unit = {},
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val lue by remember(ensemble) { conteneur.bibliotheque.repertoire(ensemble, ReglageInstruments.flux(conteneur, ensemble)) }.collectAsState(initial = null)
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    var choixOuvert by rememberSaveable(ensemble) { mutableStateOf(false) }
    val liste = lue
    when {
        liste == null -> Chargement(modifier)
        liste.morceaux.isEmpty() -> Column(modifier) {
            enTete()
            EcranVide(
                titre = stringResource(R.string.bibliotheque_repertoire_vide_titre),
                message = stringResource(R.string.bibliotheque_repertoire_vide_message),
                modifier = Modifier.weight(1f),
            )
        }
        else -> {
            val filtres = remember(liste, filtre) {
                if (filtre.isBlank()) {
                    liste.morceaux
                } else {
                    Recherche.filtrer(liste.morceaux, filtre, titre = { it.oeuvre.titre }, autres = { listOf(it.oeuvre.compositeur, it.oeuvre.arrangeur) })
                }
            }
            if (filtres.isEmpty()) {
                Column(modifier) {
                    enTete()
                    EcranVide(
                        titre = stringResource(R.string.bibliotheque_recherche_rien, filtre.trim()),
                        message = stringResource(R.string.bibliotheque_recherche_rien_message),
                        modifier = Modifier.weight(1f),
                    )
                }
                return
            }
            val enTeteDefile = !estEink
            val nbEnCours = remember(filtres) { filtres.count { !it.archive } }
            val lignes = remember(filtres, enTeteDefile) {
                val (archives, enCours) = filtres.partition { it.archive }
                buildList<LigneListe> {
                    if (enTeteDefile) add(LigneListe.EnTete)
                    if (enCours.isEmpty()) add(LigneListe.AucunEnCours)
                    enCours.mapTo(this) { LigneListe.Morceau(it) }
                    if (archives.isNotEmpty()) add(LigneListe.Archives(archives.size))
                    archives.mapTo(this) { LigneListe.Morceau(it) }
                }
            }
            val haut: @Composable () -> Unit = {
                enTete()
                EnTeteListe(
                    titre = if (enTeteDefile) stringResource(R.string.bibliotheque_en_cours, nbEnCours) else stringResource(R.string.bibliotheque_parties_montrees),
                    choix = liste.choix,
                    choixOuvert = choixOuvert,
                    surChoix = { choixOuvert = !choixOuvert },
                )
                if (choixOuvert) {
                    PanneauInstruments(liste, {
                        ReglageInstruments.choisir(conteneur, ensemble, it)
                        choixOuvert = false
                    })
                    HorizontalDivider(color = MaterialTheme.colorScheme.outline)
                }
            }
            Column(modifier) {
                if (!enTeteDefile) haut()
                ListeInegale(
                    elements = lignes,
                    cle = { it.cle },
                    titre = { it !is LigneListe.Morceau },
                    hauteur = { hauteurLigneListe(it) },
                    modifier = Modifier.weight(1f).testTag("repertoire"),
                ) { ligne ->
                    when (ligne) {
                        LigneListe.EnTete -> Column { haut() }
                        LigneListe.AucunEnCours -> AucunEnCours(filtre)
                        is LigneListe.Archives -> SeparateurArchives(ligne.nombre)
                        is LigneListe.Morceau -> {
                            val m = ligne.morceau
                            val o = m.oeuvre
                            LigneMorceau(
                                m,
                                ActionsMorceau(
                                    surOuvrir = { ouvrirOeuvre(navigateur, o, ensemble) },
                                    surPartie = { navigateur.aller(RouteLecture(partie = it)) },
                                    surFiche = { navigateur.aller(RouteOeuvre(o.uuid, ensemble)) },
                                    surFavori = { basculerFavori(conteneur, portee, o.uuid, !o.favori) },
                                    surArchiver = if (enScene) null else ({ changerArchive(conteneur, MorceauDeFormation(o.uuid, o.titre, ensemble, nomFormation), !m.archive) }),
                                ),
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun hauteurLigneListe(ligne: LigneListe): Dp = when (ligne) {
    LigneListe.EnTete -> 0.dp // jamais sur liseuse, où il reste au-dessus des pages
    LigneListe.AucunEnCours -> hauteurTexte(MaterialTheme.typography.bodyMedium) * 3 + 16.dp
    is LigneListe.Archives -> hauteurTexte(MaterialTheme.typography.titleMedium) + hauteurTexte(MaterialTheme.typography.bodyMedium) * 2 + 32.dp
    is LigneListe.Morceau -> hauteurMorceau(ligne.morceau.archive)
}

/**
 * « En cours (12) », et à droite les instruments montrés. Sur liseuse, cette ligne reste au-dessus de toutes les
 * pages, celles des morceaux archivés comprises : elle dit seulement ce que règle le bouton.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EnTeteListe(titre: String, choix: String, choixOuvert: Boolean, surChoix: () -> Unit) {
    FlowRow(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 4.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalArrangement = Arrangement.spacedBy(6.dp),
        itemVerticalAlignment = Alignment.CenterVertically,
    ) {
        TitreSection(titre, Modifier.padding(end = 12.dp))
        BoutonInstruments(choix, choixOuvert, surChoix)
    }
}

@Composable
private fun TitreSection(texte: String, modifier: Modifier = Modifier) {
    Text(texte, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary, modifier = modifier.semantics { heading() })
}

@Composable
private fun AucunEnCours(filtre: String) {
    Text(
        stringResource(if (filtre.isBlank()) R.string.bibliotheque_aucun_en_cours else R.string.bibliotheque_aucun_en_cours_recherche),
        style = MaterialTheme.typography.bodyMedium,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

/** Le séparateur : un trait épais, puis « Archivés (34) » et ce que cela veut dire. */
@Composable
private fun SeparateurArchives(nombre: Int) {
    Column(Modifier.fillMaxWidth().padding(top = 12.dp).heightIn(min = 48.dp).testTag("archives")) {
        HorizontalDivider(thickness = 4.dp, color = MaterialTheme.colorScheme.outline)
        TitreSection(stringResource(R.string.bibliotheque_archives, nombre), Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp))
        Text(
            stringResource(R.string.bibliotheque_archives_explication),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp),
        )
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
                    RepertoireFormation(route.ensemble, formation.formation.nom, filtre, navigateur, Modifier.weight(1f))
                }
            }
        }
    }
}
