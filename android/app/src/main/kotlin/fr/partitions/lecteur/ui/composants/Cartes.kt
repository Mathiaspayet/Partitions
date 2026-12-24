package fr.partitions.lecteur.ui.composants

import androidx.annotation.DrawableRes
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CornerSize
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.ParentDataModifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.titreBloc
import fr.partitions.lecteur.ui.theme.titreGroupe
import fr.partitions.lecteur.ui.theme.titreRangee
import fr.partitions.lecteur.ui.theme.valeurRangee

/*
 * Les briques de toutes les pages : des cartes blanches posées sur la table grise, et dedans des rangées courtes. Une rangée =
 * une icône, un titre, UNE ligne grise au plus, qui dit la valeur actuelle. Pas de phrase d'explication : elle va dans l'aide.
 *
 *     TitreGroupe("Jouer")
 *     Carte(Modifier.padding(horizontal = 16.dp)) {
 *         Rangee("Lecture", icone = R.drawable.ic_page, valeur = "Une page à la fois") { … }
 *         RangeeInterrupteur("Garder l'écran allumé", allume, icone = R.drawable.ic_soleil) { … }
 *         BlocCarte("Pages") { ChoixMenu(options, choisie) { … } }
 *     }
 */

/** Entre deux cartes d'un même groupe, et avant un nouveau groupe. */
val ENTRE_CARTES = 12.dp
val ENTRE_GROUPES = 22.dp

/** Le bord des textes d'une carte, et la place d'une icône : 18, 24, 16. */
private val BORD = 18.dp
private val ICONE = 24.dp
private val APRES_ICONE = 16.dp

/**
 * Vrai directement sur la table grise : un bouton ou un champ blanc s'y voit sans trait. Partout ailleurs (carte, feuille,
 * panneau, dialogue), il lui faut son cadre : c'est donc la valeur par défaut. Posé par les gabarits de page, levé par [Carte].
 */
val LocalSurTable = compositionLocalOf { false }

/** Le trait d'une commande blanche : aucun sur la table, `cadre` ailleurs et toujours sur liseuse. */
internal val cadreCommande: Color?
    @Composable get() = if (LocalSurTable.current && !estEink) null else LocalNuancier.current.cadre

/** Où commence le filet au-dessus et au-dessous d'un élément de carte : sous le texte, jamais sous l'icône. Une rangée ouverte (`plein`) n'en a pas : sa teinte la détache déjà. */
private class DebutFilet(val debut: Dp, val plein: Boolean = false) : ParentDataModifier {
    override fun Density.modifyParentData(parentData: Any?) = this@DebutFilet
}

/** Pour une ligne qui n'est pas une [Rangee] : son filet part de l'aplomb de son texte. */
internal fun Modifier.filetDepuis(debut: Dp): Modifier = then(DebutFilet(debut))

private data class Filet(val x: Dp, val y: Int)

/**
 * Une carte : des [Rangee] et des [BlocCarte] l'un sous l'autre, séparés par des filets qu'elle trace elle-même. Ni cadre ni
 * ombre : le blanc sur la table suffit. Sur liseuse, un cadre noir (`cadre` faux : dans un panneau, qui a déjà le sien). La marge
 * autour est à l'appelant (16 dp au téléphone).
 */
@Composable
fun Carte(modifier: Modifier = Modifier, cadre: Boolean = true, contenu: @Composable () -> Unit) = Tranche(modifier, cadre, haut = true, bas = true, contenu)

