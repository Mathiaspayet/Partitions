package fr.partitions.lecteur.ui.theme

import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.lecture.ThemesLecture

/*
 * La charte, la même que sur le site : une table grise, des cartes blanches posées dessus sans cadre ni ombre, et UNE couleur,
 * celle de la formation, par petites touches. Un écran ne choisit jamais une couleur lui-même : `MaterialTheme.colorScheme`
 * pour l'ordinaire (table = background, cartes et commandes = surface, encre = onSurface, valeurs et aides =
 * onSurfaceVariant, accent = primary, ce qui est ouvert ou choisi = primaryContainer, la « teinte », sous un texte en
 * accent), [LocalNuancier] pour le reste. Dans une carte, plutôt les briques de `ui/composants` qu'une couleur.
 */

/** Les couleurs « métier » que Material n'a pas. Sur liseuse, tout est ramené aux 4 gris de l'écran (§12.9). */
@Immutable
data class Nuancier(
    /** L'appli est en sombre. Jamais sur liseuse. */
    val sombre: Boolean,
    val succes: Color,
    val succesFond: Color,
    val attention: Color,
    val attentionFond: Color,
    /** Un encart DANS une carte : à peine plus soutenu que la surface. Invisible sur la table. */
    val doux: Color,
    /** Un ton sous la table : la zone des archivés. */
    val fondDiscret: Color,
    /** Un filet entre deux choses. */
    val ligne: Color,
    /** Le cadre d'une commande posée DANS une carte (menu, bouton secondaire, champ) ; sur la table, elle n'en a pas. Noir sur liseuse. */
    val cadre: Color,
    /** Le fond d'un choix à segments, et le segment choisi. */
    val creux: Color,
    val segment: Color,
    /** Un trait qui doit se voir (3:1) : case, poignée, champ d'un formulaire, pointillés d'une page absente. */
    val bordFort: Color,
    /** Une icône muette (« ⋮ »), une commande éteinte. Jamais un texte utile. */
    val discret: Color,
    /** Épaisseur des bordures (2 dp en e-ink : un trait de 1 dp disparaît). */
    val bordure: Dp,
    /** Le bouton d'une autre partie, sur la table et dans une feuille (déjà blanche), et son texte. */
    val partie: Color,
    val partieEnFeuille: Color,
    val surPartie: Color,
    /** La page d'une partition ([feuille]), ses notes, et le filet qui la cerne. */
    val page: Color,
    val notes: Color,
    val bordPage: Color,
    /** Les deux feuilles qui dépassent derrière la page d'un morceau à plusieurs parties. */
    val feuilleProche: Color,
    val feuilleLointaine: Color,
    /** L'étoile d'un favori : la seule autre couleur. */
    val etoile: Color,
    /** Ce qui assombrit l'écran derrière une feuille. */
    val voile: Color,
    /** À donner à toute image de partition hors du lecteur : la nuit, papier sombre et notes claires ; sinon null, l'image telle quelle. */
    val filtrePage: ColorFilter? = null,
)

val LocalNuancier = staticCompositionLocalOf { NUANCIER_CLAIR }

private val ACCENT = CouleursFormation.de(null)
private val BLANC = Color(0xFFFFFFFF)
private val SURFACE_SOMBRE = Color(0xFF1C1E21)

internal val NUANCIER_CLAIR = Nuancier(
    sombre = false,
    succes = Color(0xFF1F6B3A), succesFond = Color(0xFFE8F3EB), attention = Color(0xFF7A4F00), attentionFond = Color(0xFFFBF1DC),
    doux = Color(0xFFF1F2F4), fondDiscret = Color(0xFFE3E5E8),
    ligne = Color(0xFFE3E5E8), cadre = Color(0xFFE3E5E8), creux = Color(0xFFF1F2F4), segment = BLANC,
    bordFort = Color(0xFF7C828B), discret = Color(0xFF69707A), bordure = 1.dp,
    partie = BLANC, partieEnFeuille = Color(0xFFE9EBEE), surPartie = Color(0xFF14161A),
    page = BLANC, notes = Color(0xFF16181C), bordPage = Color(0x2112161C), feuilleProche = BLANC, feuilleLointaine = BLANC,
    etoile = Color(0xFFB47700), voile = Color(0x6B14161A),
)

