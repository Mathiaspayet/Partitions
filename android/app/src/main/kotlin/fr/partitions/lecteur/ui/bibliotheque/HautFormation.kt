package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandHorizontally
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkHorizontally
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CornerBasedShape
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.foundation.text.modifiers.TextAutoSizeLayoutScope
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.geometry.toRect
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.addOutline
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.lerp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import androidx.compose.ui.util.lerp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.ui.composants.ChampRecherche
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.composants.margePage
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.encreSigle
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.fondSigle
import fr.partitions.lecteur.ui.theme.titrePage

/** À partir de cette largeur (à taille de texte normale), la page a la place d'un grand écran. */
internal val LARGEUR_GRANDE = 600.dp

/** Avec le sélecteur d'instruments en plus, un seul rang ne tient qu'à partir d'ici ; plus tôt sur un écran bas, où chaque rang compte. */
private val LARGEUR_UN_RANG = 840.dp
private val LARGEUR_UN_RANG_BAS = 700.dp

/** Le rang de la recherche, air compris : toujours le même, les morceaux lui laissent sa place d'avance. */
internal val HAUTEUR_RECHERCHE = 60.dp

/** Au-dessus et au-dessous du champ, dans [HAUTEUR_RECHERCHE]. */
internal val AIR_RECHERCHE = 6.dp

/** Replié, le rang devient une barre comme celle du bas : à cette hauteur, et à cette distance des bords. */
private val HAUTEUR_REPLIE = 52.dp
private val MARGE_REPLIE = 12.dp

/** Ce que montre et commande le haut de la page, quel que soit l'écran. */
internal class CommandesFormation(
    val formation: FormationAccueil,
    val filtre: String,
    val surFiltre: (String) -> Unit,
    /** null : aucun choix à faire (une seule partie par morceau), le sélecteur n'apparaît pas. */
    val instruments: ListeFormation?,
    val surInstruments: (String) -> Unit,
    val vignettes: Boolean,
    val surAffichage: (Boolean) -> Unit,
    val surChangerFormation: (() -> Unit)?,
    val retour: (() -> Unit)?,
)

/** Le haut d'un grand écran ou d'une liseuse : il reste en place. Un seul rang quand tout y tient. */
@Composable
internal fun HautFixe(c: CommandesFormation, largeur: Dp, echelle: Float) {
    val marge = margePage(largeur)
    val minimum = if (c.instruments == null) LARGEUR_GRANDE else if (ecranBas) LARGEUR_UN_RANG_BAS else LARGEUR_UN_RANG
    if (largeur < minimum * echelle) {
        Column(Modifier.fillMaxWidth()) {
            RangTitre(c, largeur)
            RangRecherche(c, largeur, replie = false)
        }
        return
    }
    Row(
        Modifier.fillMaxWidth().heightIn(min = if (ecranBas) 64.dp else if (estEink) 72.dp else 78.dp).padding(start = if (c.retour != null) 4.dp else marge, end = marge),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        c.retour?.let { FlecheRetour(it) }
        Titre(c, avecPupitre = true, Modifier.weight(1f))
        Recherche(c, Modifier.width((largeur * if (estEink) 0.34f else 0.29f).coerceIn(200.dp, 330.dp)))
        Selecteur(c, 240.dp)
        BoutonAffichage(c, blanc = true)
    }
}

/** Le nom de la formation et le choix de l'affichage. Au téléphone, il défile avec les morceaux. */
@Composable
internal fun RangTitre(c: CommandesFormation, largeur: Dp, modifier: Modifier = Modifier) {
    val marge = margePage(largeur)
    Row(
        // Sans cadre, le dessin du bouton s'aligne sur le bord des pages : sa zone tactile déborde dans la marge.
        modifier.fillMaxWidth().padding(start = if (c.retour != null) 4.dp else marge, end = if (estEink) marge else marge - 7.dp, top = AIR_TITRE, bottom = AIR_TITRE_BAS),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        c.retour?.let { FlecheRetour(it) }
        Titre(c, avecPupitre = largeur >= LARGEUR_GRANDE, Modifier.weight(1f))
        BoutonAffichage(c)
    }
}

private val AIR_TITRE = 10.dp
private val AIR_TITRE_BAS = 4.dp

/** La hauteur du rang du titre quand le nom tient sur une ligne : ce qui reste aux morceaux en dépend. */
internal val hauteurRangTitre: Dp
    @Composable get() = max(48.dp, hauteurTexte(titrePage) + hauteurTexte(styleCompte)) + AIR_TITRE + AIR_TITRE_BAS

/**
 * La recherche et le choix des instruments. `replie` : au téléphone, le titre est parti vers le haut ; ce rang reste seul. Il
 * devient une barre blanche aux bouts ronds, qui commence par le sigle de la formation (le toucher en change), et les morceaux
 * passent dessous.
 */
