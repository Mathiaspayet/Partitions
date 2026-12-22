package fr.partitions.lecteur.annotations

import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Annuler / rétablir (A1), avec une base factice : la logique pure de [Historique]. */
class HistoriqueTest {
    /** Une « base » en mémoire : uuid → dessin, plus les uuid supprimés (pierres tombales). */
    private class BaseFactice : EcrivainAnnotations {
        val vivantes = LinkedHashMap<String, CopieAnnotation>()
        val supprimees = HashSet<String>()
        var compteur = 0

        override suspend fun creer(copie: CopieAnnotation): String {
            val uuid = "nouveau-${++compteur}"
            vivantes[uuid] = copie
            return uuid
        }

        override suspend fun supprimer(uuid: String): Boolean {
            val ok = vivantes.remove(uuid) != null
            if (ok) supprimees.add(uuid)
            return ok
        }

        override suspend fun remplacerDessin(uuid: String, dessin: JsonObject): Boolean {
            val a = vivantes[uuid] ?: return false
            vivantes[uuid] = a.copy(dessin = dessin)
            return true
        }
    }

    private fun dessin(x: Double) = JsonObject(mapOf("x" to JsonPrimitive(x)))
    private fun copie(x: Double) = CopieAnnotation("partie", 0, "symbole", dessin(x))

    @Test
    fun `annuler une creation la supprime, retablir la recree sous un nouvel uuid`() = runBlocking {
        val base = BaseFactice()
        val h = Historique()
        base.vivantes["a"] = copie(0.1)
        h.noter(listOf(Operation.Creation("a", copie(0.1))))
        assertTrue(h.peutAnnuler)
        assertFalse(h.peutRefaire)

        assertTrue(h.annuler(base))
        assertTrue("supprimée (pierre tombale), jamais effacée", "a" in base.supprimees)
        assertTrue(base.vivantes.isEmpty())
        assertTrue(h.peutRefaire)

        assertTrue(h.refaire(base))
        assertEquals(1, base.vivantes.size)
        val nouvelle = base.vivantes.keys.single()
        assertNotEquals("une annotation supprimée sur le NAS le reste : nouvel uuid", "a", nouvelle)
        assertEquals(nouvelle, h.courant("a"))
    }

    @Test
    fun `annuler une gomme recree toutes les annotations d'un seul appui`() = runBlocking {
        val base = BaseFactice()
        val h = Historique()
        base.supprimees.addAll(listOf("a", "b"))
        h.noter(listOf(Operation.Suppression("a", copie(0.1)), Operation.Suppression("b", copie(0.2))))
        assertTrue(h.annuler(base))
        assertEquals(2, base.vivantes.size)
        assertEquals(setOf(0.1, 0.2), base.vivantes.values.map { (it.dessin["x"] as JsonPrimitive).content.toDouble() }.toSet())
        // Rétablir supprime les annotations recréées (leurs nouveaux uuid).
        assertTrue(h.refaire(base))
        assertTrue(base.vivantes.isEmpty())
        assertTrue(h.courant("a") in base.supprimees)
        assertTrue(h.courant("b") in base.supprimees)
    }

    @Test
    fun `une modification apres une recreation vise le nouvel uuid`() = runBlocking {
        val base = BaseFactice()
        val h = Historique()
        // 1. on gomme « a » ; 2. on annule (a recréée en nouveau-1) ; 3. on déplace nouveau-1 ; 4. on annule le déplacement.
        base.supprimees.add("a")
        h.noter(listOf(Operation.Suppression("a", copie(0.1))))
        h.annuler(base)
        val recreee = h.courant("a")
        base.remplacerDessin(recreee, dessin(0.5))
        h.noter(listOf(Operation.Modification(recreee, dessin(0.1), dessin(0.5))))
        assertFalse("une nouvelle action oublie le « rétablir »", h.peutRefaire)
        h.annuler(base)
        assertEquals(dessin(0.1), base.vivantes.getValue(recreee).dessin)
        h.refaire(base)
        assertEquals(dessin(0.5), base.vivantes.getValue(recreee).dessin)
    }

    @Test
    fun `une annotation disparue entre-temps ne bloque pas l'historique`() = runBlocking {
        val base = BaseFactice()
        val h = Historique()
        h.noter(listOf(Operation.Modification("absente", dessin(0.1), dessin(0.2))))
        assertTrue(h.annuler(base))
        assertTrue(h.refaire(base))
        assertFalse(h.refaire(base))
    }

    @Test
    fun `liste vide non notee, limite respectee, vider oublie tout`() = runBlocking {
        val base = BaseFactice()
        val h = Historique(limite = 3)
        h.noter(emptyList())
        assertFalse(h.peutAnnuler)
        repeat(5) { i -> h.noter(listOf(Operation.Creation("c$i", copie(i / 10.0)))) }
        var n = 0
        while (h.annuler(base)) n++
        assertEquals(3, n)
        h.vider()
        assertFalse(h.peutAnnuler)
        assertFalse(h.peutRefaire)
    }
}
