package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieBouton
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Les calculs de mise en page d'une formation, sans écran : colonnes d'instruments, pastilles, pages d'une liseuse. */
class MiseEnPageFormationTest {
    /** Un morceau dont la première partie est la mienne ; « - » devant un nom : pas encore copiée. */
    private fun morceau(cle: String, vararg parties: String): MorceauFormation = MorceauFormation(
        oeuvre = OeuvreResume(cle, cle, cle, "", "", MaPartie.Partie("$cle:0"), favori = false, disponible = true, formations = emptySet(), archiveeDans = emptySet()),
        archive = false,
        parties = parties.mapIndexed { i, p -> PartieBouton("$cle:$i", p.removePrefix("-"), mienne = i == 0, presente = !p.startsWith("-")) },
        nbParties = parties.size + 20,
        vitrine = null,
    )

    private fun texte(cases: List<CaseInstrument>?) = cases!!.joinToString(" | ") {
        when (it) {
            is CaseInstrument.Partie -> it.partie.libelle
            is CaseInstrument.Plus -> "+${it.nombre}"
            CaseInstrument.Vide -> "·"
        }
    }

    @Test
    fun `une colonne par instrument, les rares a la fin, les variantes derriere le plus`() {
        val cases = ColonnesInstruments.ranger(
            listOf(
                morceau("a", "Alto 1", "Alto 2", "Ténor", "Baryton"),
                morceau("b", "Alto 1", "Alto 2", "Ténor", "Baryton", "Soprano"),
                morceau("c", "Alto 1/2", "Ténor 1/2", "Baryton", "Soprano"),
                morceau("d", "Alto 1", "Alto 2", "Ténor 1/2", "Baryton", "Alto 1 (solo alto)", "Ténor (solo)"),
                morceau("e", "Alto 1", "Alto 2", "Ténor", "Baryton"),
            ),
        )
        assertEquals("Alto 2 | Ténor | Baryton | ·", texte(cases["a"]))
        assertEquals("Alto 2 | Ténor | Baryton | Soprano", texte(cases["b"]))
        assertEquals("· | Ténor 1/2 | Baryton | Soprano", texte(cases["c"]))
        assertEquals("« +2 » prend la case libre du bout", "Alto 2 | Ténor 1/2 | Baryton | +2", texte(cases["d"]))
    }

    @Test
    fun `les colonnes suivent l'ordre des parties, a partir de mon instrument`() {
        val cases = ColonnesInstruments.ranger(
            listOf(
                morceau("a", "Alto 1", "Alto 2", "Ténor", "Baryton", "Soprano"),
                morceau("b", "Alto 1", "Ténor", "Soprano"),
                morceau("c", "Alto 1", "Alto 2", "Ténor", "Baryton", "Soprano"),
                morceau("d", "Alto 1", "Alto 2", "Baryton"),
            ),
        )
        assertEquals("Alto 2 | Ténor | Baryton | Soprano", texte(cases["a"]))
        assertEquals("· | Ténor | · | Soprano", texte(cases["b"]))
        assertEquals("Alto 2 | · | Baryton | ·", texte(cases["d"]))
    }

    @Test
    fun `deux tenors dans un morceau ont deux colonnes, et rien n'est perdu quand la place manque`() {
        val morceaux = listOf(morceau("a", "Alto 1", "Alto 2", "Ténor 1", "Ténor 2", "Baryton"), morceau("b", "Alto 1", "Alto 2", "Ténor", "Baryton"))
        assertEquals(4, ColonnesInstruments.nombre(morceaux))
        val tout = ColonnesInstruments.ranger(morceaux)
        assertEquals("Alto 2 | Ténor 1 | Ténor 2 | Baryton", texte(tout["a"]))
        assertEquals("Alto 2 | Ténor | · | Baryton", texte(tout["b"]))
        val serre = ColonnesInstruments.ranger(morceaux, garder = 2)
        assertEquals("Alto 2 | Ténor 1 | +2", texte(serre["a"]))
        assertEquals("Alto 2 | Ténor | +1", texte(serre["b"]))
    }

    @Test
    fun `une variante passe derriere le plus seulement si son instrument a deja une partie`() {
        assertEquals(listOf("Ténor (solo)"), ColonnesInstruments.simples(morceau("a", "Alto 1", "Alto 1 (solo alto)", "Ténor (solo)")).map { it.libelle })
    }

    @Test
    fun `rien de copie - ni pastille ni case`() {
        val m = morceau("a", "-Alto 1", "-Alto 2")
        assertTrue(autresParties(m).isEmpty())
        assertTrue(ColonnesInstruments.ranger(listOf(m)).getValue("a").isEmpty())
        assertTrue("à copier", m.copy(oeuvre = m.oeuvre.copy(disponible = false)).attendue)
    }

    @Test
    fun `autant de pastilles entieres que la place le permet, le reste derriere le plus`() {
        val largeurs = listOf(60.dp, 60.dp, 60.dp)
        assertEquals(3, combienTiennent(largeurs, 3, 48.dp, 180.dp))
        assertEquals("« +1 » demande sa place", 2, combienTiennent(largeurs, 3, 48.dp, 179.dp))
        assertEquals("une variante derrière « +1 »", 2, combienTiennent(largeurs, 4, 48.dp, 200.dp))
        assertEquals(3, combienTiennent(largeurs, 4, 48.dp, 228.dp))
        assertEquals(0, combienTiennent(largeurs, 3, 48.dp, 90.dp))
    }

    @Test
    fun `les pages d'une liseuse se lisent de haut en bas, et une annonce n'est jamais seule en bas`() {
        val cases = listOf("a", "b", "c", "ARCHIVES", "d", "e")
        assertEquals(listOf(listOf(listOf("a", "b", "c"), listOf("ARCHIVES", "d", "e"))), rangerEnColonnes(cases, 3, 2) { it == "ARCHIVES" })
        assertEquals(
            "une case vide pousse l'annonce à la colonne suivante",
            listOf(listOf(listOf("a", "b", "c", null), listOf("ARCHIVES", "d", "e"))), rangerEnColonnes(cases, 4, 2) { it == "ARCHIVES" },
        )
        assertEquals(listOf(listOf(listOf("a", "b")), listOf(listOf("c", null)), listOf(listOf("ARCHIVES", "d")), listOf(listOf("e"))), rangerEnColonnes(cases, 2, 1) { it == "ARCHIVES" })
    }
}
