package fr.partitions.lecteur.ui.composants

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.segmentChoisi
import fr.partitions.lecteur.ui.theme.texteBouton
import fr.partitions.lecteur.ui.theme.texteChoix
import fr.partitions.lecteur.ui.theme.valeurRangee

/*
 * Choisir dans une liste fermée : [ChoixSegments] pour deux ou trois mots courts, [ChoixMenu] au-delà. Jamais une colonne de
 * boutons ronds avec une phrase chacun.
 */

/** Une option d'un choix. `detail` : une ligne dans le menu ouvert, si le nom seul ne suffit pas. */
data class Option<T>(val valeur: T, val libelle: String, val detail: String? = null, val tag: String? = null, @DrawableRes val icone: Int? = null)

/**
 * Le choix parmi trois options et plus : le bouton dit la valeur actuelle, le menu s'ouvre dessous, l'option choisie cochée.
 * Sur liseuse, un panneau bordé posé d'un coup ([Feuille]). `description` : ce qu'on règle, pour TalkBack (« Pages »), si le
 * titre du bloc ne le dit pas déjà.
 */
@Composable
fun <T> ChoixMenu(options: List<Option<T>>, choisi: T, modifier: Modifier = Modifier, @DrawableRes icone: Int? = null, description: String? = null, actif: Boolean = true, surChoix: (T) -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.bouton
    val option = options.firstOrNull { it.valeur == choisi }
    var ouvert by remember { mutableStateOf(false) }
    var largeur by remember { mutableIntStateOf(0) }
    Box(modifier) {
        Row(
            Modifier.fillMaxWidth().onSizeChanged { largeur = it.width }
                .then(cadreCommande?.let { Modifier.border(n.bordure, it, forme) } ?: Modifier).clip(forme).background(schema.surface)
                .clickable(enabled = actif, role = Role.DropdownList) { ouvert = true }
                .then(if (description != null) Modifier.semantics {
                    contentDescription = description
                    stateDescription = option?.libelle.orEmpty()
                } else Modifier)
                .heightIn(min = if (estEink) 56.dp else 48.dp).padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            val dessin = option?.icone ?: icone
            if (dessin != null) Icon(painterResource(dessin), contentDescription = null, tint = schema.onSurfaceVariant, modifier = Modifier.size(21.dp))
            Text(
                option?.libelle.orEmpty(), style = texteBouton,
                color = if (actif) schema.onSurface else n.discret, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
            )
            Icon(painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = null, tint = schema.onSurfaceVariant, modifier = Modifier.size(20.dp))
        }
        if (!ouvert) return@Box
        val contenu: @Composable () -> Unit = {
            Column(Modifier.selectableGroup()) {
                for (o in options) {
                    EntreeMenu(o.libelle, o.valeur == choisi, if (o.tag != null) Modifier.testTag(o.tag) else Modifier, o.icone, o.detail) {
                        ouvert = false
                        surChoix(o.valeur)
                    }
                }
            }
        }
        if (estEink) {
            Feuille({ ouvert = false }, contenu = contenu)
        } else {
            // Un menu de Material : il s'accroche au bouton et se replie au-dessus s'il manque de place.
            DropdownMenu(
                expanded = true, onDismissRequest = { ouvert = false }, offset = DpOffset(0.dp, 6.dp),
                modifier = Modifier.width(with(LocalDensity.current) { largeur.toDp() }),
                shape = LocalFormes.current.menu, containerColor = schema.surface, border = BorderStroke(0.75.dp, n.cadre),
            ) { contenu() }
        }
    }
}

/** Une entrée d'un menu ouvert : choisie, elle est cochée et prend la teinte (noire sur liseuse). */
@Composable
fun EntreeMenu(libelle: String, choisie: Boolean, modifier: Modifier = Modifier, @DrawableRes icone: Int? = null, detail: String? = null, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val encre = when {
        !choisie -> schema.onSurface
        estEink -> schema.surface
        else -> schema.onPrimaryContainer
    }
    val fond = if (!choisie) schema.surface else if (estEink) schema.onSurface else schema.primaryContainer
    Row(
        modifier.fillMaxWidth().background(fond).selectable(choisie, role = Role.RadioButton, onClick = surClic)
            .heightIn(min = if (estEink) 56.dp else 50.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (icone != null) Icon(painterResource(icone), contentDescription = null, tint = if (choisie) encre else schema.onSurfaceVariant, modifier = Modifier.size(21.dp))
        Column(Modifier.weight(1f)) {
            Text(libelle, style = MaterialTheme.typography.bodyLarge.copy(lineHeight = 21.sp), fontWeight = if (choisie) Graisses.FORT else null, color = encre)
            if (detail != null) Text(detail, style = valeurRangee, color = if (choisie && estEink) encre else schema.onSurfaceVariant)
        }
        // Sa place est gardée sur les autres : les noms ne changent pas de largeur.
        Box(Modifier.size(20.dp)) {
            if (choisie) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = encre)
        }
    }
}

