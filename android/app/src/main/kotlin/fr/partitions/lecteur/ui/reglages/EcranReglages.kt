package fr.partitions.lecteur.ui.reglages

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.imports.TextesRecues
import fr.partitions.lecteur.reglages.Apparence
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.tournepage.ContenuTournePage
import fr.partitions.lecteur.scene.ContenuScene
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.IconeAide
import fr.partitions.lecteur.ui.composants.largeurCartes
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.TitreGroupe
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.etat.ContenuSynchronisation
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteRubrique
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.theme.titrePage
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map

/** Les cartes de « Plus ». La première n'a pas de titre. */
enum class GroupeRubriques(val titre: String?) { GENERAL(null), JOUER("Jouer"), APPLI("Appli") }

/**
 * Tout ce qui s'ouvre depuis « Plus » (§12.4) : une icône, un titre, et sa valeur actuelle ([valeursRubriques]). `sujetAide` : la
 * page du « ? ». `aCote` : sur un grand écran, la rubrique s'ouvre à droite de la liste ; sinon elle a son propre écran.
 */
enum class Rubrique(val titre: String, val groupe: GroupeRubriques, @DrawableRes val icone: Int, val sujetAide: String?, val aCote: Boolean = true) {
    SYNCHRONISATION("Synchronisation", GroupeRubriques.GENERAL, R.drawable.accueil_synchro, "tablettes"),
    RECUES("Partitions reçues", GroupeRubriques.GENERAL, R.drawable.accueil_recues, null, aCote = false),
    LECTURE("Lecture", GroupeRubriques.JOUER, R.drawable.ic_page, "reglages-tablette"),
    TOURNE_PAGE("Tourne-page", GroupeRubriques.JOUER, R.drawable.ic_pedale, "pedale"),
    ANNOTATIONS("Annotations", GroupeRubriques.JOUER, R.drawable.setlists_modifier, "annotations"),
    SCENE("Mode scène", GroupeRubriques.JOUER, R.drawable.ic_projecteur, "scene"),
    APPARENCE("Apparence", GroupeRubriques.APPLI, R.drawable.ic_soleil, "reglages-tablette"),
    PERIMETRE("Partitions gardées", GroupeRubriques.APPLI, R.drawable.ic_tablette, "reglages-tablette"),
    TABLETTE("Tablette", GroupeRubriques.APPLI, R.drawable.ic_stockage, "tablette-pleine"),
    AIDE("Aide", GroupeRubriques.APPLI, R.drawable.ic_livre, null, aCote = false),
    A_PROPOS("À propos", GroupeRubriques.APPLI, R.drawable.ic_info, "mise-a-jour"),
    ;

    /** Son écran, quand elle ne s'ouvre pas à côté de la liste. */
    val route: Any
        get() = when (this) {
            SYNCHRONISATION -> RouteEtatSynchro
            RECUES -> RouteRecues
            AIDE -> RouteAide
            else -> RouteRubrique(name)
        }
}

/** La ligne grise d'une rubrique. `attention` : il y a quelque chose à faire. */
data class ValeurRubrique(val texte: String, val attention: Boolean = false)

/**
 * La valeur actuelle d'une rubrique, d'après les réglages ; null : rien à en dire. `octets` : ce que prennent les partitions
 * gardées ; `libre` : la place qui reste (null : pas encore mesurés).
 */
fun valeurRubrique(rubrique: Rubrique, r: ReglagesAppareil, versionNom: String, octets: Long? = null, libre: Long? = null): String? = when (rubrique) {
    // L'état de la synchronisation et le nombre de reçues viennent de la base : la page « Plus » les donne.
    Rubrique.SYNCHRONISATION, Rubrique.RECUES, Rubrique.AIDE -> null
    Rubrique.LECTURE -> TextesLecture.mode(r.modePage.type)
    Rubrique.TOURNE_PAGE -> valeurTournePage(r)
    Rubrique.ANNOTATIONS -> if (r.styletSeulement) "Stylet seulement" else "Doigt et stylet"
    Rubrique.SCENE -> if (r.nePasDerangerEnScene) "Ne pas déranger activé" else "Notifications laissées"
    Rubrique.APPARENCE -> if (r.profilEcran == ProfilEcran.EINK) "Liseuse" else r.apparence.libelle
    Rubrique.PERIMETRE -> listOfNotNull(TextesPerimetre.libelle(r.perimetre), octets?.takeIf { it > 0 }?.let(TextesRecues::taille)).joinToString(" · ")
    Rubrique.TABLETTE -> libre?.let { "${TextesRecues.taille(it)} libres" }
    Rubrique.A_PROPOS -> "Version $versionNom"
}

/** Comment les pages tournent, en trois mots au plus. */
private fun valeurTournePage(r: ReglagesAppareil): String {
    val moyens = buildList {
        if (r.zones.actives) add("toucher")
        if (r.pedale.affectations.isNotEmpty()) add("pédale")
        if (r.pedale.volume) add("volume")
        if (r.gesteTete) add("tête")
    }
    return when (moyens.size) {
        0 -> "Aucun geste"
        1 -> if (moyens[0] == "toucher") "Toucher seulement" else "Avec ${if (moyens[0] == "volume") "le volume" else "la ${moyens[0]}"}"
        else -> moyens.dropLast(1).joinToString(", ") + " et " + moyens.last()
    }.replaceFirstChar { it.uppercase() }
}

