package fr.partitions.lecteur.ui.theme

import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.LocalOverscrollFactory
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.LocalRippleConfiguration
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.reglages.ProfilEcran

/** Le profil d'écran en cours : `LocalProfilEcran.current == ProfilEcran.EINK` → pas d'animation. */
val LocalProfilEcran = staticCompositionLocalOf { ProfilEcran.CLASSIQUE }

/** Vrai sur liseuse e-ink (raccourci pour les écrans). */
val estEink: Boolean
    @Composable get() = LocalProfilEcran.current == ProfilEcran.EINK

/**
 * Les couleurs « métier » que Material n'a pas (mêmes valeurs que la charte du site, serveur/web).
 * En e-ink, tout est ramené aux 4 gris de l'écran.
 */
@Immutable
data class Nuancier(
    val succes: Color,
    val attention: Color,
    val attentionFond: Color,
    val accentFond: Color,
    val ligne: Color,
    val discret: Color,
    /** Épaisseur des bordures (2 dp en e-ink : un trait de 1 dp disparaît). */
    val bordure: Dp,
    /** La feuille de papier à musique, sous une miniature. */
    val page: Color,
    /** Le bord d'une page : un peu plus soutenu qu'un filet, pour que la feuille blanche se détache du papier. */
    val bordPage: Color,
    /** Le trait d'un bouton au repos, d'un menu, d'une poignée. */
    val bordFort: Color,
    /** Le contour d'un champ où l'on écrit : 3:1 au moins sur le papier. */
    val bordChamp: Color,
    /** Ce qui sépare deux boutons posés sur [accentFond]. */
    val accentTrait: Color,
    /** Un ton sous le papier : la zone des archivés, « +2 ». */
    val fondDiscret: Color,
    val etoile: Color,
    /** Ce qui assombrit la page derrière une feuille. */
    val voile: Color,
)

val LocalNuancier = staticCompositionLocalOf { NUANCIER_CLASSIQUE }

/**
 * Les arrondis de l'appli, au même endroit que ses couleurs : un écran ne choisit jamais un rayon lui-même. Presque droits
 * sur liseuse, où une courbe se lit en escalier.
 */
@Immutable
data class Formes(
    /** Une petite page, dans une liste. */
    val page: RoundedCornerShape,
    /** La page d'une vignette. */
    val vignette: RoundedCornerShape,
    /** L'onglet posé dans un coin de la vignette (l'étoile d'un favori). */
    val onglet: RoundedCornerShape,
    val pastille: RoundedCornerShape,
    /** Un bouton d'une feuille, la ligne choisie de la colonne. */
    val bouton: RoundedCornerShape,
    /** Le champ de recherche et ce qui est sur le même rang. */
    val champ: RoundedCornerShape,
    val menu: RoundedCornerShape,
    /** Une feuille qui monte du bas de l'écran. */
    val feuille: RoundedCornerShape,
    /** Le repère de l'entrée choisie, dans la barre du bas. */
    val repere: RoundedCornerShape,
    /** Une puce de filtre, une poignée : des bouts ronds. */
    val puce: RoundedCornerShape,
    /** Le carré d'une formation, à toutes ses tailles. */
    val carre: RoundedCornerShape,
)

val LocalFormes = staticCompositionLocalOf { FORMES_CLASSIQUES }

private val FORMES_CLASSIQUES = Formes(
    page = RoundedCornerShape(6.dp), vignette = RoundedCornerShape(8.dp), onglet = RoundedCornerShape(bottomStart = 8.dp),
    pastille = RoundedCornerShape(8.dp), bouton = RoundedCornerShape(12.dp), champ = RoundedCornerShape(14.dp), menu = RoundedCornerShape(14.dp),
    feuille = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp), repere = RoundedCornerShape(14.dp), puce = RoundedCornerShape(20.dp), carre = RoundedCornerShape(30),
)

