package fr.partitions.lecteur.ui.bibliotheque

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.paneTitle
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.regles.Normalisation
import kotlin.math.roundToInt

/** Les mots qui ne donnent pas de lettre au sigle, en plus des articles du rangement. */
private val MOTS_DE_LIAISON = Normalisation.ARTICLES + setOf("de", "du", "d", "et", "en", "au", "aux")

/**
 * Le sigle d'une formation, dans son carré de couleur, le même que sur le site (`web/repertoire.py`) : les initiales des
 * deux premiers mots qui comptent (« Harmonie de démonstration » → HD) ; un seul mot : ses deux premières lettres
 * (« Quintette » → QU).
 */
fun sigleFormation(nom: String): String {
    val tous = Normalisation.normaliser(nom).split(' ').filter { it.isNotEmpty() }
    val mots = tous.filter { it !in MOTS_DE_LIAISON }.ifEmpty { tous }
    return (if (mots.size > 1) mots.take(2).joinToString("") { it.take(1) } else mots.joinToString("").take(2)).uppercase()
}

/** « 12 morceaux ». */
@Composable
internal fun nombreMorceaux(nombre: Int): String = pluralStringResource(R.plurals.accueil_nb_morceaux, nombre, nombre)

/**
 * Le carré coloré d'une formation, avec son sigle : on la reconnaît sans lire son nom. Sur liseuse, un carré
 * noir et blanc. Le nom est toujours écrit à côté : TalkBack ne lit pas le sigle.
 */
@Composable
fun CarreFormation(formation: Formation, taille: Dp, modifier: Modifier = Modifier) {
    val schema = MaterialTheme.colorScheme
    val fond = if (estEink) schema.surface else formation.couleur?.let { lireCouleur(it) } ?: schema.primary
    // Une formation peut avoir une couleur claire (jaune) : le plus lisible du blanc et de l'encre, comme sur le site.
    val clair = fond.luminance() + 0.05f
    val encre = if (estEink || clair / 0.05f > 1.05f / clair) schema.onSurface else Color.White
    val forme = LocalFormes.current.carre
    // La lettre suit le carré, pas la taille de texte d'Android : agrandie, elle en sortirait.
    val lettre = with(LocalDensity.current) { (taille * 0.38f).toSp() }
    Box(
        modifier.size(taille).background(fond, forme)
            .then(if (estEink) Modifier.border(LocalNuancier.current.bordure, schema.onSurface, forme) else Modifier)
            .clearAndSetSemantics {},
        contentAlignment = Alignment.Center,
    ) {
        Text(sigleFormation(formation.nom), style = MaterialTheme.typography.labelLarge.copy(fontSize = lettre, lineHeight = lettre), fontWeight = FontWeight.Bold, color = encre, maxLines = 1)
    }
}

private const val DUREE_MS = 200

/**
 * Le choix d'une formation, en bas de l'écran : les miennes, puis les autres, avec leur nombre de morceaux. Dans
 * l'écran lui-même, jamais une fenêtre surgissante (elle doit pouvoir s'ouvrir en scène, §12.10). Toucher à côté,
 * « Retour » ou tirer la poignée vers le bas la referme.
 *
 * Sur liseuse, un panneau bordé posé d'un coup au-dessus de la barre : ni voile ni glissement (§12.9).
 */
