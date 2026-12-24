package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.SliderState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.titreRangee
import fr.partitions.lecteur.ui.theme.valeurRangee
import kotlin.math.roundToInt

/* Les nombres réglables d'une carte, et la marge d'une page qui a un bouton retour. */

/** La marge imposée par ce qui entoure : le volet droit des réglages, par exemple. */
val LocalMargePage = compositionLocalOf<Dp?> { null }

/** La marge d'une page de texte : celle des listes au téléphone ; ailleurs, sous le titre d'une page qui a son bouton retour. */
val margePage: Dp
    @Composable get() = LocalMargePage.current ?: if (ecranEtroit) 16.dp else 56.dp

/** Un filet aligné sur le texte. */
@Composable
fun FiletReglages(modifier: Modifier = Modifier) {
    val n = LocalNuancier.current
    HorizontalDivider(modifier.padding(horizontal = margePage), thickness = n.bordure, color = n.ligne)
}

/** Le nom d'un réglage et ce qu'il fait. */
@Composable
private fun RowScope.TexteDeLigne(titre: String, detail: String?, actif: Boolean) {
    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
        Text(
            titre,
            style = titreRangee,
            color = if (actif) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.discret,
        )
        if (detail != null) Text(detail, style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Un nombre réglé par « − » et « + », dans une carte : plus précis au doigt qu'un curseur, et rien ne bouge sur liseuse. */
@Composable
fun Compteur(
    titre: String,
    detail: String?,
    valeur: Int,
    texte: (Int) -> String,
    min: Int,
    max: Int,
    pas: Int,
    modifier: Modifier = Modifier,
    actif: Boolean = true,
    surChange: (Int) -> Unit,
) {
    Row(
        modifier.fillMaxWidth().heightIn(min = 60.dp).padding(start = 18.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        TexteDeLigne(titre, detail, actif)
        BoutonPas("−", "Diminuer : $titre", actif && valeur > min) { surChange((valeur - pas).coerceAtLeast(min)) }
        Text(texte(valeur), style = MaterialTheme.typography.titleSmall.chiffres, textAlign = TextAlign.Center, modifier = Modifier.widthIn(min = 64.dp))
        BoutonPas("+", "Augmenter : $titre", actif && valeur < max) { surChange((valeur + pas).coerceAtMost(max)) }
    }
}

/** Le « − » ou le « + » d'un nombre. */
@Composable
fun BoutonPas(signe: String, description: String, actif: Boolean, modifier: Modifier = Modifier, surClic: () -> Unit) {
    val n = LocalNuancier.current
    OutlinedButton(
        onClick = surClic,
        enabled = actif,
        shape = LocalFormes.current.bouton,
        contentPadding = PaddingValues(0.dp),
        border = cadreCommande?.let { BorderStroke(n.bordure, if (actif) it else n.ligne) },
        colors = ButtonDefaults.outlinedButtonColors(containerColor = MaterialTheme.colorScheme.surface, contentColor = MaterialTheme.colorScheme.onSurface),
        modifier = modifier.size(48.dp).semantics { contentDescription = description },
    ) { Text(signe, style = MaterialTheme.typography.titleLarge) }
}

/**
 * Un nombre réglable entre `min` et `max` par pas de `pas` : curseur sur tablette, boutons « − » et « + » sur
 * liseuse (un curseur qu'on glisse redessinerait l'écran e-ink sans arrêt).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReglageNombre(
    titre: String,
    valeur: Int,
    min: Int,
    max: Int,
    pas: Int,
    format: (Int) -> String,
    surChange: (Int) -> Unit,
    modifier: Modifier = Modifier,
    detail: String? = null,
    actif: Boolean = true,
    tag: String? = null,
) {
    val marque = if (tag != null) Modifier.testTag(tag) else Modifier
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    if (estEink) {
        Compteur(titre, detail, valeur, format, min, max, pas, modifier.then(marque), actif, surChange)
        return
    }
    Column(modifier.fillMaxWidth().then(marque).padding(start = 18.dp, end = 16.dp, top = 13.dp, bottom = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            TexteDeLigne(titre, detail, actif)
            Text(format(valeur), style = MaterialTheme.typography.titleSmall.chiffres, color = if (actif) schema.onSurface else n.discret)
        }
        val crans = ((max - min) / pas - 1).coerceAtLeast(0)
        val curseur = remember(min, max, crans) { SliderState(valeur.toFloat(), crans, min.toFloat()..max.toFloat()) }
        // Le réglage s'enregistre avec un peu de retard : pendant ce temps, le curseur reste sous le doigt.
        LaunchedEffect(curseur, valeur) { if (!curseur.isDragging) curseur.value = valeur.toFloat() }
        Slider(
            state = curseur,
            onValueChange = { v ->
                curseur.value = v
                surChange(((v - min) / pas).roundToInt() * pas + min)
            },
            enabled = actif,
            // Un trait et un rond. Le nombre est écrit au-dessus : une rangée de points n'apprendrait rien de plus.
            thumb = { Box(Modifier.size(20.dp).background(if (actif) schema.primary else n.discret, LocalFormes.current.puce)) },
            track = {
                SliderDefaults.Track(
                    it,
                    Modifier.height(4.dp),
                    enabled = actif,
                    colors = SliderDefaults.colors(inactiveTrackColor = n.bordFort.copy(alpha = 0.45f), activeTickColor = Color.Transparent, inactiveTickColor = Color.Transparent, disabledActiveTickColor = Color.Transparent, disabledInactiveTickColor = Color.Transparent),
                    drawStopIndicator = null,
                    thumbTrackGapSize = 0.dp,
                )
            },
        )
    }
}
