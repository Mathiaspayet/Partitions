package fr.partitions.noyau.regles

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import org.junit.Assert.assertEquals
import org.junit.Test

/** Rejoue contrats/normalisation.json. */
class NormalisationTest {
    private val contrat = Contrats.lire("normalisation.json")

    @Test
    fun normaliser() {
        val cas = contrat["normaliser"].arr
        check(cas.size > 10)
        for (element in cas) {
            val (entree, attendu) = element.arr
            assertEquals("normaliser(${entree.str})", attendu.str, Normalisation.normaliser(entree.str))
        }
    }

    @Test
    fun titreTri() {
        for (element in contrat["titre_tri_cas"].arr) {
            val (entree, attendu) = element.arr
            assertEquals("titreTri(${entree.str})", attendu.str, Normalisation.titreTri(entree.str))
        }
    }

    @Test
    fun constantesIdentiquesAuContrat() {
        assertEquals(contrat["remplacements"].obj.mapValues { it.value.str }, Normalisation.REMPLACEMENTS)
        val titre = contrat["titre_tri"].obj
        assertEquals(titre["articles"].arr.map { it.str }.toSet(), Normalisation.ARTICLES)
        assertEquals(titre["longueur_nombres"].int, Normalisation.LONGUEUR_NOMBRES)
    }
}
