package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.SliderState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.titreRangee
import fr.partitions.lecteur.ui.theme.valeurRangee
import kotlin.math.roundToInt

/*
 * Les pages de texte et de réglages d'avant les cartes : une colonne alignée sur le titre, des groupes séparés par un filet.
 * Une page neuve prend les briques de Cartes.kt et de Choix.kt ([RangeeInterrupteur] pour [LigneInterrupteur], [ChoixMenu] ou
 * [ChoixSegments] pour [ChoixUnique], [Carte] et [TitreGroupe] pour [GroupeReglages]). Restent utiles partout : [ColonnePage],
 * [Compteur], [ReglageNombre]. Sur liseuse rien ne bouge : des boutons « − » et « + » à la place du curseur.
 */

/** La marge imposée par ce qui entoure : le volet droit des réglages, par exemple. */
val LocalMargePage = compositionLocalOf<Dp?> { null }

/** La marge d'une page de texte : celle des listes au téléphone ; ailleurs, sous le titre d'une page qui a son bouton retour. */
val margePage: Dp
    @Composable get() = LocalMargePage.current ?: if (ecranEtroit) 16.dp else 56.dp

/** Au-delà, une ligne de texte est trop longue pour l'œil, et un interrupteur trop loin de ce qu'il règle. */
val LARGEUR_TEXTE = 640.dp
val LARGEUR_REGLAGES = 760.dp

/** Une page de texte ou un formulaire qui défile, sous la barre du haut. */
@Composable
fun ColonnePage(modifier: Modifier = Modifier, espace: Dp = 16.dp, contenu: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().then(defilementVertical())) {
        Column(
            modifier.padding(start = margePage, end = margePage, top = 8.dp, bottom = 24.dp).margeBasse().widthIn(max = LARGEUR_TEXTE).fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(espace),
            content = contenu,
        )
    }
}

/** Plusieurs groupes de réglages l'un sous l'autre, séparés par un filet, sur une page qui défile. */
@Composable
fun GroupesReglages(vararg groupes: @Composable () -> Unit, modifier: Modifier = Modifier) {
    Column(modifier.widthIn(max = LARGEUR_REGLAGES).fillMaxWidth()) {
        groupes.forEachIndexed { i, groupe ->
            if (i > 0) SeparationReglages()
            groupe()
        }
    }
}

/** Entre deux groupes : du blanc, puis un filet. */
@Composable
fun SeparationReglages() = FiletReglages(Modifier.padding(top = 14.dp))

/** Un filet aligné sur le texte. */
@Composable
fun FiletReglages(modifier: Modifier = Modifier) {
    val n = LocalNuancier.current
    HorizontalDivider(modifier.padding(horizontal = margePage), thickness = n.bordure, color = n.ligne)
}

/** Titre et explication d'un groupe de réglages. */
@Composable
fun EnTeteReglages(titre: String, explication: String? = null) {
    Column(Modifier.fillMaxWidth().padding(start = margePage, end = margePage, top = 18.dp, bottom = 6.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
        Text(titre, style = MaterialTheme.typography.titleMedium, modifier = Modifier.semantics { heading() })
        if (explication != null) {
            Text(explication, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.widthIn(max = LARGEUR_TEXTE))
        }
    }
}

/** Un groupe de réglages : son titre, son explication, puis ses lignes, qui portent elles-mêmes leur marge. */
@Composable
fun GroupeReglages(titre: String, modifier: Modifier = Modifier, explication: String? = null, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth()) {
        EnTeteReglages(titre, explication)
        contenu()
    }
}

/** Un texte d'information : un état, une estimation, un conseil (`discret`), ou ce qui demande quelque chose (`important`). */
@Composable
fun TexteReglages(texte: String, modifier: Modifier = Modifier, important: Boolean = false, discret: Boolean = false) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyMedium,
        color = when {
            important -> LocalNuancier.current.attention
            discret -> MaterialTheme.colorScheme.onSurfaceVariant
            else -> MaterialTheme.colorScheme.onSurface
        },
        fontWeight = if (important) Graisses.FORT else null,
        modifier = modifier.padding(horizontal = margePage, vertical = 4.dp).widthIn(max = LARGEUR_TEXTE),
    )
}

/** Les boutons d'un groupe de réglages, côte à côte tant qu'ils tiennent. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun BoutonsReglages(modifier: Modifier = Modifier, contenu: @Composable RowScope.() -> Unit) {
    FlowRow(
        modifier.fillMaxWidth().padding(horizontal = margePage, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        itemVerticalAlignment = Alignment.CenterVertically,
    ) { contenu() }
}

/** Un réglage oui / non : toute la ligne se touche. */
@Composable
fun LigneInterrupteur(
    titre: String,
    detail: String? = null,
    coche: Boolean,
    modifier: Modifier = Modifier,
    actif: Boolean = true,
    tag: String? = null,
    surChange: (Boolean) -> Unit,
) {
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .toggleable(value = coche, enabled = actif, role = Role.Switch, onValueChange = surChange)
            .then(if (tag != null) Modifier.testTag(tag) else Modifier)
            .padding(horizontal = margePage, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        TexteDeLigne(titre, detail, actif)
        Interrupteur(coche, actif = actif)
    }
}

/** Le nom d'un réglage et ce qu'il fait. */
@Composable
private fun RowScope.TexteDeLigne(titre: String, detail: String?, actif: Boolean = true, choisi: Boolean = false) {
    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
        Text(
            titre,
            style = titreRangee,
            fontWeight = if (choisi) Graisses.FORT else Graisses.CHOIX,
            color = if (actif) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.discret,
        )
        if (detail != null) Text(detail, style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Le rond d'un choix unique : celui de Material sur tablette classique, dessiné fixe sur liseuse. */
@Composable
fun Rond(choisi: Boolean, modifier: Modifier = Modifier) {
    if (!estEink) {
        RadioButton(selected = choisi, onClick = null, modifier = modifier)
        return
    }
    val encre = MaterialTheme.colorScheme.onSurface
    val rond = LocalFormes.current.puce
    Box(modifier.size(22.dp).border(LocalNuancier.current.bordure, encre, rond), contentAlignment = Alignment.Center) {
        if (choisi) Box(Modifier.size(12.dp).background(encre, rond))
    }
}

/** Un choix unique (type d'écran, thème, mode de page…), une ligne par option. */
@Composable
fun <T> ChoixUnique(options: List<Option<T>>, choisi: T, modifier: Modifier = Modifier, surChoix: (T) -> Unit) {
    Column(modifier.fillMaxWidth().selectableGroup()) {
        for (o in options) {
            LigneChoix(o.libelle, o.valeur == choisi, detail = o.detail, modifier = if (o.tag != null) Modifier.testTag(o.tag) else Modifier) { surChoix(o.valeur) }
        }
    }
}

/** Une option à choisir : son rond, son nom, ce qu'elle fait. Toute la ligne se touche. */
@Composable
fun LigneChoix(libelle: String, choisie: Boolean, modifier: Modifier = Modifier, detail: String? = null, surClic: () -> Unit) {
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = if (estEink) 56.dp else 48.dp)
            .selectable(selected = choisie, role = Role.RadioButton, onClick = surClic)
            .padding(horizontal = margePage, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Rond(choisie)
        TexteDeLigne(libelle, detail, choisi = choisie)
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
