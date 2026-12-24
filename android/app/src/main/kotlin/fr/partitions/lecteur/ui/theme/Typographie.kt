package fr.partitions.lecteur.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.runtime.Composable
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R

/** Les graisses de la charte. Toute autre est ramenée à l'une d'elles (`FontWeight.Normal` donne [COURANT]) : les ajouter ici. */
object Graisses {
    /** Texte courant, compositeur, comptes, et l'article d'un titre (« La »). */
    val COURANT = FontWeight(450)
    /** Un onglet, un choix pas pris. */
    val CHOIX = FontWeight(500)
    val BOUTON = FontWeight(560)
    /** Titre d'un morceau, ma partie, bouton principal. */
    val FORT = FontWeight(600)
    val SECTION = FontWeight(620)
    /** L'onglet actif. */
    val ACTIF = FontWeight(640)
    val TITRE = FontWeight(660)
    internal val TOUTES = listOf(COURANT, CHOIX, BOUTON, FORT, SECTION, ACTIF, TITRE, FontWeight(700))
}

/**
 * Instrument Sans (licence OFL, `assets/licences/`) : un seul fichier à graisse variable, une entrée par graisse. Trois
 * retouches dans ce fichier : ♭ et ♯, qu'elle n'a pas (ceux d'Android étaient minuscules : « Mi♭ ») ; et l'apostrophe droite des
 * textes et des titres, dessinée comme la courbe.
 */
@OptIn(ExperimentalTextApi::class)
private fun famille(graisses: List<FontWeight>) = FontFamily(
    graisses.map { Font(R.font.instrument_sans, it, variationSettings = FontVariation.Settings(FontVariation.weight(it.weight))) },
)

internal val InstrumentSans = famille(Graisses.TOUTES)

/** Sur liseuse, jamais plus fin que [Graisses.CHOIX], même si un écran le demande : les traits fins y bavent. */
internal val InstrumentSansLiseuse = famille(Graisses.TOUTES.filter { it >= Graisses.CHOIX })

/**
 * Les tailles de la charte : page (headline…), section et morceau (title…), texte (body…), commandes (label…). Les mêmes sur
 * liseuse.
 */
internal fun typographie(eink: Boolean): Typography {
    val base = Typography()
    fun style(taille: Double, interligne: Int, graisse: FontWeight, approche: Double = 0.0) = base.bodyLarge.copy(
        fontFamily = if (eink) InstrumentSansLiseuse else InstrumentSans, fontWeight = graisse,
        fontSize = taille.sp, lineHeight = interligne.sp, letterSpacing = approche.em,
    )
    return Typography(
        displayLarge = style(40.0, 46, Graisses.TITRE, -0.026),
        displayMedium = style(36.0, 42, Graisses.TITRE, -0.026),
        // Titre d'une page.
        displaySmall = style(32.0, 38, Graisses.TITRE, -0.028),
        // À la une ; nom d'une formation et page intérieure, en grand ; les mêmes au téléphone, un morceau dans sa feuille.
        headlineLarge = style(30.0, 35, Graisses.TITRE, -0.025),
        headlineMedium = style(29.0, 34, Graisses.TITRE, -0.022),
        headlineSmall = style(25.0, 30, Graisses.TITRE, -0.022),
        // Une question, un écran vide, un panneau ; une section ; un morceau.
        titleLarge = style(21.0, 26, Graisses.ACTIF, -0.016),
        titleMedium = style(17.0, 22, Graisses.SECTION, -0.01),
        titleSmall = style(15.0, 19, Graisses.FORT, -0.004),
        bodyLarge = style(16.0, 23, Graisses.COURANT),
        bodyMedium = style(14.5, 20, Graisses.COURANT),
        bodySmall = style(13.0, 17, Graisses.COURANT),
        labelLarge = style(15.5, 20, Graisses.BOUTON),
        labelMedium = style(13.0, 16, Graisses.CHOIX),
        labelSmall = style(12.0, 14, Graisses.CHOIX),
    )
}

/** Le titre d'une page où mène une des entrées de la navigation (« Plus », « Setlists »). Plus petit sur un écran bas. */
val grandTitre: TextStyle
    @Composable get() = if (ecranBas) titrePage else MaterialTheme.typography.displaySmall

/** Le nom d'une formation, et le titre d'une page qui a une flèche de retour. */
val titrePage: TextStyle
    @Composable get() = if (ecranEtroit || ecranBas) MaterialTheme.typography.headlineSmall else MaterialTheme.typography.headlineMedium

/** Dans une carte : le nom d'une rangée, sa valeur dessous, et le titre d'un groupe au-dessus de la carte. */
val titreRangee: TextStyle
    @Composable get() = MaterialTheme.typography.titleMedium.copy(fontWeight = Graisses.FORT, letterSpacing = (-0.008).em)
val valeurRangee: TextStyle
    @Composable get() = MaterialTheme.typography.bodyMedium.copy(fontSize = 14.sp, lineHeight = 19.sp)
val titreGroupe: TextStyle
    @Composable get() = MaterialTheme.typography.labelMedium.copy(lineHeight = 18.sp, fontWeight = Graisses.BOUTON)

/** Le titre d'une carte ou d'un panneau qui porte lui-même ses commandes. */
val titreBloc: TextStyle
    @Composable get() = titreRangee.copy(fontSize = 16.sp, lineHeight = 21.sp)

/** Le texte d'un bouton ; celui d'un choix parmi d'autres (une partie, un instrument, un réglage). */
val texteBouton: TextStyle
    @Composable get() = MaterialTheme.typography.labelLarge.copy(fontSize = 16.sp, lineHeight = 21.sp)
val texteChoix: TextStyle
    @Composable get() = MaterialTheme.typography.labelLarge.copy(fontSize = 15.sp)

/** Des chiffres tous de la même largeur : une colonne de nombres reste alignée. */
val TextStyle.chiffres: TextStyle get() = copy(fontFeatureSettings = "tnum")
