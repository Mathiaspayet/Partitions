package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.getValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.TimeZone

/**
 * Sur une liseuse, chaque changement de l'écran est un rafraîchissement (§12.9) : un écran ne doit pas
 * s'afficher par morceaux. Ces essais regardent l'écran image par image pendant que la base répond :
 * les setlists n'apparaissent jamais sans leur état hors ligne, et l'accueil ne dit jamais « Aucune
 * setlist prévue » alors qu'il y en a.
 */
@RunWith(AndroidJUnit4::class)
class ChargementLiseuseTest {
    @get:Rule
    val regle = RegleCapture(ProfilsCapture.LISEUSE)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val fuseau = TimeZone.getDefault()

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(ProfilsCapture.LISEUSE.profil)
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() {
        compose.mainClock.autoAdvance = true
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    private val ligneDeSetlist = SemanticsMatcher("ligne de setlist") {
        it.config.getOrNull(SemanticsProperties.TestTag)?.startsWith("setlist:") == true
    }

    private fun lignes() = compose.onAllNodes(ligneDeSetlist, useUnmergedTree = true).fetchSemanticsNodes().size

    private fun etiquettes() = compose.onAllNodesWithTag("etat-setlist", useUnmergedTree = true).fetchSemanticsNodes().size

    private fun fauxVide() = compose.onAllNodesWithText("Aucune setlist prévue", substring = true).fetchSemanticsNodes().isNotEmpty()

    /**
     * Affiche `ecran` horloge de Compose arrêtée, puis avance image par image (la base, elle, répond en
     * vrai) jusqu'à la première image qui montre des setlists. Renvoie le nombre d'étiquettes d'état
     * de cette image-là ; `chaqueImage` est vérifié sur chaque image d'ici là.
     */
    private fun premiereImageAvecSetlists(ecran: @Composable () -> Unit, chaqueImage: (Int) -> Unit = {}): Int {
        compose.mainClock.autoAdvance = false
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { ecran() } } }
        val fin = System.currentTimeMillis() + 10_000
        var image = 0
        while (true) {
            chaqueImage(image)
            if (lignes() > 0) return etiquettes()
            assertTrue("aucune setlist affichée après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(2)
            image++
        }
    }

    /** Le nombre d'étiquettes une fois tout lu (horloge rendue à Compose). */
    private fun etiquettesAuRepos(): Int {
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        Thread.sleep(300)
        compose.waitForIdle()
        return etiquettes()
    }

    @Test
    fun `liste des setlists - les setlists apparaissent d'un coup, avec leur etat hors ligne`() {
        val premiere = premiereImageAvecSetlists({ EcranSetlists(navigateur) })
        // L'horloge de Compose est arrêtée : l'arbre est encore celui de la première image.
        assertTrue(
            "la première image des setlists montre déjà leur formation",
            compose.onAllNodesWithText("Harmonie de démonstration", substring = true).fetchSemanticsNodes().isNotEmpty(),
        )
        val auRepos = etiquettesAuRepos()
        assertTrue("des setlists à venir ont un état", auRepos > 0)
        assertEquals("la première image des setlists montre déjà leur état (pas de second rafraîchissement)", auRepos, premiere)
    }