private val FORMES_EINK = Formes(
    page = RoundedCornerShape(2.dp), vignette = RoundedCornerShape(4.dp), onglet = RoundedCornerShape(bottomStart = 4.dp),
    pastille = RoundedCornerShape(4.dp), bouton = RoundedCornerShape(4.dp), champ = RoundedCornerShape(4.dp), menu = RoundedCornerShape(6.dp),
    feuille = RoundedCornerShape(6.dp), repere = RoundedCornerShape(9.dp), puce = RoundedCornerShape(20.dp), carre = RoundedCornerShape(15),
)

// --- Charte « papier » (identique au site du NAS) ---
private val PAPIER = Color(0xFFF7F3EA)
private val SURFACE = Color(0xFFFFFDF8)
private val ENCRE = Color(0xFF1D1B17)
private val ACCENT = Color(0xFF1F3A5F)
private val DISCRET = Color(0xFF6A6255)
private val LIGNE = Color(0xFFE4DCCC)
private val DANGER = Color(0xFF9B2C2C)
private val SUCCES = Color(0xFF2F6B3F)
private val ATTENTION = Color(0xFF7F5300)
private val ACCENT_DOUX = Color(0xFFE3E9F1)
private val ATTENTION_DOUX = Color(0xFFF7EBD2)

// --- Les 4 gris d'un écran e-ink ---
private val NOIR = Color(0xFF000000)
private val BLANC = Color(0xFFFFFFFF)
private val GRIS_FONCE = Color(0xFF555555)
private val GRIS_CLAIR = Color(0xFFAAAAAA)

private val SCHEMA_CLASSIQUE: ColorScheme = lightColorScheme(
    primary = ACCENT,
    onPrimary = SURFACE,
    primaryContainer = ACCENT_DOUX,
    onPrimaryContainer = ACCENT,
    secondary = DISCRET,
    onSecondary = SURFACE,
    secondaryContainer = LIGNE,
    onSecondaryContainer = ENCRE,
    tertiary = SUCCES,
    onTertiary = SURFACE,
    background = PAPIER,
    onBackground = ENCRE,
    surface = SURFACE,
    onSurface = ENCRE,
    surfaceVariant = PAPIER,
    onSurfaceVariant = DISCRET,
    surfaceContainerLowest = SURFACE,
    surfaceContainerLow = SURFACE,
    surfaceContainer = SURFACE,
    surfaceContainerHigh = PAPIER,
    surfaceContainerHighest = LIGNE,
    outline = DISCRET,
    outlineVariant = LIGNE,
    error = DANGER,
    onError = SURFACE,
    errorContainer = Color(0xFFF6E0E0),
    onErrorContainer = DANGER,
    surfaceTint = Color.Transparent,
)

private val SCHEMA_EINK: ColorScheme = lightColorScheme(
    primary = NOIR,
    onPrimary = BLANC,
    primaryContainer = BLANC,
    onPrimaryContainer = NOIR,
    secondary = GRIS_FONCE,
    onSecondary = BLANC,
    secondaryContainer = BLANC,
    onSecondaryContainer = NOIR,
    tertiary = NOIR,
    onTertiary = BLANC,
    background = BLANC,
    onBackground = NOIR,
    surface = BLANC,
    onSurface = NOIR,
    surfaceVariant = BLANC,
    onSurfaceVariant = GRIS_FONCE,
    surfaceContainerLowest = BLANC,
    surfaceContainerLow = BLANC,
    surfaceContainer = BLANC,
    surfaceContainerHigh = BLANC,
    surfaceContainerHighest = BLANC,
    outline = NOIR,
    outlineVariant = GRIS_CLAIR,
    error = NOIR,
    onError = BLANC,
    errorContainer = NOIR,
    onErrorContainer = BLANC,
    surfaceTint = Color.Transparent,
    scrim = Color.Transparent,
)

private val NUANCIER_CLASSIQUE = Nuancier(
    succes = SUCCES, attention = ATTENTION, attentionFond = ATTENTION_DOUX, accentFond = ACCENT_DOUX,
    ligne = LIGNE, discret = DISCRET, bordure = 1.dp,
    page = Color.White, bordPage = Color(0xFFD9CFBC), bordFort = Color(0xFFCFC4AE), bordChamp = Color(0xFF8D8270), accentTrait = Color(0xFFC6D0DE),
    fondDiscret = Color(0xFFF0EADD), etoile = Color(0xFFA56A00), voile = Color(0x751D1810),
)

