package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.FANFARE
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.HARMONIE_SAX
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.oeuvreSax
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteFormation
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.noyau.perimetre.Familles
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Les pages de la liseuse sont remplies d'avance, d'après des hauteurs calculées. Une hauteur sous-estimée ne se voit
 * qu'à certaines hauteurs d'écran, où la dernière ligne de la page est écrasée : on en essaie donc beaucoup.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PagesLiseuseTest(largeur: Int, police: Float) {
    companion object {
        /** De la liseuse de poche à la grande liseuse. */
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} dp de large, police {1}")
        fun parametres(): List<Array<Any>> = listOf(arrayOf(412, 1.3f), arrayOf(702, 1f), arrayOf(989, 1f))

        private val HAUTEURS = 780..1300 step 40
    }

    @get:Rule
    val regle = RegleCapture(ProfilsCapture.LISEUSE, police, "w${largeur}dp-h1400dp-port-xhdpi")

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val montage = MontageEssai()
    private var hauteur by mutableIntStateOf(HAUTEURS.first)

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(ProfilsCapture.LISEUSE.profil)
        DonneesEssai.remplir(essai.conteneur)
        EssaiBibliotheque.saxophones(essai.conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
    }

    private fun afficher(contenu: @Composable () -> Unit) = regle.afficher {
        montage.Contenu {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                // Deux boîtes : le fond de l'appli impose sa taille à celle du dehors.
                Box(Modifier.fillMaxSize()) {
                    key(hauteur) { Box(Modifier.fillMaxWidth().height(hauteur.dp).testTag("ecran-essai")) { contenu() } }
                }
            }
        }
    }

    private fun noeuds(vararg debuts: String): List<SemanticsNode> = compose.onAllNodes(
        SemanticsMatcher("dont le repère commence par ${debuts.toList()}") { n ->
            val repere = n.config.getOrNull(SemanticsProperties.TestTag)
            repere != null && debuts.any { repere.startsWith(it) }
        },
        useUnmergedTree = true,
    ).fetchSemanticsNodes()

    private val SemanticsNode.hauteurDp get() = size.height / layoutInfo.density.density

    /** À chaque hauteur d'écran, page après page, jusqu'à la dernière. */
    private fun pourChaquePage(lignes: String, verifier: (String) -> Unit) {
        for (h in HAUTEURS) {
            hauteur = h
            compose.waitUntil(10_000) {
                compose.waitForIdle()
                noeuds(lignes).isNotEmpty()
            }
            assertEquals("l'écran a la hauteur voulue", h.toFloat(), noeuds("ecran-essai").single().hauteurDp, 0.6f)
            var page = 1
            while (true) {
                verifier("écran de $h dp, page $page")
                val suivante = compose.onAllNodesWithText("Suivante").fetchSemanticsNodes().firstOrNull() ?: break
                if (suivante.config.contains(SemanticsProperties.Disabled)) break
                compose.onNodeWithText("Suivante").performClick()
                compose.waitForIdle()
                page++
            }
        }
    }

    /**
     * À chaque hauteur d'écran : aucun morceau ne descend sous le bas de la page, aucun ne manque. Tous ont la même
     * hauteur, archivés ou non : celle du premier rencontré, tout en haut d'une page.
     */
    private fun formationSansEcrasement(ensemble: String) {
        afficher { EcranFormation(RouteFormation(ensemble), NavigateurInerte) }
        val hauteurs = mutableMapOf<Int, Float>()
        val vus = mutableSetOf<String>()
        pourChaquePage("morceau:") { ou ->
            val bas = compose.onAllNodesWithText("Suivante").fetchSemanticsNodes().firstOrNull()?.boundsInRoot?.top ?: noeuds("ecran-essai").single().boundsInRoot.bottom
            for (m in noeuds("morceau:")) {
                // La hauteur d'une vignette suit celle de l'écran : ses pages sont faites de rangs entiers.
                assertEquals("$ou : hauteur d'un morceau", hauteurs.getOrPut(hauteur) { m.hauteurDp }, m.hauteurDp, 0.6f)
                assertTrue("$ou : un morceau sort de la page", m.boundsInRoot.height > 0 && m.positionInRoot.y + m.size.height <= bas + 1)
                vus += m.config[SemanticsProperties.TestTag]
            }
            for (b in noeuds("bouton-partie:", "plus:", "actions:")) assertTrue("$ou : un bouton de ${b.hauteurDp} dp", b.touchBoundsInRoot.height / b.layoutInfo.density.density >= 47.5f)
        }
        assertEquals("aucun morceau perdu entre deux pages", runBlocking { essai.conteneur.bibliotheque.repertoire(ensemble, flowOf(Familles.MES_INSTRUMENTS)).first() }.morceaux.size, vus.size)
    }

    private fun enListe() = runBlocking { essai.conteneur.reglages.ecrireModule("formation.affichage", "liste") }

    @Test
    fun `formation - aucune vignette ni barre de parties n'est ecrasee en bas d'une page`() {
        EssaiBibliotheque.longRepertoire(essai.conteneur)
        formationSansEcrasement(HARMONIE_SAX)
    }

    @Test
    fun `formation d'une seule partie, en vignettes - rien n'est ecrase`() {
        EssaiBibliotheque.fanfare(essai.conteneur)
        formationSansEcrasement(FANFARE)
    }

    @Test
    fun `formation en liste - aucun morceau ni pastille n'est ecrase en bas d'une page`() {
        enListe()
        EssaiBibliotheque.longRepertoire(essai.conteneur)
        formationSansEcrasement(HARMONIE_SAX)
    }

    @Test
    fun `formation d'une seule partie, en liste, sur deux colonnes si la place le permet - rien n'est ecrase`() {
        enListe()
        EssaiBibliotheque.fanfare(essai.conteneur)
        formationSansEcrasement(FANFARE)
    }

    private fun ficheSansEcrasement(cle: String) {
        afficher { EcranOeuvre(RouteOeuvre(oeuvreSax(cle), HARMONIE_SAX), NavigateurInerte) }
        var entiere = 0f
        pourChaquePage("partie:") { ou ->
            for (p in noeuds("partie:")) {
                if (entiere == 0f) entiere = p.hauteurDp
                assertEquals("$ou : hauteur d'une partie", entiere, p.hauteurDp, 0.6f)
            }
        }
    }

    @Test
    fun `fiche - aucune partie n'est ecrasee en bas d'une page`() = ficheSansEcrasement("bolero")

    @Test
    fun `fiche - aucune partie pas encore copiee n'est ecrasee non plus`() = ficheSansEcrasement("espana")
}
