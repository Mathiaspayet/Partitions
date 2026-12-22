package fr.partitions.lecteur.tournepage

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.roundToInt

/*
 * Petits éléments d'écran de réglages, partagés par les modules tourne-page et scène : une carte par
 * rubrique, un interrupteur, un choix, un nombre. En e-ink, rien ne bouge (pas d'interrupteur animé,
 * pas de curseur à glisser : des boutons − et +).
 */

/** Une rubrique de réglages : un titre, une explication courte, puis ses réglages. */
@Composable
internal fun CarteReglages(titre: String, modifier: Modifier = Modifier, explication: String? = null, contenu: @Composable ColumnScope.() -> Unit) {
    val nuancier = LocalNuancier.current
    Surface(
        color = MaterialTheme.colorScheme.surface,
        shape = MaterialTheme.shapes.medium,
        border = androidx.compose.foundation.BorderStroke(nuancier.bordure, if (estEink) MaterialTheme.colorScheme.outline else nuancier.ligne),
        modifier = modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(horizontal = 20.dp, vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(titre, style = MaterialTheme.typography.titleMedium)
            if (explication != null) {
                Text(explication, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            contenu()
        }
    }
}

/** Un réglage oui / non : toute la ligne se touche. */
@Composable
internal fun LigneInterrupteur(
    titre: String,
    coche: Boolean,
    surChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
    explication: String? = null,
    actif: Boolean = true,
    tag: String? = null,
) {
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .toggleable(value = coche, enabled = actif, role = Role.Switch, onValueChange = surChange)
            .then(if (tag != null) Modifier.testTag(tag) else Modifier)
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(Modifier.weight(1f)) {
            Text(titre, style = MaterialTheme.typography.bodyLarge, color = if (actif) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
            if (explication != null) {
                Text(explication, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (estEink) MarqueEink(coche) else Switch(checked = coche, onCheckedChange = null, enabled = actif)
    }
}

/** Case fixe « Oui / Non » du profil e-ink (aucune animation). */
@Composable
private fun MarqueEink(coche: Boolean) {
    val encre = MaterialTheme.colorScheme.onSurface
    Box(
        Modifier
            .width(72.dp)
            .heightIn(min = 36.dp)
            .clip(RoundedCornerShape(4.dp))
            .border(2.dp, encre, RoundedCornerShape(4.dp))
            .then(if (coche) Modifier.background(encre) else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        Text(if (coche) "Oui" else "Non", color = if (coche) Color.White else encre, fontWeight = FontWeight.SemiBold)
    }
}

/** Un choix parmi quelques options (pastilles fixes, sans animation). */
@Composable
internal fun <T> ChoixUnique(
    options: List<T>,
    selection: T,
    libelle: (T) -> String,
    surChoix: (T) -> Unit,
    modifier: Modifier = Modifier,
    explication: (T) -> String? = { null },
    tag: (T) -> String? = { null },
) {
    Column(modifier.fillMaxWidth()) {
        for (option in options) {
            val choisie = option == selection
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 56.dp)
                    .selectable(selected = choisie, role = Role.RadioButton, onClick = { surChoix(option) })
                    .then(tag(option)?.let { Modifier.testTag(it) } ?: Modifier)
                    .padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Pastille(choisie)
                Column(Modifier.weight(1f)) {
                    Text(libelle(option), style = MaterialTheme.typography.bodyLarge)
                    explication(option)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
            }
        }
    }
}

@Composable
private fun Pastille(choisie: Boolean) {
    val encre = if (estEink) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.primary
    Box(Modifier.size(24.dp).border(2.dp, encre, CircleShape), contentAlignment = Alignment.Center) {
        if (choisie) Box(Modifier.size(12.dp).clip(CircleShape).background(encre))
    }
}

/**
 * Un nombre réglable entre `min` et `max` par pas de `pas` : curseur sur tablette, boutons − et + sur
 * liseuse (un curseur qu'on glisse redessinerait l'écran e-ink sans arrêt).
 */
@Composable
internal fun ReglageNombre(
    titre: String,
    valeur: Int,
    min: Int,
    max: Int,
    pas: Int,
    format: (Int) -> String,
    surChange: (Int) -> Unit,
    modifier: Modifier = Modifier,
    explication: String? = null,
    actif: Boolean = true,
    tag: String? = null,
) {
    Column(modifier.fillMaxWidth().then(if (tag != null) Modifier.testTag(tag) else Modifier), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(titre, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
            if (!estEink) Text(format(valeur), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold)
        }
        if (explication != null) Text(explication, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (estEink) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                BoutonSecondaire("−", { surChange((valeur - pas).coerceIn(min, max)) }, actif = actif && valeur > min)
                Text(format(valeur), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center, modifier = Modifier.width(120.dp))
                BoutonSecondaire("+", { surChange((valeur + pas).coerceIn(min, max)) }, actif = actif && valeur < max)
            }
        } else {
            val crans = ((max - min) / pas - 1).coerceAtLeast(0)
            // La forme « valeur + onValueChange » reste la plus simple pour un réglage entier ;
            // Material 3 la marque dépréciée au profit de SliderState, sans changement visible.
            @Suppress("DEPRECATION")
            Slider(
                value = valeur.toFloat(),
                onValueChange = { v -> surChange(((v - min) / pas).roundToInt() * pas + min) },
                valueRange = min.toFloat()..max.toFloat(),
                steps = crans,
                enabled = actif,
            )
        }
    }
}

/** Un texte d'information en petit, sous un réglage. */
@Composable
internal fun NoteReglage(texte: String, modifier: Modifier = Modifier, important: Boolean = false) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyMedium,
        color = if (important) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
        fontWeight = if (important) FontWeight.SemiBold else null,
        modifier = modifier,
    )
}
