package fr.partitions.lecteur.aide

import fr.partitions.lecteur.ui.reglages.Rubrique
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Les pages d'aide qui décrivent les écrans de la tablette citent les vrais libellés de l'appli.
 *
 * Convention de ces pages : le **gras** sert aux libellés de l'appli (boutons, menus, titres de
 * rubrique), tels qu'ils s'affichent ; un « … » final est ignoré. Un libellé qui n'existe pas (par
 * exemple « Tourner la page », qui est le bouton du lecteur web) laisserait la personne chercher un
 * bouton introuvable. Les libellés sont pris dans res/values (textes_*.xml) et dans les chaînes du
 * code Kotlin de l'appli.
 */
class LibellesAideTest {
    private val aide = sequenceOf(System.getProperty("partitions.aide"), "../../aide", "../aide")
        .filterNotNull().map(::File).first { it.isDirectory }
    private val sources = File("src/main")

    /** Les pages de l'aide qui décrivent la tablette, écran par écran. */
    private val pagesTablette = listOf("lecture", "tablette-pleine", "reglages-tablette")

    private fun normaliser(texte: String) = texte.trim().removeSuffix("…").trim()

    /** Tous les textes de l'appli : chaînes des ressources et chaînes du code. */
    private val libelles: Set<String> by lazy {
        val textes = HashSet<String>()
        File(sources, "res/values").listFiles { f -> f.name.endsWith(".xml") }!!.forEach { f ->
            Regex("""<(?:string|item)[^>]*>(.*?)</(?:string|item)>""", RegexOption.DOT_MATCHES_ALL).findAll(f.readText()).forEach {
                textes += it.groupValues[1].replace("\\'", "'").replace("\\\"", "\"").replace("&amp;", "&")
            }
        }
        File(sources, "kotlin").walkTopDown().filter { it.name.endsWith(".kt") }.forEach { f ->
            Regex(""""((?:[^"\\\n]|\\.)*)"""").findAll(f.readText()).forEach { textes += it.groupValues[1].replace("\\\"", "\"") }
        }
        textes.map(::normaliser).toSet()
    }

    private fun grasDe(page: String): List<String> {
        val texte = File(aide, "$page.md").readText().replace(Regex("\\s+"), " ")
        return Regex("""\*\*(.+?)\*\*""").findAll(texte).map { normaliser(it.groupValues[1]) }.toList()
    }

    @Test
    fun `chaque libelle en gras des pages de la tablette existe dans l'appli`() {
        val introuvables = pagesTablette.flatMap { page -> grasDe(page).filter { it !in libelles }.map { "$page.md : « $it »" } }
        assertEquals("Libellés cités dans l'aide mais absents de l'appli", emptyList<String>(), introuvables)
    }

    @Test
    fun `le controle voit un libelle qui n'existe pas`() {
        assertTrue("Tourner cette page d'un quart de tour" in libelles)
        assertTrue("Ordre de lecture" in libelles) // « Ordre de lecture… » : le « … » est ignoré
        assertTrue("Tourner la page" !in libelles) // le bouton du lecteur web, pas de la tablette
        assertTrue(grasDe("lecture").size >= 10)
    }

    @Test
    fun `le bouton d'aide de la rubrique Tablette mene a la page sur la place`() {
        assertEquals("tablette-pleine", Rubrique.TABLETTE.sujetAide)
        assertEquals("reglages-tablette", Rubrique.AFFICHAGE.sujetAide)
    }
}