/** Une rangée d'une longue liste au doigt : `haut` et `bas` disent si la carte commence et finit avec elle ([ListeEnCartes]). */
@Composable
internal fun Tranche(modifier: Modifier = Modifier, cadre: Boolean = true, haut: Boolean, bas: Boolean, contenu: @Composable () -> Unit) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val droit = CornerSize(0.dp)
    val forme = LocalFormes.current.carte.let { f ->
        if (haut && bas) f else f.copy(if (haut) f.topStart else droit, if (haut) f.topEnd else droit, if (bas) f.bottomEnd else droit, if (bas) f.bottomStart else droit)
    }
    // Écrits en plaçant, lus en dessinant : une rangée qui s'en va ou qui grandit déplace son filet sans rien recomposer.
    var filets by remember { mutableStateOf(emptyList<Filet>()) }
    CompositionLocalProvider(LocalSurTable provides false, LocalContentColor provides schema.onSurface) {
        Layout(
            contenu,
            modifier.fillMaxWidth().clip(forme).background(schema.surface)
                .then(if (estEink && cadre) Modifier.border(n.bordure, n.cadre, forme) else Modifier)
                .drawWithContent {
                    drawContent()
                    val trait = n.bordure.toPx()
                    for (f in filets) drawRect(n.ligne, Offset(f.x.toPx(), f.y.toFloat()), Size(size.width - f.x.toPx(), trait))
                },
        ) { mesurables, contraintes ->
            val places = mesurables.map { it.measure(contraintes.copy(minHeight = 0, maxHeight = Constraints.Infinity)) }
            val traces = mutableListOf<Filet>()
            var y = 0
            var avant: DebutFilet? = null
            mesurables.forEachIndexed { i, m ->
                // Une rangée cachée (`AnimatedVisibility`) n'a pas de filet.
                if (places[i].height == 0) return@forEachIndexed
                val ici = m.parentData as? DebutFilet ?: DebutFilet(BORD)
                if (avant == null && !haut && !ici.plein) traces += Filet(ici.debut, 0)
                avant?.let { if (!it.plein && !ici.plein) traces += Filet(minOf(it.debut, ici.debut), y) }
                avant = ici
                y += places[i].height
            }
            layout(contraintes.maxWidth, y.coerceAtLeast(contraintes.minHeight)) {
                filets = traces
                var haut = 0
                for (p in places) {
                    p.placeRelative(0, haut)
                    haut += p.height
                }
            }
        }
    }
}

/** Le titre d'un groupe, au-dessus de sa carte. Le premier groupe d'une page n'en a pas. */
@Composable
fun TitreGroupe(texte: String, modifier: Modifier = Modifier) {
    Text(
        texte, style = titreGroupe, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier.padding(start = margeCartes + 4.dp, end = margeCartes + 4.dp, top = ENTRE_GROUPES, bottom = 8.dp).semantics { heading() },
    )
}

/**
 * Une rangée de carte. `valeur` : UNE ligne, la valeur actuelle (« Une page à la fois »), jamais une explication ; sur deux
 * lignes seulement si elle demande quelque chose (`attention`) ; une de plus si le texte est agrandi.
 *
 * - `surClic` : toute la rangée se touche, avec un chevron si `fin` ne met rien d'autre à sa place ;
 * - `debut` : à la place de l'icône (le carré d'une formation, une page), large de `largeurDebut` ;
 * - `dessous` : sous la valeur, à l'aplomb du titre (les boutons d'une partition reçue) ; `lignes` : 2 si la valeur est une date et un lieu, ou dit quel bouton fait quoi ;
 * - `choisie` : une entrée parmi d'autres (la liste de gauche sur grand écran) ; ouverte, elle prend la teinte. `role` dit alors ce que c'est.
 */
@Composable
fun Rangee(
    titre: String,
    modifier: Modifier = Modifier,
    @DrawableRes icone: Int? = null,
    valeur: String? = null,
    attention: Boolean = false,
    actif: Boolean = true,
    choisie: Boolean? = null,
    debut: (@Composable () -> Unit)? = null,
    largeurDebut: Dp = ICONE,
    fin: (@Composable () -> Unit)? = null,
    dessous: (@Composable ColumnScope.() -> Unit)? = null,
    lignes: Int = 1,
    role: Role = Role.Tab,
    surClic: (() -> Unit)? = null,
) {
    val schema = MaterialTheme.colorScheme
    val ouverte = choisie == true
    val fond = if (!ouverte) Modifier else Modifier.background(if (estEink) schema.onSurface else schema.primaryContainer)
    val geste = when {
        surClic == null -> Modifier
        choisie != null -> Modifier.selectable(ouverte, enabled = actif, role = role, onClick = surClic)
        else -> Modifier.clickable(enabled = actif, role = Role.Button, onClick = surClic)
    }
    val encre = when {
        !actif -> LocalNuancier.current.discret
        !ouverte -> schema.onSurface
        estEink -> schema.surface
        else -> schema.onPrimaryContainer
    }
    val encreValeur = when {
        ouverte && estEink -> schema.surface
        attention && actif -> LocalNuancier.current.attention
        else -> schema.onSurfaceVariant
    }
    Row(
        modifier.then(DebutFilet(if (icone != null || debut != null) BORD + largeurDebut + APRES_ICONE else BORD, plein = ouverte))
            .fillMaxWidth().then(fond).then(geste)
            .heightIn(min = if (valeur != null) 68.dp else 60.dp)
            .padding(start = BORD, end = 16.dp, top = 11.dp, bottom = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(APRES_ICONE),
    ) {
        when {
            debut != null -> debut()
            icone != null -> Icon(painterResource(icone), contentDescription = null, tint = encre, modifier = Modifier.size(ICONE))
        }
        Column(Modifier.weight(1f)) {
            Text(titre, style = titreRangee, color = encre, maxLines = 3, overflow = TextOverflow.Ellipsis)
            if (valeur != null) {
                Text(valeur, style = valeurRangee, color = encreValeur, maxLines = if (LocalDensity.current.fontScale > 1.15f) lignes + 1 else if (attention) maxOf(lignes, 2) else lignes, overflow = TextOverflow.Ellipsis)
            }
            dessous?.invoke(this)
        }
        when {
            fin != null -> fin()
            surClic != null -> Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = if (ouverte) encre else LocalNuancier.current.discret, modifier = Modifier.size(20.dp))
        }
    }
}

