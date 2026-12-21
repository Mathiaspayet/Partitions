package fr.partitions.lecteur.aide

import fr.partitions.lecteur.aide.BlocAide.Encadre
import fr.partitions.lecteur.aide.BlocAide.Liste
import fr.partitions.lecteur.aide.BlocAide.Paragraphe
import fr.partitions.lecteur.aide.BlocAide.Titre
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Le Markdown simple de l'aide, lu comme sur le site (serveur/web/aide.py). */
class MarkdownAideTest {
    private fun texte(b: BlocAide) = when (b) {
        is Titre -> MarkdownAide.texte(b.texte)
        is Paragraphe -> MarkdownAide.texte(b.texte)
        is Encadre -> MarkdownAide.texte(b.texte)
        is Liste -> b.elements.joinToString(" | ") { MarkdownAide.texte(it) }
    }

    @Test
    fun `titres, paragraphes, listes et encadres`() {
        val page = MarkdownAide.lire(
            "essai",
            """
            # Le mode scène

            Le mode scène est fait pour le concert :
            **rien ne doit vous surprendre**.

            ## Avant le concert

            1. Ouvrez la setlist
               avant de partir.
            2) Chargez la tablette.
            - Une puce
            * Une autre puce

            > Gardez une liasse papier
            > en secours.
            #### Petit titre
            ##### Trop petit
            """.trimIndent(),
        )
        assertEquals("Le mode scène", page.titre)
        val b = page.blocs
        assertEquals(
            listOf(
                "Le mode scène est fait pour le concert : rien ne doit vous surprendre.",
                "Avant le concert",
                "Ouvrez la setlist avant de partir. | Chargez la tablette.",
                "Une puce | Une autre puce",
                "Gardez une liasse papier en secours.",
                "Petit titre",
                "##### Trop petit",
            ),
            b.map { texte(it) },
        )
        assertTrue(b[0] is Paragraphe)
        assertEquals(2, (b[1] as Titre).niveau)
        assertTrue((b[2] as Liste).numerotee)
        assertFalse((b[3] as Liste).numerotee)
        assertTrue(b[4] is Encadre)
        assertEquals(4, (b[5] as Titre).niveau)
        assertTrue(b[6] is Paragraphe)
    }

    @Test
    fun `sans titre, le nom du sujet sert de titre, et un second titre principal devient intertitre`() {
        val page = MarkdownAide.lire("pedale", "Texte.\n# Premier\n# Second", titreParDefaut = "Pédale")
        assertEquals("Premier", page.titre)
        assertEquals(Titre(2, listOf(Segment("Second"))), page.blocs.last())
        assertEquals("Pédale", MarkdownAide.lire("pedale", "Rien.", titreParDefaut = "Pédale").titre)
    }

    @Test
    fun `gras, italique, code et liens`() {
        assertEquals(
            listOf(
                Segment("Ouvrez "),
                Segment("Réglages", gras = true),
                Segment(", puis "),
                Segment("Pédale", italique = true),
                Segment(" ; tapez "),
                Segment("**pas du gras**", code = true),
                Segment("."),
            ),
            MarkdownAide.enLigne("Ouvrez **Réglages**, puis *Pédale* ; tapez `**pas du gras**`."),
        )
        // Un lien vers un autre sujet s'ouvre dans l'aide ; vers le site ou Internet, seul le texte reste.
        assertEquals(
            listOf(
                Segment("Voir "),
                Segment("Formations et ", sujet = "formations"),
                Segment("pupitres", gras = true, sujet = "formations"),
                Segment(", la page Réglages et le site d'AirTurn."),
            ),
            MarkdownAide.enLigne("Voir [Formations et **pupitres**](formations.md), la page [Réglages](/reglages/) et le site d'[AirTurn](https://www.airturn.com)."),
        )
        assertEquals("formations", MarkdownAide.sujetDuLien("formations.md"))
        assertNull(MarkdownAide.sujetDuLien("../secret.md"))
        assertNull(MarkdownAide.sujetDuLien("https://exemple.fr/page.md"))
        // Une étoile seule ou entre des mots n'est pas de l'italique.
        assertEquals(listOf(Segment("2 * 3 = 6 et note*bene")), MarkdownAide.enLigne("2 * 3 = 6 et note*bene"))
    }

    @Test
    fun `chaque page d'aide du depot se lit sans reste de Markdown et ses liens menent a un sujet existant`() {
        val dossier = File(System.getProperty("partitions.aide") ?: "../../aide")
        val fichiers = dossier.listFiles { f -> f.name.endsWith(".md") }!!.sortedBy { it.name }
        assertTrue(fichiers.size >= 12)
        val sujets = fichiers.map { it.name.removeSuffix(".md") }.toSet()
        for (f in fichiers) {
            val page = MarkdownAide.lire(f.name.removeSuffix(".md"), f.readText())
            assertTrue("${f.name} : titre", page.titre.isNotBlank() && page.titre != page.sujet)
            assertTrue("${f.name} : contenu", page.blocs.isNotEmpty())
            for (b in page.blocs) {
                val t = texte(b)
                assertFalse("${f.name} : « $t »", t.contains("**") || t.contains("](") || t.startsWith("#"))
            }
            val liens = page.blocs.flatMap { b ->
                when (b) {
                    is Titre -> b.texte
                    is Paragraphe -> b.texte
                    is Encadre -> b.texte
                    is Liste -> b.elements.flatten()
                }
            }.mapNotNull { it.sujet }
            for (l in liens) assertTrue("${f.name} : lien vers $l", l in sujets)
        }
    }
}