internal val NUANCIER_SOMBRE = Nuancier(
    sombre = true,
    succes = Color(0xFF93D1A4), succesFond = Color(0xFF1E3125), attention = Color(0xFFE6BD6A), attentionFond = Color(0xFF35290F),
    doux = Color(0xFF282B2F), fondDiscret = Color(0xFF0A0B0C),
    ligne = Color(0xFF2A2D31), cadre = Color(0xFF34383D), creux = Color(0xFF111214), segment = Color(0xFF2F3338),
    bordFort = Color(0xFF6D737B), discret = Color(0xFF868D96), bordure = 1.dp,
    partie = Color(0xFF26292D), partieEnFeuille = Color(0xFF26292D), surPartie = Color(0xFFE4E6E9),
    page = Color(0xFF212326), notes = Color(0xFFD4D7DB), bordPage = Color(0x17FFFFFF), feuilleProche = Color(0xFF2B2E32), feuilleLointaine = Color(0xFF232528),
    etoile = Color(0xFFE3B341), voile = Color(0x99000000),
    filtrePage = filtre(papier = Color(0xFF212326), encre = Color(0xFFD4D7DB)),
)

private fun filtre(papier: Color, encre: Color): ColorFilter {
    fun rvb(c: Color) = c.toArgb().let { intArrayOf(it shr 16 and 0xFF, it shr 8 and 0xFF, it and 0xFF) }
    return ColorFilter.colorMatrix(ColorMatrix(ThemesLecture.teinter(rvb(papier), rvb(encre))))
}

/** Ce qui est ouvert ou choisi : un soupçon d'accent (11 % le jour, 18 % la nuit) sur la surface. */
private fun teinte(accent: Color, sombre: Boolean): Color = accent.copy(alpha = if (sombre) 0.18f else 0.11f).compositeOver(if (sombre) SURFACE_SOMBRE else BLANC)

internal val SCHEMA_CLAIR: ColorScheme = lightColorScheme(
    primary = Color(ACCENT.clair), onPrimary = BLANC,
    primaryContainer = teinte(Color(ACCENT.clair), sombre = false), onPrimaryContainer = Color(ACCENT.clair),
    secondary = Color(0xFF5A6069), onSecondary = BLANC,
    secondaryContainer = NUANCIER_CLAIR.doux, onSecondaryContainer = NUANCIER_CLAIR.surPartie,
    tertiary = NUANCIER_CLAIR.succes, onTertiary = BLANC,
    background = Color(0xFFEEEFF1), onBackground = Color(0xFF14161A),
    surface = BLANC, onSurface = Color(0xFF14161A),
    surfaceVariant = NUANCIER_CLAIR.doux, onSurfaceVariant = Color(0xFF5A6069),
    surfaceContainerLowest = BLANC, surfaceContainerLow = BLANC, surfaceContainer = BLANC, surfaceContainerHigh = BLANC,
    surfaceContainerHighest = NUANCIER_CLAIR.doux,
    outline = NUANCIER_CLAIR.bordFort, outlineVariant = NUANCIER_CLAIR.ligne,
    error = Color(0xFFB3261E), onError = BLANC, errorContainer = Color(0xFFFBEBEA), onErrorContainer = Color(0xFFB3261E),
    surfaceTint = Color.Transparent, scrim = Color(0xFF14161A),
)

internal val SCHEMA_SOMBRE: ColorScheme = darkColorScheme(
    primary = Color(ACCENT.sombre), onPrimary = Color(0xFF0F1113),
    primaryContainer = teinte(Color(ACCENT.sombre), sombre = true), onPrimaryContainer = Color(ACCENT.sombre),
    secondary = Color(0xFFA9AEB5), onSecondary = Color(0xFF0F1113),
    secondaryContainer = NUANCIER_SOMBRE.doux, onSecondaryContainer = NUANCIER_SOMBRE.surPartie,
    tertiary = NUANCIER_SOMBRE.succes, onTertiary = Color(0xFF0F1113),
    background = Color(0xFF111214), onBackground = Color(0xFFF3F4F5),
    surface = SURFACE_SOMBRE, onSurface = Color(0xFFF3F4F5),
    surfaceVariant = NUANCIER_SOMBRE.doux, onSurfaceVariant = Color(0xFFA9AEB5),
    surfaceContainerLowest = SURFACE_SOMBRE, surfaceContainerLow = SURFACE_SOMBRE, surfaceContainer = SURFACE_SOMBRE, surfaceContainerHigh = SURFACE_SOMBRE,
    surfaceContainerHighest = NUANCIER_SOMBRE.doux,
    outline = NUANCIER_SOMBRE.bordFort, outlineVariant = NUANCIER_SOMBRE.ligne,
    error = Color(0xFFF2A7A0), onError = Color(0xFF0F1113), errorContainer = Color(0xFF3A2220), onErrorContainer = Color(0xFFF2A7A0),
    surfaceTint = Color.Transparent, scrim = Color(0xFF000000),
)