@Composable
internal fun RangRecherche(c: CommandesFormation, largeur: Dp, replie: Boolean, modifier: Modifier = Modifier) {
    val table = MaterialTheme.colorScheme.background
    val formes = LocalFormes.current
    val pli by animateFloatAsState(if (replie) 1f else 0f, tween(DUREE_REPLI_MS))
    val hauteur = lerp(48.dp, HAUTEUR_REPLIE, pli)
    val forme = remember(formes, pli) { FormeEntre(formes.champ, formes.puce, pli) }
    Row(
        modifier.fillMaxWidth()
            // La table, puis un fondu : les pages s'effacent en passant sous la recherche. Invisible tant que rien n'est dessous.
            .drawBehind {
                val plein = size.height * 0.4f
                drawRect(table, size = Size(size.width, plein))
                drawRect(Brush.verticalGradient(listOf(table, table.copy(alpha = 0f)), plein, size.height + 14.dp.toPx()), Offset(0f, plein), Size(size.width, size.height + 14.dp.toPx() - plein))
            }
            .height(HAUTEUR_RECHERCHE).padding(horizontal = lerp(margePage(largeur), MARGE_REPLIE, pli)),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(Modifier.weight(1f).height(hauteur).clip(forme).background(MaterialTheme.colorScheme.surface), verticalAlignment = Alignment.CenterVertically) {
            val repere = c.retour ?: c.surChangerFormation
            if (repere != null) {
                AnimatedVisibility(replie, enter = expandHorizontally(tween(DUREE_REPLI_MS)) + fadeIn(tween(DUREE_REPLI_MS)), exit = shrinkHorizontally(tween(DUREE_REPLI_MS)) + fadeOut(tween(DUREE_REPLI_MS))) {
                    if (c.retour != null) FlecheRetour(c.retour) else SigleRond(c.formation.formation, repere)
                }
            }
            // Le champ a le blanc de la barre : on n'y voit qu'elle.
            Recherche(c, Modifier.weight(1f))
        }
        if (c.instruments != null) SelecteurInstruments(c.instruments, c.surInstruments, Modifier.widthIn(max = largeur * 0.42f * LocalDensity.current.fontScale.coerceIn(1f, 1.25f)), hauteur, forme)
    }
}

/** Entre deux formes aux coins arrondis : `part` 0, la première ; 1, la seconde. */
private class FormeEntre(private val debut: CornerBasedShape, private val fin: CornerBasedShape, private val part: Float) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline =
        Outline.Rounded(RoundRect(size.toRect(), CornerRadius(lerp(debut.topStart.toPx(size, density), fin.topStart.toPx(size, density), part))))
}

private const val DUREE_REPLI_MS = 160

@Composable
private fun Recherche(c: CommandesFormation, modifier: Modifier) =
    // Aussi haut que ses voisins : sur liseuse, tout se touche sur 56 dp.
    ChampRecherche(c.filtre, c.surFiltre, modifier.heightIn(min = LocalMinimumInteractiveComponentSize.current), indication = stringResource(R.string.bibliotheque_chercher_morceau), courte = stringResource(R.string.bibliotheque_chercher))

@Composable
private fun Selecteur(c: CommandesFormation, largeurMax: Dp) {
    if (c.instruments != null) SelecteurInstruments(c.instruments, c.surInstruments, Modifier.widthIn(max = largeurMax))
}

@Composable
private fun FlecheRetour(retour: () -> Unit) {
    IconButton(onClick = retour) { Icon(painterResource(R.drawable.ic_retour), contentDescription = stringResource(R.string.bibliotheque_retour)) }
}

/** Le nom de la formation EST le titre de la page ; avec un chevron, le toucher propose les autres. Dessous, le nombre de morceaux. */
@Composable
private fun Titre(c: CommandesFormation, avecPupitre: Boolean, modifier: Modifier) {
    val changer = stringResource(R.string.bibliotheque_changer_formation)
    val encre = MaterialTheme.colorScheme.onSurfaceVariant
    val formation = c.formation.formation.nom
    Column(
        modifier
            .then(if (c.surChangerFormation == null) Modifier else Modifier.toucherAutour(LocalFormes.current.bouton).clickable(onClickLabel = changer, role = Role.Button, onClick = c.surChangerFormation).testTag("changer-formation"))
            .heightIn(min = 48.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                remember(formation) { aere(formation, mots = true) }, style = titrePage, autoSize = SurUneLigne(titrePage.fontSize), maxLines = 2, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f, fill = false).semantics { heading() },
            )
            if (c.surChangerFormation != null) Icon(painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = null, tint = encre, modifier = Modifier.padding(top = 2.dp).size(20.dp))
        }
        Text(aere(compteFormation(c.formation, avecPupitre)), style = styleCompte, color = encre, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("compte"))
    }
}

