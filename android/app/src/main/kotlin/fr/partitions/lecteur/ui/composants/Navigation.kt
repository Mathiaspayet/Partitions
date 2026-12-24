package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.flottant

/*
 * La navigation : une barre qui flotte au-dessus de la page (téléphone), la même debout à gauche (tablette). Sur liseuse, elle
 * ne flotte pas : collée au bord, un filet noir, l'entrée ouverte en noir plein.
 */

/** L'écart entre la barre et les bords de l'écran. */
private val BORD_FLOTTANT = 12.dp

/** Trop longue, la barre éloignerait les entrées les unes des autres : elle reste au milieu d'un écran large. */
private val LARGEUR_BARRE = 600.dp

private val ICONE = 23.dp

/**
 * Ce que la barre flottante cache en bas de la page, air compris. Tout ce qui défile jusqu'au bas de l'écran laisse cette marge
 * après son dernier élément : `contentPadding` d'une liste, ou [margeBasse]. Zéro quand rien ne flotte.
 */
val LocalMargeBasse = compositionLocalOf { 0.dp }

/** La marge de [LocalMargeBasse], à la fin d'une colonne qui défile (donc après `verticalScroll`). */
@Composable
fun Modifier.margeBasse(): Modifier = padding(bottom = LocalMargeBasse.current)

/** Les barres d'Android et l'encoche, jamais le clavier : il passe devant la navigation, il ne la pousse pas. */
private val bordsSysteme: WindowInsets
    @Composable get() = WindowInsets.systemBars.union(WindowInsets.displayCutout)

/** Le texte d'une entrée de la barre : petit, il vient sous l'icône ; un peu plus grand sur liseuse. */
private val styleEntree: TextStyle
    @Composable get() = MaterialTheme.typography.labelSmall.let { if (estEink) it.copy(fontSize = 13.5.sp, lineHeight = 16.sp) else it.copy(fontSize = 11.5.sp, lineHeight = 14.sp) }

/** La hauteur de la barre elle-même : elle suit la taille de texte d'Android. */
private val hauteurBarre: Dp
    @Composable get() = when {
        // Téléphone couché : l'icône à côté du texte, la hauteur va à la musique.
        ecranBas -> max(56.dp, hauteurTexte(styleEntree) + 28.dp)
        estEink -> max(66.dp, ICONE + hauteurTexte(styleEntree) + 24.dp) + LocalNuancier.current.bordure
        else -> max(66.dp, ICONE + hauteurTexte(styleEntree) + 25.dp)
    }

/** Sous la barre : la zone de gestes, ou l'écart des autres côtés s'il est plus grand. */
private val dessousBarre: Dp
    @Composable get() = bordsSysteme.asPaddingValues().calculateBottomPadding().let { if (estEink) it else max(it, BORD_FLOTTANT) }

/**
 * Toute la place que prend la barre en bas de la fenêtre, barres du système comprises. Calculée, et non mesurée : ce qui est
 * au-dessus (messages passagers, dernier morceau d'une liste) est à sa place dès la première image (§12.9).
 */
val placeBarreFlottante: Dp
    @Composable get() = hauteurBarre + dessousBarre

/**
 * La barre du bas, à poser par-dessus la page (`Alignment.BottomCenter`), qui défile dessous et laisse [LocalMargeBasse] :
 * [placeBarreFlottante] et un peu d'air. `entrees` : des [EntreeBarre], cinq au plus.
 */
@Composable
fun BarreFlottante(modifier: Modifier = Modifier, entrees: @Composable () -> Unit) {
    val cotes = Modifier.windowInsetsPadding(bordsSysteme.only(WindowInsetsSides.Horizontal))
    if (estEink) {
        Column(modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface).padding(bottom = dessousBarre).height(hauteurBarre)) {
            HorizontalDivider(thickness = LocalNuancier.current.bordure, color = MaterialTheme.colorScheme.outline)
            RangeePartagee(cotes.fillMaxSize().selectableGroup(), contenu = entrees)
        }
        return
    }
    RangeePartagee(
        modifier.then(cotes).padding(start = BORD_FLOTTANT, end = BORD_FLOTTANT, bottom = dessousBarre).widthIn(max = LARGEUR_BARRE).fillMaxWidth().height(hauteurBarre)
            .flottant(LocalFormes.current.barre).padding(6.dp).selectableGroup(),
        contenu = entrees,
    )
}