    @Test
    fun `accueil - les rubriques arrivent d'un coup, avec les formations et le nom du compte`() {
        // Sans cela, la colonne montre d'abord « Accueil », « Favoris »… puis les formations s'y
        // insèrent : deux rafraîchissements sur une liseuse, et les liens du bas (« Synchronisation »,
        // « Réglages ») descendent sous le doigt qui allait les toucher.
        val formation = "rubrique:" + Rubriques.formation(DonneesEssai.HARMONIE)
        fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
        compose.mainClock.autoAdvance = false
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranBibliotheque(navigateur) } } }
        val fin = System.currentTimeMillis() + 10_000
        var image = 0
        while (!present("rubrique:" + Rubriques.ACCUEIL)) {
            assertTrue("image $image : pas de liens « Synchronisation » avant les rubriques", compose.onAllNodesWithText("Synchronisation").fetchSemanticsNodes().isEmpty())
            assertTrue("aucune rubrique affichée après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(2)
            image++
        }
        assertTrue("image $image : la première image des rubriques montre déjà les formations", present(formation))
        assertTrue(
            "image $image : la première image montre déjà le nom du compte dans le sous-titre",
            compose.onAllNodesWithText("Camille", substring = true).fetchSemanticsNodes().isNotEmpty(),
        )
    }

    @Test
    fun `fiche d'oeuvre - arrive d'un coup, avec son repertoire, jamais toutes vos formations a tort`() {
        // La fiche lue avant les formations se montrait d'abord sans « Au répertoire de : … », avec
        // « Ces choix valent pour toutes vos formations. » (faux : on vient d'une formation), puis se
        // corrigeait un instant après : un message faux et un second rafraîchissement. Qui, de la fiche
        // ou des formations, répond le premier dépend de la charge : on ouvre la fiche plusieurs fois.
        fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
        fun texte(t: String) = compose.onAllNodesWithText(t, substring = true).fetchSemanticsNodes().isNotEmpty()
        var ouverture by mutableStateOf(0)
        compose.mainClock.autoAdvance = false
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                    key(ouverture) { EcranOeuvre(RouteOeuvre(DonneesEssai.RADETZKY, DonneesEssai.HARMONIE), navigateur) }
                }
            }
        }
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            val fin = System.currentTimeMillis() + 10_000
            var image = 0
            compose.mainClock.advanceTimeByFrame()
            while (!present("ma-partie")) {
                assertTrue("ouverture $essaiNo : aucune fiche affichée après $image images", System.currentTimeMillis() < fin)
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(1)
                image++
            }
            val ou = "ouverture $essaiNo, image $image"
            assertTrue("$ou : « Au répertoire de » dès la première image", texte("Au répertoire de : Harmonie de démonstration"))
            assertTrue("$ou : « Ces choix valent pour Harmonie… » dès la première image", texte("Ces choix valent pour Harmonie de démonstration."))
            assertTrue("$ou : jamais « toutes vos formations » en venant d'une formation", !texte("toutes vos formations"))
        }
    }

    @Test
    fun `setlist - le sous-titre arrive avec sa formation, des la premiere image`() {
        // Plusieurs ouvertures : qui, de la setlist ou des formations, répond le premier dépend de la charge.
        var ouverture by mutableStateOf(0)
        compose.mainClock.autoAdvance = false
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) {
                    key(ouverture) { EcranSetlist(RouteSetlist(DonneesEssai.CONCERT_DU_JOUR), navigateur) }
                }
            }
        }
        repeat(25) { essaiNo ->
            ouverture = essaiNo
            val fin = System.currentTimeMillis() + 10_000
            var image = 0
            compose.mainClock.advanceTimeByFrame()
            while (compose.onAllNodesWithText("Concert de Noël").fetchSemanticsNodes().isEmpty()) {
                assertTrue("ouverture $essaiNo : aucune setlist affichée après $image images", System.currentTimeMillis() < fin)
                compose.mainClock.advanceTimeByFrame()
                Thread.sleep(1)
                image++
            }
            assertTrue(
                "ouverture $essaiNo, image $image : la formation est dans le sous-titre dès que la setlist s'affiche",
                compose.onAllNodesWithText("Harmonie de démonstration", substring = true).fetchSemanticsNodes().isNotEmpty(),
            )
        }
    }

    @Test
    fun `accueil - jamais « Aucune setlist prevue » a tort, et les setlists arrivent avec leur etat`() {
        val premiere = premiereImageAvecSetlists({ EcranBibliotheque(navigateur) }) { image ->
            assertTrue("image $image : « Aucune setlist prévue » alors que la tablette en a", !fauxVide())
        }
        val auRepos = etiquettesAuRepos()
        assertTrue("des setlists à venir ont un état", auRepos > 0)
        assertEquals("la première image des setlists montre déjà leur état", auRepos, premiere)
    }
}