/** Un réglage oui / non : toute la rangée se touche. `valeur` : seulement si, sans elle, on se tromperait ; `lignes` : comme [Rangee]. */
@Composable
fun RangeeInterrupteur(
    titre: String,
    coche: Boolean,
    modifier: Modifier = Modifier,
    @DrawableRes icone: Int? = null,
    valeur: String? = null,
    actif: Boolean = true,
    lignes: Int = 1,
    surChange: (Boolean) -> Unit,
) {
    Rangee(
        titre,
        modifier.toggleable(value = coche, enabled = actif, role = Role.Switch, onValueChange = surChange),
        icone = icone, valeur = valeur, actif = actif, lignes = lignes, fin = { Interrupteur(coche, actif = actif) },
    )
}

/**
 * Un réglage qui a besoin de place : son titre, puis sa commande dessous ([ChoixMenu], [ChoixSegments], un curseur, des
 * boutons). `aide` : une ligne sous la commande (« Original »), rarement utile.
 */
@Composable
fun BlocCarte(titre: String? = null, modifier: Modifier = Modifier, aide: String? = null, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.then(DebutFilet(BORD)).fillMaxWidth().padding(start = BORD, end = 16.dp, top = 15.dp, bottom = 16.dp)) {
        if (titre != null) {
            Text(titre, style = titreBloc, modifier = Modifier.padding(bottom = 10.dp).semantics { heading() })
        }
        contenu()
        if (aide != null) Text(aide, style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 8.dp))
    }
}

private const val DUREE_INTERRUPTEUR_MS = 150

/** L'interrupteur, sans geste : c'est la rangée qui se touche ([RangeeInterrupteur]). Sur liseuse, « Oui » ou « Non » en toutes lettres. */
@Composable
fun Interrupteur(coche: Boolean, modifier: Modifier = Modifier, actif: Boolean = true) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    if (estEink) {
        val encre = if (actif) schema.onSurface else n.discret
        val forme = LocalFormes.current.bouton
        Box(
            modifier.widthIn(min = 68.dp).background(if (coche) encre else schema.surface, forme).border(n.bordure, encre, forme).padding(horizontal = 12.dp, vertical = 6.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(if (coche) "Oui" else "Non", style = MaterialTheme.typography.labelLarge, color = if (coche) schema.surface else encre)
        }
        return
    }
    val couleur = when {
        coche && actif -> schema.primary
        coche -> schema.primary.copy(alpha = 0.4f)
        actif -> n.bordFort
        else -> n.cadre
    }
    val fond by animateColorAsState(couleur, tween(DUREE_INTERRUPTEUR_MS), label = "interrupteur")
    val x by animateDpAsState(if (coche) 24.dp else 4.dp, tween(DUREE_INTERRUPTEUR_MS), label = "interrupteur")
    val rond = LocalFormes.current.puce
    Box(modifier.size(52.dp, 32.dp).background(fond, rond), contentAlignment = Alignment.CenterStart) {
        Box(Modifier.offset { IntOffset(x.roundToPx(), 0) }.size(24.dp).background(schema.surface, rond))
    }
}