// --- Les 4 gris d'un écran e-ink ---
private val NOIR = Color(0xFF000000)
private val GRIS_FONCE = Color(0xFF555555)
private val GRIS_CLAIR = Color(0xFFAAAAAA)

internal val SCHEMA_EINK: ColorScheme = lightColorScheme(
    primary = NOIR, onPrimary = BLANC,
    primaryContainer = BLANC, onPrimaryContainer = NOIR,
    secondary = GRIS_FONCE, onSecondary = BLANC,
    secondaryContainer = BLANC, onSecondaryContainer = NOIR,
    tertiary = NOIR, onTertiary = BLANC,
    background = BLANC, onBackground = NOIR,
    surface = BLANC, onSurface = NOIR,
    surfaceVariant = BLANC, onSurfaceVariant = GRIS_FONCE,
    surfaceContainerLowest = BLANC, surfaceContainerLow = BLANC, surfaceContainer = BLANC, surfaceContainerHigh = BLANC, surfaceContainerHighest = BLANC,
    outline = NOIR, outlineVariant = GRIS_CLAIR,
    error = NOIR, onError = BLANC, errorContainer = NOIR, onErrorContainer = BLANC,
    surfaceTint = Color.Transparent, scrim = Color.Transparent,
)

internal val NUANCIER_EINK = Nuancier(
    sombre = false,
    // Un fond noir pour une erreur ; attention se distingue par son texte en gras, un gris derrière un texte se lit mal.
    succes = NOIR, succesFond = BLANC, attention = NOIR, attentionFond = BLANC,
    doux = BLANC, fondDiscret = BLANC,
    // Ce qui se touche est cerné de noir ; une page, qui n'est qu'une image, de gris.
    ligne = GRIS_CLAIR, cadre = NOIR, creux = BLANC, segment = NOIR, bordFort = NOIR, discret = GRIS_FONCE, bordure = 2.dp,
    partie = BLANC, partieEnFeuille = BLANC, surPartie = NOIR,
    page = BLANC, notes = NOIR, bordPage = GRIS_CLAIR, feuilleProche = BLANC, feuilleLointaine = BLANC,
    etoile = NOIR, voile = Color.Transparent,
)

/**
 * L'accent d'une formation, tel qu'on le montre ici : sa couleur calmée, claire ou sombre selon l'appli ; celui de l'appli
 * si elle n'en a pas ; noir sur liseuse. Pour toute une page, plutôt [AccentFormation].
 */
@Composable
fun accentDe(couleur: String?): Color {
    if (estEink) return MaterialTheme.colorScheme.onSurface
    val teintes = remember(couleur) { CouleursFormation.de(couleur) }
    return Color(if (LocalNuancier.current.sombre) teintes.sombre else teintes.clair)
}

/** Le fond du carré d'une formation, et ses lettres ; blanc sur liseuse, où il est cerné et ses lettres noires. */
@Composable
fun fondSigle(couleur: String?): Color {
    if (estEink) return MaterialTheme.colorScheme.surface
    val teintes = remember(couleur) { CouleursFormation.de(couleur) }
    return Color(if (LocalNuancier.current.sombre) teintes.sigleSombre else teintes.clair)
}
val encreSigle: Color
    @Composable get() = if (estEink) MaterialTheme.colorScheme.onSurface else Color.White

/**
 * Tout ce qui est dedans prend l'accent de cette formation (`colorScheme.primary` : ma partie, bouton principal, lien, onglet
 * choisi ; `primaryContainer`, sa teinte). `couleur` null ou illisible : l'accent de l'appli. Sans effet sur liseuse.
 */
@Composable
fun AccentFormation(couleur: String?, contenu: @Composable () -> Unit) {
    if (estEink) return contenu()
    val accent = accentDe(couleur)
    val sombre = LocalNuancier.current.sombre
    val schema = MaterialTheme.colorScheme
    MaterialTheme(colorScheme = remember(schema, accent) { schema.copy(primary = accent, primaryContainer = teinte(accent, sombre), onPrimaryContainer = accent) }, content = contenu)
}