/** Un nom presque assez court rétrécit un peu pour tenir sur une ligne ; trop long, il garde sa taille, sur deux. */
private data class SurUneLigne(private val taille: TextUnit) : TextAutoSize {
    override fun TextAutoSizeLayoutScope.getFontSize(constraints: Constraints, text: AnnotatedString): TextUnit =
        listOf(1f, 0.95f, 0.9f, 0.85f, 0.8f).firstOrNull { performLayout(constraints, text, taille * it).lineCount == 1 }?.let { taille * it } ?: taille
}

/** Le toucher répond un peu au-delà du texte : arrondi au ras des lettres, il en rognait les coins. */
private fun Modifier.toucherAutour(forme: Shape): Modifier = clip(object : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val air = with(density) { 8.dp.toPx() }
        val contour = forme.createOutline(Size(size.width + air * 2, size.height), layoutDirection, density)
        return Outline.Generic(Path().apply { addOutline(contour); translate(Offset(-air, 0f)) })
    }
})

private val styleCompte: TextStyle
    @Composable get() = MaterialTheme.typography.bodyMedium.copy(fontSize = 14.sp, lineHeight = 18.sp)

/**
 * « 38 morceaux · 4 archivés · saxophone baryton » : 38, ce que je joue ; les archivés sont comptés à part. L'instrument sans sa
 * tonalité ni son numéro : chaque morceau dit déjà « Alto 1 ».
 */
@Composable
internal fun compteFormation(formation: FormationAccueil, avecPupitre: Boolean): String = listOfNotNull(
    nombreMorceaux(formation.nbEnCours),
    formation.nbArchives.takeIf { it > 0 }?.let { pluralStringResource(R.plurals.bibliotheque_nb_archives, it, it) },
    formation.mesPupitres.takeIf { avecPupitre && it.isNotEmpty() }?.map { p -> p.instrument.ifEmpty { p.libelle }.replaceFirstChar(Char::lowercaseChar) }?.distinct()?.joinToString(", "),
).joinToString(" · ")

/** Le sigle de la formation, rond, à côté de la recherche. */
@Composable
private fun SigleRond(formation: Formation, surClic: () -> Unit) {
    val description = stringResource(R.string.bibliotheque_formation_montree, formation.nom)
    val rond = LocalFormes.current.puce
    // La lettre suit le rond, pas la taille de texte d'Android : agrandie, elle en sortirait.
    val lettre = with(LocalDensity.current) { 15.dp.toSp() }
    val source = remember { MutableInteractionSource() }
    Box(
        // Dessiné sur 40, touché sur 48.
        Modifier.size(48.dp).clickable(source, indication = null, role = Role.Button, onClick = surClic).testTag("changer-formation:sigle").semantics { contentDescription = description },
        contentAlignment = Alignment.CenterEnd,
    ) {
        Box(Modifier.padding(end = 2.dp).size(40.dp).clip(rond).background(fondSigle(formation.couleur)).indication(source, LocalIndication.current), contentAlignment = Alignment.Center) {
            Text(
                sigleFormation(formation.nom), style = MaterialTheme.typography.labelLarge.copy(fontSize = lettre, lineHeight = lettre), fontWeight = Graisses.TITRE,
                color = encreSigle, maxLines = 1, modifier = Modifier.clearAndSetSemantics {},
            )
        }
    }
}

/**
 * Un seul bouton : l'autre affichage. À côté du titre, sans fond, il ne pèse pas ; sur le rang de la recherche (`blanc`), il est
 * blanc comme elle. Cerné sur liseuse, comme tout ce qui se touche.
 */
@Composable
private fun BoutonAffichage(c: CommandesFormation, blanc: Boolean = false) {
    val n = LocalNuancier.current
    IconButton(
        onClick = { c.surAffichage(!c.vignettes) },
        modifier = Modifier.testTag(if (c.vignettes) "affichage:liste" else "affichage:vignettes")
            .then(if (estEink) Modifier.border(n.bordure, n.cadre, LocalFormes.current.bouton) else if (blanc) Modifier.size(48.dp) else Modifier),
        colors = IconButtonDefaults.iconButtonColors(containerColor = if (blanc) MaterialTheme.colorScheme.surface else Color.Transparent),
        shape = LocalFormes.current.bouton,
    ) {
        Icon(
            painterResource(if (c.vignettes) R.drawable.bibliotheque_liste else R.drawable.bibliotheque_vignettes),
            contentDescription = stringResource(if (c.vignettes) R.string.bibliotheque_afficher_liste else R.string.bibliotheque_afficher_vignettes),
            tint = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.size(22.dp),
        )
    }
}