/** Les valeurs de toutes les rubriques qui se lisent dans les réglages et sur la tablette ; null tant que la place n'est pas mesurée. */
@Composable
fun valeursRubriques(): Map<Rubrique, ValeurRubrique>? {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val placeLibre = LocalPlaceLibre.current
    // Ce que prennent les partitions gardées, et la place qui reste : ensemble, pour n'écrire la page qu'une fois.
    val place by remember(conteneur, placeLibre) {
        conteneur.base.fichiers().flux().map { liste -> liste.filter { it.etat == EtatsFichier.PRESENT }.sumOf { it.taille } to placeLibre(conteneur.dossiers.racine) }.flowOn(conteneur.io)
    }.collectAsState(initial = null)
    val (octets, libre) = place ?: return null
    return Rubrique.entries.mapNotNull { rubrique -> valeurRubrique(rubrique, r, conteneur.versionNom, octets, libre)?.let { rubrique to ValeurRubrique(it) } }.toMap()
}

/** Largeur à partir de laquelle la rubrique choisie s'ouvre à droite de la liste. */
private val LARGEUR_DEUX_VOLETS = 840.dp

/**
 * Les rubriques en cartes, chacune avec sa valeur : le contenu de « Plus ». Sur un grand écran, la rubrique ouverte est à
 * droite ; ailleurs, toucher une rangée ouvre son écran. `valeurs` : ce que [valeursRubriques] ne sait pas (l'état de la
 * synchronisation, le nombre de partitions reçues), ou d'autres valeurs que les siennes.
 */
@Composable
fun PageRubriques(navigateur: Navigateur, modifier: Modifier = Modifier, valeurs: Map<Rubrique, ValeurRubrique> = emptyMap()) {
    // La page s'affiche d'un coup, avec toutes ses valeurs : aucune ligne ne grandit sous le doigt (§12.9).
    val lues = valeursRubriques()
    if (lues == null) {
        Chargement(modifier)
        return
    }
    val toutes = lues + valeurs
    // Gardée si l'écran tourne.
    var choisie by rememberSaveable { mutableStateOf(Rubrique.LECTURE) }
    BoxWithConstraints(modifier.fillMaxSize()) {
        if (maxWidth < LARGEUR_DEUX_VOLETS) {
            CartesRubriques(toutes, null, Modifier.fillMaxSize()) { navigateur.aller(it.route) }
        } else {
            Row(Modifier.fillMaxSize()) {
                CartesRubriques(toutes, choisie, Modifier.weight(0.4f).widthIn(max = 420.dp).fillMaxHeight()) { if (it.aCote) choisie = it else navigateur.aller(it.route) }
                Column(Modifier.weight(0.6f).fillMaxHeight()) {
                    Row(
                        Modifier.widthIn(max = largeurCartes).fillMaxWidth().heightIn(min = 60.dp).padding(start = margeCartes + 4.dp, end = margeCartes - 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(choisie.titre, style = titrePage, color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f).semantics { heading() })
                        choisie.sujetAide?.let { IconeAide({ navigateur.aller(RouteSujetAide(it)) }) }
                    }
                    ContenuRubrique(choisie, navigateur, Modifier.weight(1f))
                }
            }
        }
    }
}

/** La liste : une carte par groupe. `ouverte` : la rubrique montrée à côté (null : la liste est seule). Deux pages au plus sur liseuse. */
@Composable
private fun CartesRubriques(valeurs: Map<Rubrique, ValeurRubrique>, ouverte: Rubrique?, modifier: Modifier, surClic: (Rubrique) -> Unit) {
    ListeAdaptee(GroupeRubriques.entries, { it.name }, modifier, parPage = 2, separateurs = false, remplissage = PaddingValues(top = 4.dp, bottom = 24.dp)) { groupe ->
        // Seule à l'écran, la liste va d'un bord à l'autre, comme l'accueil : pas de vide à droite sur une tablette debout.
        Column {
            groupe.titre?.let { TitreGroupe(it) }
            CartePage {
                for (rubrique in Rubrique.entries.filter { it.groupe == groupe }) {
                    val valeur = valeurs[rubrique]
                    Rangee(
                        rubrique.titre, Modifier.testTag("rangee:${rubrique.name}"), icone = rubrique.icone, valeur = valeur?.texte, attention = valeur?.attention == true,
                        // Celles qui ont leur propre écran gardent leur flèche, même à côté.
                        choisie = if (ouverte != null && rubrique.aCote) rubrique == ouverte else null, surClic = { surClic(rubrique) },
                    )
                }
            }
        }
    }
}

/** Une rubrique seule à l'écran. */
@Composable
fun EcranRubrique(rubrique: Rubrique, navigateur: Navigateur) {
    EcranAvecBarre(
        titre = rubrique.titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:${rubrique.titre}"),
        aide = rubrique.sujetAide?.let { sujet -> { navigateur.aller(RouteSujetAide(sujet)) } },
    ) { ContenuRubrique(rubrique, navigateur) }
}

/** Le contenu d'une rubrique, sans sa barre : des cartes, à la marge de la page. */
@Composable
fun ContenuRubrique(rubrique: Rubrique, navigateur: Navigateur, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxSize().testTag("rubrique:${rubrique.titre}")) {
        when (rubrique) {
            Rubrique.SYNCHRONISATION -> ContenuSynchronisation(navigateur)
            Rubrique.LECTURE -> ContenuLecture()
            Rubrique.TOURNE_PAGE -> ContenuTournePage()
            Rubrique.ANNOTATIONS -> ContenuAnnotations()
            Rubrique.SCENE -> ContenuScene()
            Rubrique.APPARENCE -> ContenuApparence()
            Rubrique.PERIMETRE -> ContenuPerimetre()
            Rubrique.TABLETTE -> ContenuTablette(navigateur)
            Rubrique.A_PROPOS -> ContenuAPropos(navigateur)
            Rubrique.RECUES, Rubrique.AIDE -> Unit
        }
    }
}
