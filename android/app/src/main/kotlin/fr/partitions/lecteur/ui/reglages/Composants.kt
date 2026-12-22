package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Les briques des écrans de réglages : un réglage = un titre, une phrase qui explique, et la commande.
 * En e-ink, aucune animation : interrupteurs et boutons radio sont dessinés fixes (pas de glissement).
 */

/** Un bloc de réglages (une ligne de la liste ; en e-ink, les blocs se tournent par pages). */
class Bloc(val cle: String, val contenu: @Composable () -> Unit)

/** La liste des blocs d'une rubrique : défilement sur tablette classique, pages sur liseuse. */
@Composable
fun Blocs(blocs: List<Bloc>, modifier: Modifier = Modifier, parPageEink: Int = 3) {
    ListeAdaptee(
        elements = blocs,
        cle = { it.cle },
        modifier = modifier,
        parPage = parPageEink,
        remplissage = PaddingValues(bottom = 16.dp),
    ) { it.contenu() }
}

/** Titre et explication d'un groupe de réglages. */
@Composable
fun EnTeteBloc(titre: String, explication: String? = null) {
    Column(Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 16.dp, bottom = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(titre, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        if (explication != null) {
            Text(explication, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.widthIn(max = 720.dp))
        }
    }
}

/** Un texte d'information dans un bloc (état, estimation…). */
@Composable
fun TexteBloc(texte: String, modifier: Modifier = Modifier, important: Boolean = false) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyMedium,
        color = if (important) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurface,
        fontWeight = if (important) FontWeight.SemiBold else FontWeight.Normal,
        modifier = modifier.padding(horizontal = 24.dp, vertical = 4.dp).widthIn(max = 720.dp),
    )
}

/** L'interrupteur : Material sur tablette classique, une case fixe « Oui / Non » en e-ink. */
@Composable
fun Interrupteur(coche: Boolean, modifier: Modifier = Modifier) {
    if (!estEink) {
        Switch(checked = coche, onCheckedChange = null, modifier = modifier)
    } else {
        val encre = MaterialTheme.colorScheme.onSurface
        Box(
            modifier
                .widthIn(min = 64.dp)
                .border(2.dp, encre, RoundedCornerShape(16.dp))
                .background(if (coche) encre else MaterialTheme.colorScheme.surface, RoundedCornerShape(16.dp))
                .padding(horizontal = 12.dp, vertical = 4.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                if (coche) "Oui" else "Non",
                style = MaterialTheme.typography.labelLarge,
                color = if (coche) MaterialTheme.colorScheme.surface else encre,
            )
        }
    }
}

/** Un réglage oui / non : toute la ligne se touche. */
@Composable
fun LigneInterrupteur(titre: String, detail: String?, coche: Boolean, actif: Boolean = true, surChange: (Boolean) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .toggleable(value = coche, enabled = actif, role = Role.Switch, onValueChange = surChange)
            .padding(horizontal = 24.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(titre, style = MaterialTheme.typography.bodyLarge, color = if (actif) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.discret)
            if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Interrupteur(coche)
    }
}

/** Le rond d'un choix unique : Material sur tablette classique, dessiné fixe en e-ink. */
@Composable
private fun Rond(choisi: Boolean) {
    if (!estEink) {
        RadioButton(selected = choisi, onClick = null)
    } else {
        val encre = MaterialTheme.colorScheme.onSurface
        Box(Modifier.size(24.dp).border(2.dp, encre, CircleShape), contentAlignment = Alignment.Center) {
            if (choisi) Box(Modifier.size(12.dp).background(encre, CircleShape))
        }
    }
}

/** Une option d'un choix unique. */
data class Option<T>(val valeur: T, val libelle: String, val detail: String? = null)

/** Un choix unique (profil d'écran, thème, mode de page…), une ligne par option. */
@Composable
fun <T> ChoixUnique(options: List<Option<T>>, choisi: T, surChoix: (T) -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        for (o in options) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 52.dp)
                    .selectable(selected = o.valeur == choisi, role = Role.RadioButton, onClick = { surChoix(o.valeur) })
                    .padding(horizontal = 24.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Rond(o.valeur == choisi)
                Column(Modifier.weight(1f)) {
                    Text(o.libelle, style = MaterialTheme.typography.bodyLarge)
                    if (o.detail != null) Text(o.detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

/** Un nombre réglé par « − » et « + » (pas de curseur : plus précis au doigt et sans animation en e-ink). */
@Composable
fun Compteur(
    titre: String,
    detail: String?,
    valeur: Int,
    texte: (Int) -> String,
    min: Int,
    max: Int,
    pas: Int,
    actif: Boolean = true,
    surChange: (Int) -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 24.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(titre, style = MaterialTheme.typography.bodyLarge, color = if (actif) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.discret)
            if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        BoutonPas("−", "Diminuer : $titre", actif && valeur > min) { surChange((valeur - pas).coerceAtLeast(min)) }
        Text(texte(valeur), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center, modifier = Modifier.widthIn(min = 96.dp))
        BoutonPas("+", "Augmenter : $titre", actif && valeur < max) { surChange((valeur + pas).coerceAtMost(max)) }
    }
}

@Composable
private fun BoutonPas(signe: String, description: String, actif: Boolean, surClic: () -> Unit) {
    OutlinedButton(
        onClick = surClic,
        enabled = actif,
        shape = MaterialTheme.shapes.small,
        contentPadding = PaddingValues(0.dp),
        border = BorderStroke(LocalNuancier.current.bordure, if (actif) MaterialTheme.colorScheme.outline else LocalNuancier.current.ligne),
        modifier = Modifier.size(48.dp).semantics { contentDescription = description },
    ) { Text(signe, style = MaterialTheme.typography.titleLarge) }
}
