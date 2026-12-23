package fr.partitions.lecteur.aide

import android.content.Context
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.click
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.imports.NavigateurNote
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.reglages.Rubrique
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/** L'aide intégrée, lue dans les assets de l'APK, sur la tablette classique et sur la liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class EcranAideTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val compose get() = capture.compose
    private val navigateur = NavigateurNote()
    private val liseuse get() = profil == ProfilsCapture.LISEUSE

    private fun attendre(texte: String, sousChaine: Boolean = false) =
        compose.waitUntil(5_000) { compose.onAllNodesWithText(texte, substring = sousChaine).fetchSemanticsNodes().isNotEmpty() }

    /** Touche le texte `libelle` à l'intérieur d'un paragraphe (là où est le lien). */
    /** Amène le texte entier à l'écran, comme la personne : en défilant, ou avec « Suivante » sur la liseuse. */
    private fun amener(noeud: SemanticsNodeInteraction) {
        val suivante = compose.onAllNodesWithText("Suivante")
        if (suivante.fetchSemanticsNodes().isEmpty()) {
            noeud.performScrollTo()
            return
        }
        repeat(10) {
            val vu = noeud.fetchSemanticsNode()
            if (vu.boundsInRoot.height >= vu.size.height) return
            suivante.onFirst().performClick()
            compose.waitForIdle()
        }
    }

    private fun toucherLien(libelle: String) {
        val noeud = compose.onAllNodesWithText(libelle, substring = true).onFirst()
        amener(noeud)
        val resultats = ArrayList<TextLayoutResult>()
        noeud.fetchSemanticsNode().config[SemanticsActions.GetTextLayoutResult].action!!.invoke(resultats)
        val mise = resultats.first()
        val debut = mise.layoutInput.text.text.indexOf(libelle)
        assertTrue("« $libelle » est dans le texte", debut >= 0)
        val boite = mise.getBoundingBox(debut + libelle.length / 2)
        noeud.performTouchInput { click(Offset(boite.center.x, boite.center.y)) }
    }

    @Test
    fun `la source lit les sujets dans l'ordre conseille`() {
        val source = SourceAide(ApplicationProvider.getApplicationContext<Context>().assets)
        val sujets = source.sujets()
        assertEquals(SourceAide.ORDRE, sujets.map { it.sujet })
        val tablettes = sujets.single { it.sujet == "tablettes" }
        assertEquals("Relier une tablette", tablettes.titre)
        assertEquals(
            "L'appli Partitions garde sur la tablette tout ce qu'il faut pour jouer, même sans réseau : vos parties, celles de vos setlists à venir et vos annotations.",
            tablettes.resume,
        )
        assertEquals("Le mode scène", source.page("scene")!!.titre)
        assertNull(source.page("inconnu"))
        assertNull(source.page("../aide/scene"))
    }

    @Test
    fun `meme ordre que le site, et chaque bouton d'aide des reglages mene a une page`() {
        // La liste du site (serveur/web/aide.py) fait foi : l'appli range ses sujets pareil.
        val site = sequenceOf("../../serveur/web/aide.py", "../serveur/web/aide.py").map(::File).first { it.isFile }
        val slugs = Regex("""\("([a-z0-9-]+)", "[^"]+"\)""").findAll(site.readText().substringAfter("SUJETS = (").substringBefore("\n)"))
            .map { it.groupValues[1] }.toList()
        assertEquals(slugs, SourceAide.ORDRE)
        val source = SourceAide(ApplicationProvider.getApplicationContext<Context>().assets)
        for (r in Rubrique.entries) {
            val sujet = r.sujetAide ?: continue
            assertTrue("rubrique ${r.titre} → $sujet", source.page(sujet) != null)
        }
    }

    @Test
    fun `liste des sujets`() {
        capture.afficher { EcranAide(navigateur) }
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()
        attendre("Bien démarrer")
        capture.photographier("aide-liste")
        // Un sujet de la première page (sur la liseuse, les 18 sujets tiennent sur plusieurs pages).
        compose.onNodeWithText("Importer des partitions").performClick()
        assertEquals(listOf<Any>(RouteSujetAide("importer")), navigateur.routes)
        compose.onNodeWithContentDescription("Retour").performClick()
        assertEquals(1, navigateur.retours)
    }

    @Test
    fun `un sujet, ses liens et ses pages`() {
        capture.afficher { EcranSujetAide(RouteSujetAide("demarrer"), navigateur) }
        attendre("Bien démarrer")
        compose.onNodeWithTag("ecran:Aide").assertIsDisplayed()
        // Le gras ne laisse pas ses étoiles, les titres numérotés restent des titres.
        compose.onNodeWithText("1. Ajouter les autres comptes").assertIsDisplayed()
        assertTrue(compose.onAllNodesWithText("**", substring = true).fetchSemanticsNodes().isEmpty())
        capture.photographier("aide-sujet")
        // Un lien vers un autre sujet l'ouvre.
        toucherLien("Formations et pupitres")
        assertEquals(listOf<Any>(RouteSujetAide("formations")), navigateur.routes)
    }

    @Test
    fun `une longue page se lit ecran par ecran sur la liseuse`() {
        // Une page plus longue que l'écran (les vraies pages tiennent encore sur un écran).
        val texte = "# Longue page\n\n" + (1..12).joinToString("\n\n") { "## Partie $it\n\nUn paragraphe assez long pour remplir l'écran, avec **du gras** et un [lien](scene.md), répété plusieurs fois pour la page $it." }
        val page = MarkdownAide.lire("longue", texte)
        capture.afficher { PageDefilee { ContenuPage(page, navigateur) } }
        attendre("Partie 1")
        if (liseuse) {
            // Pas de défilement lancé en e-ink : des sauts d'un écran à l'autre, sans animation.
            attendre("Page 1 sur", sousChaine = true)
            compose.onNodeWithText("Précédente").assertIsNotEnabled()
            compose.onNodeWithText("Suivante").performClick()
            attendre("Page 2 sur", sousChaine = true)
            capture.photographier("aide-page2")
            while (compose.onAllNodesWithText("Tous les sujets d'aide").fetchSemanticsNodes().isEmpty()) {
                compose.onNodeWithText("Suivante").performClick()
                compose.waitForIdle()
            }
            compose.onNodeWithText("Suivante").assertIsNotEnabled()
        } else {
            assertTrue(compose.onAllNodesWithText("Page 1 sur", substring = true).fetchSemanticsNodes().isEmpty())
        }
    }

    @Test
    fun `un sujet absent propose la liste`() {
        capture.afficher { EcranSujetAide(RouteSujetAide("absent"), navigateur) }
        attendre("Page d'aide introuvable")
        compose.onNodeWithText("Voir tous les sujets").performClick()
        assertEquals(listOf<Any>(RouteAide), navigateur.routes)
    }

    @Test
    fun `le bouton d'aide ouvre le sujet, ou la liste`() {
        capture.afficher {
            androidx.compose.foundation.layout.Row {
                BoutonAide(navigateur, "pedale")
                BoutonAide(navigateur)
            }
        }
        compose.onAllNodesWithContentDescription("Aide")[0].performClick()
        compose.onAllNodesWithContentDescription("Aide")[1].performClick()
        assertEquals(listOf<Any>(RouteSujetAide("pedale"), RouteAide), navigateur.routes)
    }
}
