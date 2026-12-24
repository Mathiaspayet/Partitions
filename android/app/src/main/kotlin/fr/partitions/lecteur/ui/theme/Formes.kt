package fr.partitions.lecteur.ui.theme

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.CornerBasedShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.dropShadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.shadow.Shadow
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp

/**
 * Les arrondis de l'appli, au même endroit que ses couleurs : un écran ne choisit jamais un rayon lui-même. Presque droits
 * sur liseuse, où une courbe se lit en escalier.
 */
@Immutable
data class Formes(
    /** Une page de partition, à toutes ses tailles. */
    val page: RoundedCornerShape,
    /** Le bouton d'une autre partie, sous la page. */
    val pastille: RoundedCornerShape,
    /** Un segment choisi, un filtre : ce qui est un peu moins haut qu'un bouton. */
    val segment: RoundedCornerShape,
    /** Un menu à choix, le « − » et le « + », un bouton d'icône. */
    val bouton: RoundedCornerShape,
    /** Un bouton d'action, principal ou secondaire. */
    val principal: RoundedCornerShape,
    /** Le champ de recherche et ce qui est sur le même rang. */
    val champ: RoundedCornerShape,
    /** Un bandeau, la ligne choisie d'une liste. */
    val ligne: RoundedCornerShape,
    /** Ce qui s'ouvre par-dessus la page : un menu, un message. */
    val menu: RoundedCornerShape,
    val carte: RoundedCornerShape,
    /** La barre de navigation qui flotte, et la pastille de l'onglet ouvert, dedans. */
    val barre: RoundedCornerShape,
    val onglet: RoundedCornerShape,
    /** Une feuille qui monte du bas de l'écran. */
    val feuille: RoundedCornerShape,
    /** Ce qui a des bouts ronds : une poignée, une puce, le rond de l'étoile. */
    val puce: RoundedCornerShape,
    /** Le carré d'une formation, à toutes ses tailles. */
    val carre: RoundedCornerShape,
)

val LocalFormes = staticCompositionLocalOf { FORMES_CLASSIQUES }

internal val FORMES_CLASSIQUES = Formes(
    page = RoundedCornerShape(6.dp), pastille = RoundedCornerShape(9.dp), segment = RoundedCornerShape(11.dp),
    bouton = RoundedCornerShape(14.dp), principal = RoundedCornerShape(15.dp), champ = RoundedCornerShape(14.dp),
    ligne = RoundedCornerShape(16.dp), menu = RoundedCornerShape(18.dp), carte = RoundedCornerShape(20.dp),
    barre = RoundedCornerShape(24.dp), onglet = RoundedCornerShape(18.dp),
    feuille = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp), puce = RoundedCornerShape(50), carre = RoundedCornerShape(30),
)

internal val FORMES_EINK = Formes(
    page = RoundedCornerShape(4.dp), pastille = RoundedCornerShape(4.dp), segment = RoundedCornerShape(2.dp),
    bouton = RoundedCornerShape(4.dp), principal = RoundedCornerShape(4.dp), champ = RoundedCornerShape(4.dp),
    ligne = RoundedCornerShape(4.dp), menu = RoundedCornerShape(6.dp), carte = RoundedCornerShape(6.dp),
    barre = RoundedCornerShape(0.dp), onglet = RoundedCornerShape(4.dp),
    feuille = RoundedCornerShape(6.dp), puce = RoundedCornerShape(50), carre = RoundedCornerShape(15),
)

/** Les mêmes, pour les composants de Material : champ de formulaire et menu, bouton, carte, dialogue. */
internal fun formesMaterial(formes: Formes) = Shapes(
    extraSmall = formes.champ, small = formes.bouton, medium = formes.carte, large = formes.carte,
    extraLarge = RoundedCornerShape(topStart = formes.feuille.topStart, topEnd = formes.feuille.topEnd, bottomEnd = formes.feuille.topEnd, bottomStart = formes.feuille.topStart),
)

private val TEINTE_OMBRE = Color(0xFF12161C)
private val OMBRE_NETTE = Shadow(radius = 1.5.dp, color = TEINTE_OMBRE.copy(alpha = 0.06f), offset = DpOffset(0.dp, 1.dp))
private val OMBRE_LARGE = Shadow(radius = 8.dp, spread = (-3).dp, color = TEINTE_OMBRE.copy(alpha = 0.10f), offset = DpOffset(0.dp, 4.dp))
private val OMBRE_FLOTTANTE = Shadow(radius = 24.dp, spread = (-6).dp, color = TEINTE_OMBRE.copy(alpha = 0.22f), offset = DpOffset(0.dp, 6.dp))
private val OMBRE_FLOTTANTE_NUIT = Shadow(radius = 24.dp, spread = (-6).dp, color = Color.Black, offset = DpOffset(0.dp, 8.dp))
private val OMBRE_SEGMENT = Shadow(radius = 3.dp, color = TEINTE_OMBRE.copy(alpha = 0.10f), offset = DpOffset(0.dp, 1.dp))

/**
 * Une vraie feuille posée sur la table : fond de page, filet fin par-dessus l'image, et une ombre légère. La nuit, le filet seul ; sur liseuse, un cadre gris. L'ombre déborde de 8 dp en bas : ne pas la couper avec un `clip` au-dessus.
 */
@Composable
fun Modifier.feuille(forme: CornerBasedShape = LocalFormes.current.page): Modifier {
    val n = LocalNuancier.current
    val posee = if (n.sombre || estEink) this else dropShadow(forme, OMBRE_LARGE).dropShadow(forme, OMBRE_NETTE)
    return posee.clip(forme).background(n.page).border(if (estEink) n.bordure else 0.75.dp, n.bordPage, forme)
}

/**
 * Ce qui flotte au-dessus de la page, la page défilant dessous : la barre de navigation, un menu ouvert. Surface, filet fin et
 * ombre douce ; sur liseuse, un cadre noir. Rien d'autre dans l'appli n'a d'ombre que cela et les pages.
 */
@Composable
fun Modifier.flottant(forme: CornerBasedShape): Modifier {
    val n = LocalNuancier.current
    val surface = MaterialTheme.colorScheme.surface
    if (estEink) return clip(forme).background(surface).border(n.bordure, n.cadre, forme)
    return dropShadow(forme, if (n.sombre) OMBRE_FLOTTANTE_NUIT else OMBRE_FLOTTANTE).clip(forme).background(surface).border(0.75.dp, n.bordPage, forme)
}

/** Le segment choisi, posé dans son creux. */
@Composable
internal fun Modifier.segmentChoisi(forme: CornerBasedShape = LocalFormes.current.segment): Modifier {
    val n = LocalNuancier.current
    if (estEink || n.sombre) return background(n.segment, forme)
    return dropShadow(forme, OMBRE_SEGMENT).background(n.segment, forme).border(0.75.dp, n.bordPage, forme)
}
