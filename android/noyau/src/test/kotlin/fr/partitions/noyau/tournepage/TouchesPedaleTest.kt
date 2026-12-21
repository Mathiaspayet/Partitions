package fr.partitions.noyau.tournepage

import fr.partitions.noyau.modeles.JsonApi
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TouchesPedaleTest {
    private val pedale = ReglagesPedale()
        .apprendre(22, ActionPedale.SUIVANTE, "airturn") // flèche droite
        .apprendre(21, ActionPedale.PRECEDENTE)
        .apprendre(CodesTouches.PAGE_DOWN, ActionPedale.MORCEAU_SUIVANT)

    @Test
    fun `seul un appui sans repetition declenche une action`() {
        val t = TouchesPedale(pedale)
        assertEquals(Reaction(true, ActionPedale.SUIVANTE), t.recevoir(22, appui = true, repetition = 0, t = 1000))
        assertEquals(Reaction.AVALEE, t.recevoir(22, appui = true, repetition = 1, t = 1500))
        assertEquals(Reaction.AVALEE, t.recevoir(22, appui = false, repetition = 0, t = 1600))
    }

    @Test
    fun `anti-rebond de 300 ms par touche`() {
        val t = TouchesPedale(pedale)
        assertEquals(ActionPedale.SUIVANTE, t.recevoir(22, true, 0, 1000).action)
        assertEquals(Reaction.AVALEE, t.recevoir(22, true, 0, 1299)) // rebond : avalé, sans action
        assertEquals(ActionPedale.PRECEDENTE, t.recevoir(21, true, 0, 1100).action) // autre touche : libre
        assertEquals(ActionPedale.SUIVANTE, t.recevoir(22, true, 0, 1300).action)
        val reglable = TouchesPedale(pedale.copy(antiRebondMs = 50))
        reglable.recevoir(22, true, 0, 0)
        assertEquals(ActionPedale.SUIVANTE, reglable.recevoir(22, true, 0, 60).action)
    }

    @Test
    fun `une touche inconnue n'est jamais consommee`() {
        val t = TouchesPedale(pedale)
        assertEquals(Reaction.IGNOREE, t.recevoir(66, true, 0, 0))
        assertEquals(Reaction.IGNOREE, t.recevoir(CodesTouches.BACK, true, 0, 0))
    }

    @Test
    fun `volume consomme seulement avec T3`() {
        assertEquals(Reaction.IGNOREE, TouchesPedale(pedale).recevoir(CodesTouches.VOLUME_DOWN, true, 0, 0))
        val t3 = TouchesPedale(pedale.copy(volume = true))
        assertEquals(ActionPedale.SUIVANTE, t3.recevoir(CodesTouches.VOLUME_DOWN, true, 0, 0).action)
        assertEquals(ActionPedale.PRECEDENTE, t3.recevoir(CodesTouches.VOLUME_UP, true, 0, 0).action)
        assertEquals(Reaction.IGNOREE, t3.recevoir(CodesTouches.VOLUME_MUTE, true, 0, 0))
    }

    @Test
    fun `apprentissage`() {
        assertFalse(pedale.peutApprendre(CodesTouches.BACK))
        assertFalse(pedale.peutApprendre(CodesTouches.VOLUME_UP))
        assertTrue(pedale.peutApprendre(CodesTouches.PAGE_UP))
        val a = ApprentissagePedale(ActionPedale.RETOUR)
        assertFalse(a.recevoir(pedale, CodesTouches.HOME, true, 0, null))
        assertNull(a.resultat)
        assertTrue(a.recevoir(pedale, 62, true, 0, "pedale-2"))
        assertTrue(a.recevoir(pedale, 66, true, 0, null)) // déjà appris : la suite est ignorée
        val r = a.resultat!!
        assertEquals(ActionPedale.RETOUR, r.action(62))
        assertEquals(null, r.action(66))
        assertEquals("pedale-2", r.appareil)
        // Réapprendre une touche la déplace vers la nouvelle action.
        assertEquals(ActionPedale.PRECEDENTE, pedale.apprendre(22, ActionPedale.PRECEDENTE).action(22))
        assertEquals(null, pedale.oublier(22).action(22))
    }

    @Test
    fun `pedale deconnectee`() {
        assertTrue(pedale.pedaleDeconnectee(listOf("clavier")))
        assertFalse(pedale.pedaleDeconnectee(listOf("clavier", "airturn")))
        assertFalse(ReglagesPedale().pedaleDeconnectee(emptyList()))
    }

    @Test
    fun `reglages enregistres en JSON`() {
        val texte = JsonApi.encodeToString(ReglagesPedale.serializer(), pedale.copy(volume = true))
        assertEquals(pedale.copy(volume = true), JsonApi.decodeFromString(ReglagesPedale.serializer(), texte))
        assertTrue(texte.contains("\"morceau_suivant\""))
    }
}
