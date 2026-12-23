package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.ui.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** La recherche instantanée (accents, articles, ordre) et les textes de dates et d'heures. */
class RechercheEtFormatsTest {
    private data class O(val titre: String, val compositeur: String = "")

    private val oeuvres = listOf(
        O("Marche de Radetzky", "Johann Strauss père"),
        O("Le Beau Danube bleu", "Johann Strauss fils"),
        O("Carmen – Prélude", "Georges Bizet"),
        O("Jésus que ma joie demeure", "Jean-Sébastien Bach"),
        O("Ode à la joie", "Ludwig van Beethoven"),
        O("Œdipe roi", "Igor Stravinsky"),
        O("The Entertainer", "Scott Joplin"),
        O("Maple Leaf Rag", "Scott Joplin"),
    )

    private fun chercher(texte: String) = Recherche.filtrer(oeuvres, texte, titre = { it.titre }, autres = { listOf(it.compositeur) }).map { it.titre }

    @Test
    fun `les accents et les majuscules ne comptent pas`() {
        assertEquals(listOf("Jésus que ma joie demeure"), chercher("jesus"))
        assertEquals(listOf("Jésus que ma joie demeure"), chercher("JÉSUS"))
        assertEquals(listOf("Carmen – Prélude"), chercher("carmen prelude"))
        assertEquals(listOf("Carmen – Prélude"), chercher("Prélude"))
        // La ligature « œ » se tape « oe ».
        assertEquals(listOf("Œdipe roi"), chercher("oedipe"))
    }

    @Test
    fun `chaque mot doit commencer un mot du titre ou du compositeur`() {
        assertEquals(listOf("Le Beau Danube bleu"), chercher("danube"))
        assertEquals(listOf("Le Beau Danube bleu", "Marche de Radetzky"), chercher("strau"))
        assertEquals(listOf("Le Beau Danube bleu"), chercher("strauss fils"))
        assertEquals(emptyList<String>(), chercher("anube"))
        assertEquals(emptyList<String>(), chercher("danube zzz"))
    }

    @Test
    fun `le titre qui commence par la recherche vient d'abord, puis les mots du titre, puis le compositeur`() {
        // « joie » : deux titres contiennent le mot ; ordre alphabétique (sans l'article).
        assertEquals(listOf("Jésus que ma joie demeure", "Ode à la joie"), chercher("joie"))
        // « ma » : « Maple Leaf Rag » commence par « ma… », « Marche » aussi ; « Jésus que ma joie » contient « ma ».
        assertEquals(listOf("Maple Leaf Rag", "Marche de Radetzky", "Jésus que ma joie demeure"), chercher("ma"))
        // « scott » n'est que dans le compositeur : les deux œuvres de Joplin, triées sans l'article.
        assertEquals(listOf("The Entertainer", "Maple Leaf Rag"), chercher("scott"))
    }

    @Test
    fun `une recherche vide garde tout, en ordre alphabetique sans les articles`() {
        val tout = chercher("  ")
        assertEquals(oeuvres.size, tout.size)
        assertEquals("Le Beau Danube bleu", tout.first())
    }

    @Test
    fun `rang de pertinence`() {
        assertEquals(0, Recherche.rang(Recherche.mots("marche de r"), "Marche de Radetzky"))
        assertEquals(1, Recherche.rang(Recherche.mots("radetzky marche"), "Marche de Radetzky"))
        assertEquals(2, Recherche.rang(Recherche.mots("marche strauss"), "Marche de Radetzky", listOf("Johann Strauss")))
        assertNull(Recherche.rang(Recherche.mots("valse"), "Marche de Radetzky", listOf("Johann Strauss")))
    }

    @Test
    fun `une apostrophe ne gene jamais`() {
        val titres = listOf("L'Homme à la moto", "J’veux du soleil", "Un homme et une femme", "Fanfare pour l'homme ordinaire", "Jeux d'enfants", "L'Été indien", "Marche")
        fun trouve(texte: String) = Recherche.filtrer(titres, texte, titre = { it })
        val hommes = setOf("L'Homme à la moto", "Un homme et une femme", "Fanfare pour l'homme ordinaire")
        assertEquals(hommes, trouve("homme").toSet())
        assertEquals("celui qui commence ainsi d'abord", "L'Homme à la moto", trouve("l'homme").first())
        assertEquals(hommes, trouve("l’homme").toSet())
        assertEquals("l'apostrophe est oubliée", listOf("L'Homme à la moto", "Fanfare pour l'homme ordinaire"), trouve("lhomme"))
        for (texte in listOf("jveux", "j'veux", "J’VEUX", "j veux", "veux")) assertEquals(texte, listOf("J’veux du soleil"), trouve(texte))
        assertEquals(listOf("L'Été indien"), trouve("ete"))
        assertEquals(listOf("L'Été indien"), trouve("lete"))
        assertEquals("dès la première lettre", setOf("L'Homme à la moto", "L'Été indien", "Fanfare pour l'homme ordinaire"), trouve("l").toSet())
    }

    @Test
    fun `heures, jours et moments en francais`() {
        assertEquals("20 h 30", Formats.heure("20:30"))
        assertEquals("20 h", Formats.heure("20:00"))
        assertEquals("9 h 05", Formats.heure("09:05"))
        assertNull(Formats.heure(""))
        val jour = LocalDate.of(2026, 12, 21)
        assertEquals("Aujourd'hui", Formats.jour(jour, jour))
        assertEquals("Demain", Formats.jour(jour.plusDays(1), jour))
        assertEquals("Hier", Formats.jour(jour.minusDays(1), jour))
        assertEquals("Jeudi 24 décembre", Formats.jour(jour.plusDays(3), jour))
        assertEquals("Lundi 21 juin 2027", Formats.jour(LocalDate.of(2027, 6, 21), jour))
        assertEquals("Sans date", Formats.jour(null, jour))
        assertEquals("Aujourd'hui à 20 h 30 · Salle des fêtes", Formats.quandEtOu(jour, "20:30", "Salle des fêtes", jour))
        assertEquals("Sans date", Formats.quandEtOu(null, null, " ", jour))

        val paris = ZoneId.of("Europe/Paris")
        val maintenant = Instant.parse("2026-12-21T18:00:00Z")
        assertEquals("aujourd'hui à 18 h 30", Formats.moment(Instant.parse("2026-12-21T17:30:00Z"), maintenant, paris))
        assertEquals("hier à 22 h 12", Formats.moment(Instant.parse("2026-12-20T21:12:00Z"), maintenant, paris))
        assertEquals("le 18 décembre à 21 h 15", Formats.moment(Instant.parse("2026-12-18T20:15:00Z"), maintenant, paris))
        assertEquals("le 18 décembre 2025 à 21 h 15", Formats.moment(Instant.parse("2025-12-18T20:15:00Z"), maintenant, paris))
        assertNull(Formats.instant("pas une date"))
    }

    @Test
    fun `couleurs des formations`() {
        assertEquals(Color(0xFF1F3A5F), lireCouleur("#1F3A5F"))
        assertNull(lireCouleur("bleu"))
        assertNull(lireCouleur(""))
    }
}