@Composable
fun FeuilleFormations(
    ouverte: Boolean,
    formations: List<FormationAccueil>,
    choisie: String?,
    surChoix: (String) -> Unit,
    surFermer: () -> Unit,
    modifier: Modifier = Modifier,
) {
    BackHandler(enabled = ouverte, onBack = surFermer)
    if (estEink) {
        if (ouverte) {
            Box(modifier.fillMaxSize()) {
                Voile(Color.Transparent, surFermer)
                BoxWithConstraints(Modifier.fillMaxSize().padding(bottom = hauteurBarreBas).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top)).padding(12.dp), contentAlignment = Alignment.BottomCenter) {
                    Surface(
                        shape = LocalFormes.current.menu,
                        border = BorderStroke(LocalNuancier.current.bordure, LocalNuancier.current.bordFort),
                        modifier = Modifier.widthIn(max = LARGEUR_MAX).fillMaxWidth().heightIn(max = maxHeight),
                    ) {
                        ListeFormations(formations, choisie, surChoix, Modifier.padding(vertical = 12.dp))
                    }
                }
            }
        }
        return
    }
    Box(modifier.fillMaxSize()) {
        AnimatedVisibility(ouverte, enter = fadeIn(tween(DUREE_MS)), exit = fadeOut(tween(DUREE_MS))) { Voile(LocalNuancier.current.voile, surFermer) }
        AnimatedVisibility(
            ouverte,
            enter = slideInVertically(tween(DUREE_MS)) { it },
            exit = slideOutVertically(tween(DUREE_MS)) { it },
        ) {
            BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
                var glisse by remember { mutableFloatStateOf(0f) }
                val seuil = with(LocalDensity.current) { 64.dp.toPx() }
                Surface(
                    shape = LocalFormes.current.feuille,
                    modifier = Modifier.offset { IntOffset(0, glisse.roundToInt()) }.widthIn(max = LARGEUR_MAX).fillMaxWidth()
                        // Un bout de la page reste visible au-dessus : on voit qu'on peut y revenir.
                        .heightIn(max = max(maxHeight - 72.dp, 240.dp)),
                ) {
                    Column(
                        Modifier.draggable(
                            rememberDraggableState { glisse = (glisse + it).coerceAtLeast(0f) },
                            Orientation.Vertical,
                            onDragStopped = { if (glisse > seuil) surFermer() else glisse = 0f },
                        ).windowInsetsPadding(WindowInsets.safeDrawing),
                    ) {
                        Box(Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 6.dp), contentAlignment = Alignment.Center) {
                            Poignee()
                        }
                        ListeFormations(formations, choisie, surChoix, Modifier.padding(bottom = 12.dp))
                    }
                }
            }
        }
    }
}

/** Sur un écran large, la feuille ne s'étire pas : le nombre resterait loin du nom. */
private val LARGEUR_MAX = 560.dp

/** Ce qui est derrière la feuille : le toucher la referme. */
@Composable
private fun Voile(couleur: Color, surFermer: () -> Unit) {
    val dit = stringResource(R.string.accueil_fermer_choix)
    Box(
        Modifier.fillMaxSize().background(couleur)
            .clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = dit, role = Role.Button, onClick = surFermer)
            .semantics { contentDescription = dit }
            .testTag("voile-formations"),
    )
}

@Composable
private fun ListeFormations(formations: List<FormationAccueil>, choisie: String?, surChoix: (String) -> Unit, modifier: Modifier = Modifier) {
    val titre = stringResource(R.string.accueil_choisir_formation)
    val (miennes, autres) = formations.partition { it.mienne }
    Column(modifier.fillMaxWidth().semantics { paneTitle = titre }.testTag("feuille-formations")) {
        Text(titre, style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { heading() })
        Column(defilementVertical().selectableGroup()) {
            for (f in miennes) LigneFormation(f, f.formation.uuid == choisie) { surChoix(f.formation.uuid) }
            // Le titre du groupe ne sert que s'il y a deux groupes.
            if (autres.isNotEmpty() && miennes.isNotEmpty()) {
                TitreGroupe(stringResource(R.string.bibliotheque_autres_formations), Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 4.dp))
            }
            for (f in autres) LigneFormation(f, f.formation.uuid == choisie) { surChoix(f.formation.uuid) }
        }
    }
}

@Composable
private fun LigneFormation(f: FormationAccueil, choisie: Boolean, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val dit = nombreMorceaux(f.nbEnCours)
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (choisie) LocalNuancier.current.accentFond else schema.surface)
            .clickable(role = Role.Button, onClick = surClic)
            .semantics { selected = choisie }
            .heightIn(min = 56.dp)
            .padding(horizontal = 16.dp, vertical = 8.dp)
            // Le même repère que dans la colonne : c'est la même rubrique.
            .testTag("rubrique:" + Rubriques.formation(f.formation.uuid)),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        CarreFormation(f.formation, 40.dp)
        Column(Modifier.weight(1f)) {
            Text(
                f.formation.nom,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = if (choisie) FontWeight.Bold else FontWeight.Medium,
                color = if (choisie) schema.primary else schema.onSurface,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (f.mienne) {
                Text(f.mesPupitres.joinToString(", ") { it.libelle }, style = MaterialTheme.typography.bodyMedium, color = schema.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
        Text(f.nbEnCours.toString(), style = MaterialTheme.typography.bodyMedium, color = schema.onSurfaceVariant, modifier = Modifier.semantics { contentDescription = dit })
        // Sa place est gardée sur les autres lignes : les nombres restent alignés.
        Box(Modifier.size(24.dp)) {
            if (choisie) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = schema.primary)
        }
    }
}