/** Un choix unique dont toutes les réponses se voient, une par rangée (le premier lancement) : la choisie est teintée et cochée. */
@Composable
fun RangeeChoix(titre: String, choisie: Boolean, modifier: Modifier = Modifier, @DrawableRes icone: Int? = null, valeur: String? = null, surClic: () -> Unit) = Rangee(
    titre, modifier, icone = icone, valeur = valeur, choisie = choisie, role = Role.RadioButton, surClic = surClic,
    fin = {
        val schema = MaterialTheme.colorScheme
        if (choisie) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = if (estEink) schema.surface else schema.onPrimaryContainer, modifier = Modifier.size(22.dp))
    },
)

/**
 * Le choix entre deux ou trois mots courts, tous visibles. Trop longs pour tenir côte à côte (texte agrandi), ils passent
 * l'un sous l'autre : aucun mot n'est coupé.
 */
@Composable
fun <T> ChoixSegments(options: List<Option<T>>, choisi: T, modifier: Modifier = Modifier, actif: Boolean = true, surChoix: (T) -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val formes = LocalFormes.current
    val cadre = if (estEink) Modifier.clip(formes.bouton).background(n.creux).border(n.bordure, n.cadre, formes.bouton) else Modifier.background(n.creux, formes.bouton)
    RangeePartagee(modifier.fillMaxWidth().then(cadre).padding(horizontal = 2.dp).selectableGroup(), empiler = true) {
        for (o in options) {
            val oui = o.valeur == choisi
            Box(
                Modifier.selectable(oui, enabled = actif, role = Role.RadioButton, onClick = { surChoix(o.valeur) })
                    .then(if (o.tag != null) Modifier.testTag(o.tag) else Modifier)
                    // Le segment fait 42 dp de haut, la zone touchable 50 (56 sur liseuse).
                    .padding(horizontal = 2.dp, vertical = 4.dp)
                    .then(if (oui) Modifier.segmentChoisi() else Modifier)
                    .heightIn(min = if (estEink) 48.dp else 42.dp).padding(horizontal = 10.dp, vertical = 8.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    o.libelle, style = texteChoix, textAlign = TextAlign.Center, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    fontWeight = if (oui) Graisses.SECTION else Graisses.BOUTON,
                    color = when {
                        !actif -> n.discret
                        oui -> if (estEink) schema.surface else schema.onSurface
                        else -> if (estEink) schema.onSurface else schema.onSurfaceVariant
                    },
                )
            }
        }
    }
}

/**
 * Des cases de même largeur sur toute la rangée ; si un mot n'y tient plus (« Formations » à 130 % sur un petit téléphone),
 * chacune prend la largeur de son texte et sa part du reste. S'ils ne tiennent même plus ainsi : `empiler` les met l'un sous
 * l'autre, sinon les cases restent égales. Toutes ont la même hauteur.
 */
@Composable
internal fun RangeePartagee(modifier: Modifier = Modifier, empiler: Boolean = false, contenu: @Composable () -> Unit) {
    Layout(contenu, modifier) { mesurables, contraintes ->
        if (mesurables.isEmpty()) return@Layout layout(contraintes.minWidth, contraintes.minHeight) {}
        val total = contraintes.maxWidth
        val egale = total / mesurables.size
        val naturelles = mesurables.map { it.maxIntrinsicWidth(Constraints.Infinity) }
        val minimales = naturelles.map { maxOf(it, 48.dp.roundToPx()) }
        val reste = (total - minimales.sum()) / minimales.size
        val largeurs = if (naturelles.all { it <= egale } || reste < 0) naturelles.map { egale } else minimales.map { it + reste }
        if (empiler && reste < 0) {
            val places = mesurables.map { it.measure(Constraints(minWidth = total, maxWidth = total)) }
            return@Layout layout(total, places.sumOf { it.height }) {
                var y = 0
                for (p in places) {
                    p.placeRelative(0, y)
                    y += p.height
                }
            }
        }
        val hauteur = maxOf(contraintes.minHeight, mesurables.zip(largeurs).maxOf { (m, l) -> m.minIntrinsicHeight(l) }).coerceAtMost(contraintes.maxHeight)
        val places = mesurables.zip(largeurs).map { (m, l) -> m.measure(Constraints.fixed(l, hauteur)) }
        layout(total, hauteur) {
            var x = (total - largeurs.sum()) / 2
            for (p in places) {
                p.placeRelative(x, 0)
                x += p.width
            }
        }
    }
}

/** Un filtre au-dessus d'une liste (« Tous », « Favoris ») : 40 dp de haut à l'écran, 48 sous le doigt (56 sur liseuse, où le choix est noir). */
@Composable
fun Puce(texte: String, choisie: Boolean, modifier: Modifier = Modifier, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.segment
    val (fond, encre) = when {
        !choisie -> schema.surface to schema.onSurface
        estEink -> schema.onSurface to schema.surface
        else -> schema.primaryContainer to schema.onPrimaryContainer
    }
    val cadre = cadreCommande?.takeIf { estEink || !choisie }
    Box(
        modifier.clip(forme).selectable(choisie, role = Role.RadioButton, onClick = surClic).minimumInteractiveComponentSize().padding(vertical = 4.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            texte,
            style = MaterialTheme.typography.labelLarge,
            fontWeight = if (choisie) Graisses.FORT else Graisses.CHOIX,
            color = encre,
            maxLines = 1,
            softWrap = false,
            modifier = Modifier.background(fond, forme).then(cadre?.let { Modifier.border(n.bordure, it, forme) } ?: Modifier).padding(horizontal = 14.dp, vertical = 10.dp),
        )
    }
}
