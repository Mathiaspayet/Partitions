package fr.partitions.lecteur.ui.theme

import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.sp
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.lecture.ThemesLecture
import fr.partitions.lecteur.reglages.Apparence
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import kotlin.math.max
import kotlin.math.min

/** La charte (§12.9) : quel thème s'applique, et tout ce qui s'y lit se lit vraiment. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ThemePartitionsTest {
    @get:Rule val compose = createComposeRule()

    @Test
    fun `claire ou sombre - le reglage, sinon l'appareil, et jamais sombre sur liseuse`() {
        fun sombre(a: Apparence, appareil: Boolean, profil: ProfilEcran = ProfilEcran.CLASSIQUE) = apparenceSombre(a, profil, appareil)
        assertFalse(sombre(Apparence.APPAREIL, appareil = false))
        assertTrue(sombre(Apparence.APPAREIL, appareil = true))
        assertFalse(sombre(Apparence.CLAIRE, appareil = true))
        assertTrue(sombre(Apparence.SOMBRE, appareil = false))
        for (a in Apparence.entries) assertFalse(sombre(a, appareil = true, profil = ProfilEcran.EINK))
    }

    @Test
    fun `en scene, l'apparence ne change pas, elle suit en sortant`() {
        var reglages by mutableStateOf(ReglagesAppareil(apparence = Apparence.CLAIRE))
        var enScene by mutableStateOf(true)
        var sombre: Boolean? = null
        compose.setContent { sombre = apparenceSombre(reglages, enScene) }
        compose.runOnIdle { assertEquals(false, sombre) }
        reglages = reglages.copy(apparence = Apparence.SOMBRE)
        compose.runOnIdle { assertEquals("rien ne bouge en scène", false, sombre) }
        enScene = false
        compose.runOnIdle { assertEquals(true, sombre) }
    }

    @Test
    fun `chaque profil a ses couleurs, et l'accent d'une formation ne passe pas sur la liseuse`() {
        var profil by mutableStateOf(ProfilEcran.CLASSIQUE)
        var sombre by mutableStateOf(false)
        lateinit var schema: ColorScheme
        lateinit var nuancier: Nuancier
        lateinit var formes: Formes
        var accent = Color.Unspecified
        var couleur by mutableStateOf<String?>("#1E88E5")
        compose.setContent {
            ThemePartitions(profil, sombre) {
                schema = MaterialTheme.colorScheme
                nuancier = LocalNuancier.current
                formes = LocalFormes.current
                AccentFormation(couleur) { accent = MaterialTheme.colorScheme.primary }
            }
        }
        val teintes = CouleursFormation.de("#1E88E5")
        compose.runOnIdle {
            // Modèle « Cartes » : la table est un ton plus soutenue, les cartes blanches n'ont plus de cadre.
            assertEquals(Color(0xFFEEEFF1), schema.background)
            assertEquals(NUANCIER_CLAIR, nuancier)
            assertNull("de jour, l'image de la page telle quelle", nuancier.filtrePage)
            assertEquals(teintes.clair, accent.toArgb())
        }
        sombre = true
        compose.runOnIdle {
            assertEquals(Color(0xFF111214), schema.background)
            assertEquals(NUANCIER_SOMBRE, nuancier)
            assertEquals(teintes.sombre, accent.toArgb())
        }
        couleur = "pas une couleur"
        compose.runOnIdle { assertEquals("illisible : l'accent de l'appli", schema.primary, accent) }
        profil = ProfilEcran.EINK
        couleur = "#1E88E5"
        compose.runOnIdle {
            assertEquals("la liseuse ne passe jamais en sombre", Color.White, schema.background)
            assertEquals(NUANCIER_EINK, nuancier)
            assertEquals(FORMES_EINK, formes)
            assertEquals(Color.Black, accent)
        }
    }

    /** WCAG : 4,5:1 pour un texte, 3:1 pour un trait qui se touche. */
    @Test
    fun `tout ce qui se lit a assez de contraste, de jour, de nuit et sur liseuse`() {
        for ((nom, s, n) in listOf(Triple("jour", SCHEMA_CLAIR, NUANCIER_CLAIR), Triple("nuit", SCHEMA_SOMBRE, NUANCIER_SOMBRE), Triple("liseuse", SCHEMA_EINK, NUANCIER_EINK))) {
            val fonds = listOf("table" to s.background, "sous la table" to n.fondDiscret, "surface" to s.surface, "doux" to n.doux)
            for ((fond, couleur) in fonds) {
                verifier("$nom : encre sur $fond", s.onSurface, couleur, 7.0)
                verifier("$nom : détail sur $fond", s.onSurfaceVariant, couleur, 4.5)
                verifier("$nom : accent sur $fond", s.primary, couleur, 4.5)
                verifier("$nom : icône muette sur $fond", n.discret, couleur, 3.0)
            }
            for ((fond, couleur) in listOf("table" to s.background, "surface" to s.surface)) verifier("$nom : trait fort sur $fond", n.bordFort, couleur, 3.0)
            verifier("$nom : succès", n.succes, n.succesFond, 4.5)
            verifier("$nom : attention", n.attention, n.attentionFond, 4.5)
            verifier("$nom : attention dans un texte", n.attention, s.background, 4.5)
            verifier("$nom : erreur", s.onErrorContainer, s.errorContainer, 4.5)
            verifier("$nom : bouton principal", s.onPrimary, s.primary, 4.5)
            verifier("$nom : ouvert ou choisi, dans sa teinte", s.onPrimaryContainer, s.primaryContainer, 4.5)
            verifier("$nom : aide dans la teinte", s.onSurfaceVariant, s.primaryContainer, 4.5)
            verifier("$nom : segment à choisir", s.onSurfaceVariant, n.creux, 4.5)
            verifier("$nom : bouton d'une autre partie", n.surPartie, n.partie, 7.0)
            verifier("$nom : le même dans une feuille", n.surPartie, n.partieEnFeuille, 7.0)
            verifier("$nom : notes sur la page", n.notes, n.page, 7.0)
            verifier("$nom : étoile sur la page", n.etoile, n.page, 3.0)
        }
    }

    private fun verifier(quoi: String, encre: Color, fond: Color, minimum: Double) {
        val (a, b) = encre.compositeOver(fond).luminance() + 0.05 to fond.luminance() + 0.05
        val contraste = max(a, b) / min(a, b)
        assertTrue("$quoi : %.2f au lieu de $minimum".format(contraste), contraste >= minimum)
    }

    @Test
    fun `la nuit, le papier d'une image devient la page et le noir ses notes`() {
        val matrice = ThemesLecture.teinter(intArrayOf(0x21, 0x23, 0x26), intArrayOf(0xD4, 0xD7, 0xDB))
        assertEquals(NUANCIER_SOMBRE.page.toArgb(), ThemesLecture.appliquer(matrice, 0xFFFFFFFF.toInt()))
        assertEquals(NUANCIER_SOMBRE.notes.toArgb(), ThemesLecture.appliquer(matrice, 0xFF000000.toInt()))
    }

    /** Une graisse que l'appareil ne saurait pas tirer du fichier variable donnerait la même largeur que sa voisine. */
    @Test
    fun `la police embarquee a vraiment chacune de ses graisses`() {
        val largeurs = mutableListOf<Int>()
        var systeme = 0
        var fine = 0
        compose.setContent {
            val mesureur = rememberTextMeasurer()
            fun largeur(style: TextStyle) = mesureur.measure("Harmonie de démonstration", style.copy(fontSize = 200.sp)).size.width
            for (g in Graisses.TOUTES) largeurs += largeur(TextStyle(fontFamily = InstrumentSans, fontWeight = g))
            fine = largeur(TextStyle(fontFamily = InstrumentSansLiseuse, fontWeight = FontWeight.Normal))
            systeme = largeur(TextStyle(fontWeight = FontWeight.Normal))
        }
        compose.waitForIdle()
        assertEquals("de plus en plus large : $largeurs", largeurs.sorted().distinct(), largeurs)
        assertEquals("sur liseuse, un texte ordinaire est déjà un peu gras", largeurs[Graisses.TOUTES.indexOf(Graisses.CHOIX)], fine)
        assertFalse("ce n'est pas la police d'Android", systeme in largeurs)
    }
}
