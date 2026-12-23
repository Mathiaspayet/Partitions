package fr.partitions.lecteur.ui.composants

import org.junit.Assert.assertEquals
import org.junit.Test

/** Les pages d'une liste de la liseuse, quand ses lignes n'ont pas toutes la même hauteur. */
class PagesListeTest {
    @Test
    fun `des lignes de hauteurs differentes remplissent les pages, dans l'ordre`() {
        assertEquals(listOf(0..1, 2..4, 5..5), decouperEnPages(listOf(100f, 100f, 100f, 60f, 60f, 100f), 220f))
        assertEquals(emptyList<IntRange>(), decouperEnPages(emptyList(), 220f))
        assertEquals("tout tient juste", listOf(0..1), decouperEnPages(listOf(110f, 110f), 220f))
    }

    @Test
    fun `un titre n'est jamais seul en bas d'une page`() {
        // Le titre (ligne 2) tiendrait, pas la ligne qu'il annonce : les deux passent à la page suivante.
        assertEquals(listOf(0..1, 2..3), decouperEnPages(listOf(80f, 80f, 40f, 80f), 210f) { it == 2 })
        assertEquals("un titre en tête reste avec sa ligne", listOf(0..1, 2..2), decouperEnPages(listOf(40f, 80f, 80f), 130f) { it == 0 })
    }

    @Test
    fun `une ligne plus haute que l'ecran a sa page, et rien ne se perd`() {
        assertEquals(listOf(0..0, 1..1, 2..2), decouperEnPages(listOf(50f, 900f, 50f), 200f))
        val hauteurs = List(57) { if (it % 9 == 0) 48f else 60f + it % 5 * 20f }
        for (disponible in listOf(10f, 150f, 333f, 5000f)) {
            val pages = decouperEnPages(hauteurs, disponible) { it % 9 == 0 }
            assertEquals(hauteurs.indices.toList(), pages.flatMap { it.toList() })
        }
    }
}
