package fr.partitions.lecteur.ui.reglages

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.aide.BoutonAide
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteReglagesScene
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Les rubriques des réglages (§12.4). « Mode scène » ouvre l'écran du module scène ; les autres
 * s'affichent dans l'écran des réglages. `sujetAide` : la page d'aide du bouton « ? ».
 */
enum class Rubrique(val titre: String, val sujetAide: String?) {
    AFFICHAGE("Affichage", "reglages-tablette"),
    TOURNE_PAGE("Tourne-page", "pedale"),
    ANNOTATIONS("Annotations", "annotations"),
    SCENE("Mode scène", "scene"),
    SYNCHRONISATION("Synchronisation", "tablettes"),
    TABLETTE("Tablette", "tablette-pleine"),
    A_PROPOS("À propos", "mise-a-jour"),
}

/** Le résumé affiché sous chaque rubrique, d'après les réglages actuels. */
fun resumeRubrique(rubrique: Rubrique, r: ReglagesAppareil, versionNom: String, autres: Int? = null): String = when (rubrique) {
    Rubrique.AFFICHAGE -> TextesAffichage.resume(r)
    Rubrique.TOURNE_PAGE -> resumeTournePage(r)
    Rubrique.ANNOTATIONS -> resumeAnnotations(r, autres)
    Rubrique.SCENE -> buildList {
        add(if (r.nePasDerangerEnScene) "« Ne pas déranger » en scène" else "Notifications laissées en scène")
        if (r.epinglageEnScene) add("écran épinglé")
        if (r.pedaleSeulementEnScene) add("pédale seulement")
    }.joinToString(" · ")
    Rubrique.SYNCHRONISATION -> "Gardées : " + TextesPerimetre.libelle(r.perimetre).replaceFirstChar { it.lowercase() }
    Rubrique.TABLETTE -> "Place utilisée, libérer de la place, effacer les données"
    Rubrique.A_PROPOS -> "Version $versionNom, aide"
}

/** Largeur à partir de laquelle la liste des rubriques et la rubrique choisie sont côte à côte. */
private val LARGEUR_DEUX_VOLETS = 900.dp

/**
 * Les réglages de la tablette (§12.4) : chaque étape du premier lancement (sauf l'appairage) s'y
 * retrouve. Sur un grand écran en paysage, la liste des rubriques à gauche et la rubrique choisie à
 * droite ; sur un écran étroit (et sur la liseuse en portrait), la liste puis la rubrique en plein écran.
 */
@Composable
fun EcranReglages(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val titre = stringResource(R.string.reglages_titre)
    // La rubrique ouverte (gardée si l'écran tourne).
    var choisie by rememberSaveable { mutableStateOf<String?>(null) }

    fun ouvrir(rubrique: Rubrique) {
        if (rubrique == Rubrique.SCENE) navigateur.aller(RouteReglagesScene) else choisie = rubrique.name
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val deuxVolets = maxWidth >= LARGEUR_DEUX_VOLETS
        val ouverte = choisie?.let { Rubrique.valueOf(it) } ?: if (deuxVolets) Rubrique.AFFICHAGE else null
        if (!deuxVolets && ouverte != null) BackHandler { choisie = null }
        val aide = ouverte?.sujetAide
        EcranAvecBarre(
            titre = if (!deuxVolets && ouverte != null) ouverte.titre else titre,
            sousTitre = if (!deuxVolets && ouverte != null) titre else null,
            retour = if (!deuxVolets && ouverte != null) ({ choisie = null }) else navigateur::retour,
            modifier = Modifier.testTag("ecran:$titre"),
            actions = { BoutonAide(navigateur, aide) },
        ) {
            if (deuxVolets) {
                Row(Modifier.fillMaxSize()) {
                    ListeRubriques(r, conteneur.versionNom, ouverte, Modifier.width(360.dp).fillMaxHeight(), ::ouvrir)
                    VerticalDivider(color = LocalNuancier.current.ligne)
                    Box(Modifier.weight(1f).fillMaxHeight()) { ContenuRubrique(ouverte ?: Rubrique.AFFICHAGE, navigateur) }
                }
            } else if (ouverte == null) {
                ListeRubriques(r, conteneur.versionNom, null, Modifier.fillMaxSize(), ::ouvrir)
            } else {
                ContenuRubrique(ouverte, navigateur)
            }
        }
    }
}

/** Le contenu d'une rubrique (sauf « Mode scène », qui a son propre écran). */
@Composable
fun ContenuRubrique(rubrique: Rubrique, navigateur: Navigateur, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxSize().testTag("rubrique:${rubrique.titre}")) {
        when (rubrique) {
            Rubrique.AFFICHAGE -> ContenuAffichage()
            Rubrique.TOURNE_PAGE -> ContenuTournePage(navigateur)
            Rubrique.ANNOTATIONS -> ContenuAnnotations()
            Rubrique.SCENE -> Unit
            Rubrique.SYNCHRONISATION -> ContenuSynchronisation(navigateur)
            Rubrique.TABLETTE -> ContenuTablette(navigateur)
            Rubrique.A_PROPOS -> ContenuAPropos(navigateur)
        }
    }
}

/** La liste des rubriques, chacune avec un résumé de ses réglages. Elle tient sur une page, même en e-ink. */
@Composable
private fun ListeRubriques(r: ReglagesAppareil, versionNom: String, ouverte: Rubrique?, modifier: Modifier, surClic: (Rubrique) -> Unit) {
    val autres = nombreAutresComptes()
    val defilement = if (estEink) Modifier else Modifier.verticalScroll(rememberScrollState())
    Column(modifier.then(defilement).padding(vertical = 4.dp)) {
        for (rubrique in Rubrique.entries) {
            LigneRubrique(rubrique.titre, resumeRubrique(rubrique, r, versionNom, autres), rubrique == ouverte) { surClic(rubrique) }
            HorizontalDivider(color = LocalNuancier.current.ligne)
        }
    }
}

@Composable
private fun LigneRubrique(titre: String, resume: String, choisie: Boolean, surClic: () -> Unit) {
    val fond = if (choisie) LocalNuancier.current.accentFond else MaterialTheme.colorScheme.background
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 72.dp)
            .background(fond)
            .semantics { selected = choisie }
            .clickable(role = Role.Button, onClick = surClic)
            .padding(horizontal = 24.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(titre, style = MaterialTheme.typography.titleMedium, fontWeight = if (choisie) FontWeight.Bold else FontWeight.Medium)
            Text(resume, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text("›", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 12.dp))
    }
}