private val NUANCIER_EINK = Nuancier(
    // Les tons se distinguent par le fond : blanc (info, succès), gris clair (attention), noir (erreur).
    succes = NOIR, attention = NOIR, attentionFond = GRIS_CLAIR, accentFond = BLANC,
    ligne = GRIS_CLAIR, discret = GRIS_FONCE, bordure = 2.dp,
    // Ce qui se touche est cerné de noir ; une page, qui n'est qu'une image, de gris.
    page = BLANC, bordPage = GRIS_CLAIR, bordFort = NOIR, bordChamp = NOIR, accentTrait = NOIR,
    fondDiscret = BLANC, etoile = NOIR, voile = Color.Transparent,
)

/** Typographie : un peu plus grande que celle de Material (tablette posée sur un pupitre). */
private fun typographie(eink: Boolean): Typography {
    val base = Typography()
    // En e-ink, le texte courant est un peu plus gras : les gris clairs « bavent » à l'écran.
    val poids = if (eink) FontWeight.Medium else FontWeight.Normal
    fun TextStyle.courant() = copy(fontWeight = poids)
    return base.copy(
        headlineSmall = base.headlineSmall.copy(fontWeight = FontWeight.SemiBold),
        titleLarge = base.titleLarge.copy(fontSize = 24.sp, lineHeight = 30.sp, fontWeight = FontWeight.SemiBold),
        titleMedium = base.titleMedium.copy(fontSize = 18.sp, lineHeight = 24.sp, fontWeight = FontWeight.SemiBold),
        bodyLarge = base.bodyLarge.copy(fontSize = 18.sp, lineHeight = 26.sp).courant(),
        bodyMedium = base.bodyMedium.copy(fontSize = 16.sp, lineHeight = 22.sp).courant(),
        bodySmall = base.bodySmall.copy(fontSize = 14.sp, lineHeight = 20.sp).courant(),
        labelLarge = base.labelLarge.copy(fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold),
    )
}

/** Aucun retour visuel au toucher (e-ink : chaque effet coûterait un rafraîchissement d'écran). */
private object SansIndication : IndicationNodeFactory {
    override fun create(interactionSource: InteractionSource): DelegatableNode = object : Modifier.Node() {}
    override fun equals(other: Any?): Boolean = other === this
    override fun hashCode(): Int = 0
}

/**
 * Le thème de l'appli. Profil EINK (§12.9) : 4 gris, pas d'ombre, bordures de 2 dp, pas de ripple,
 * pas d'effet de fin de liste, cibles tactiles de 56 dp. Les animations sont coupées par chaque
 * écran (`if (estEink)`) et par la navigation.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ThemePartitions(profil: ProfilEcran = ProfilEcran.CLASSIQUE, contenu: @Composable () -> Unit) {
    val eink = profil == ProfilEcran.EINK
    MaterialTheme(
        colorScheme = if (eink) SCHEMA_EINK else SCHEMA_CLASSIQUE,
        typography = typographie(eink),
        shapes = if (eink) {
            Shapes(small = RoundedCornerShape(4.dp), medium = RoundedCornerShape(4.dp), large = RoundedCornerShape(6.dp))
        } else {
            Shapes(small = RoundedCornerShape(6.dp), medium = RoundedCornerShape(10.dp), large = RoundedCornerShape(14.dp))
        },
    ) {
        if (eink) {
            CompositionLocalProvider(
                LocalProfilEcran provides profil,
                LocalNuancier provides NUANCIER_EINK,
                LocalFormes provides FORMES_EINK,
                LocalRippleConfiguration provides null,
                LocalIndication provides SansIndication,
                LocalOverscrollFactory provides null,
                LocalMinimumInteractiveComponentSize provides 56.dp,
                content = contenu,
            )
        } else {
            CompositionLocalProvider(
                LocalProfilEcran provides profil,
                LocalNuancier provides NUANCIER_CLASSIQUE,
                LocalFormes provides FORMES_CLASSIQUES,
                content = contenu,
            )
        }
    }
}