/** Une entrée de [BarreFlottante]. `image` reçoit l'encre à employer. */
@Composable
fun EntreeBarre(libelle: String, choisie: Boolean, surClic: () -> Unit, modifier: Modifier = Modifier, image: @Composable (Color) -> Unit) {
    val encre = encreEntree(choisie)
    val pastille = Modifier.fillMaxSize().then(if (estEink) Modifier.padding(4.dp) else Modifier).clip(LocalFormes.current.onglet).then(fondEntree(choisie))
    val texte: @Composable () -> Unit = {
        Text(
            libelle, style = styleEntree, fontWeight = if (choisie) Graisses.ACTIF else Graisses.CHOIX, color = encre,
            maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 1.dp),
        )
    }
    Box(modifier.clip(LocalFormes.current.onglet).selectable(choisie, role = Role.Tab, onClick = surClic)) {
        if (ecranBas) {
            Row(pastille, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally)) {
                image(encre)
                texte()
            }
        } else {
            Column(pastille, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterVertically)) {
                image(encre)
                texte()
            }
        }
    }
}

/**
 * La même barre, debout à gauche d'un écran large : elle prend sa place, la page commence à côté (sa propre marge de 24 dp
 * fait le reste). `entrees` défilent si la fenêtre est trop basse ; `bas` reste toujours visible.
 */
@Composable
fun ColonneFlottante(modifier: Modifier = Modifier, bas: @Composable () -> Unit = {}, entrees: @Composable ColumnScope.() -> Unit) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val bords = bordsSysteme
    val haut = bords.asPaddingValues().calculateTopPadding()
    val dessous = bords.asPaddingValues().calculateBottomPadding()
    val gauche = Modifier.windowInsetsPadding(bords.only(WindowInsetsSides.Start))
    val contenu: @Composable (Modifier) -> Unit = { m ->
        Column(m) {
            Column(Modifier.weight(1f).then(defilementVertical()).selectableGroup(), verticalArrangement = Arrangement.spacedBy(4.dp), content = entrees)
            Box(Modifier.padding(top = 6.dp)) { bas() }
        }
    }
    if (estEink) {
        Row(modifier.fillMaxHeight().background(schema.surface).then(gauche).padding(top = haut, bottom = dessous)) {
            contenu(Modifier.fillMaxHeight().width(100.dp).padding(8.dp))
            VerticalDivider(thickness = n.bordure, color = schema.outline)
        }
        return
    }
    val forme = LocalFormes.current.barre
    contenu(
        modifier.fillMaxHeight().then(gauche).padding(start = BORD_FLOTTANT, top = max(haut, BORD_FLOTTANT), bottom = max(dessous, BORD_FLOTTANT)).width(92.dp)
            .clip(forme).background(schema.surface).border(0.75.dp, n.bordPage, forme).padding(horizontal = 6.dp, vertical = 10.dp),
    )
}

/** Une entrée de [ColonneFlottante] : une icône, ou le carré d'une formation (40 dp). `image` reçoit l'encre à employer. */
@Composable
fun EntreeColonne(libelle: String, choisie: Boolean, surClic: () -> Unit, modifier: Modifier = Modifier, image: @Composable (Color) -> Unit) {
    val encre = encreEntree(choisie)
    Column(
        modifier.fillMaxWidth().clip(LocalFormes.current.onglet).then(fondEntree(choisie))
            .selectable(choisie, role = Role.Tab, onClick = surClic)
            .heightIn(min = 64.dp).padding(start = 3.dp, end = 3.dp, top = 8.dp, bottom = 7.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically),
    ) {
        image(encre)
        Text(
            libelle, style = MaterialTheme.typography.labelSmall, fontWeight = if (choisie) Graisses.SECTION else Graisses.CHOIX,
            color = encre, textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis,
            // Un mot long (« démonstration »), plus gras une fois choisi : rapetissé d'un rien plutôt que coupé.
            autoSize = TextAutoSize.StepBased(10.5.sp, 12.sp, 0.5.sp),
        )
    }
}

/** L'icône et le mot d'une entrée : l'accent quand la page est ouverte ; sur liseuse, blanc sur fond noir. */
@Composable
private fun encreEntree(choisie: Boolean): Color {
    val schema = MaterialTheme.colorScheme
    return when {
        estEink -> if (choisie) schema.surface else schema.onSurface
        choisie -> schema.onPrimaryContainer
        else -> schema.onSurfaceVariant
    }
}

@Composable
private fun fondEntree(choisie: Boolean): Modifier {
    val schema = MaterialTheme.colorScheme
    return if (choisie) Modifier.background(if (estEink) schema.onSurface else schema.primaryContainer) else Modifier
}
