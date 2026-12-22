package fr.partitions.lecteur.synchro

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.time.LocalDate
import java.time.ZoneId

/**
 * Le garde-fou des 50 % dans l'appli (§6.3 étape 5) : « Retirer de la tablette » passe par
 * [OrchestrateurSynchro.confirmerRetrait], sous le même verrou que les synchros, puis le périmètre est
 * recalculé. Vrai moteur du noyau, vraie base Room, faux NAS HTTP ([FauxNas], règles du NAS simulé).
 */
@RunWith(AndroidJUnit4::class)
class GardeFouTest {
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val c get() = essai.conteneur
    private val nas = FauxNas(horloges.maintenant)
    private val aujourdHui: LocalDate = LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault())
    private val orchestrateur get() = c.declencheursSynchro.orchestrateur

    /** Les parties que le NAS garde ; les huit autres sont effacées définitivement sur le site. */
    private val gardees = listOf(FauxNas.partie(1, "clarinette"), FauxNas.partie(1, "trompette"))
    private val effacees = (2..5).flatMap { n -> listOf(FauxNas.partie(n, "clarinette"), FauxNas.partie(n, "trompette")) }

    @Before
    fun brancher() = nas.brancher(c)

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    private fun shaDe(partie: String): String {
        val fichier = c.depot.ligne(partie)!!.donnees["fichier"] as JsonObject
        return (fichier["sha256"] as JsonPrimitive).content
    }

    /**
     * Dix parties et leurs PDF sur la tablette ; sur le site, huit sont mises à la corbeille puis la
     * corbeille est vidée ; le moteur a levé le garde-fou (rien n'a été retiré).
     */
    private fun preparer(): Map<String, String> {
        nas.remplir(aujourdHui, protections = false)
        runBlocking { c.declencheursSynchro.appairage.appairer(nas.adresse(), "abcd-2345") }
        runBlocking { c.reglages.modifier { it.copy(perimetre = Perimetres.TOUT, inclureAutreCompte = true) } }
        assertEquals(IssueSynchro.TERMINEE, runBlocking { orchestrateur.synchroniser() }.issue)
        val shas = (gardees + effacees).associateWith { shaDe(it) }
        for (p in effacees) nas.serveur.mettreALaCorbeille(p, null)
        nas.serveur.viderCorbeille()
        c.depot.ecrireEtat(c.depot.etat().copy(gardeFou = true))
        return shas
    }

    private fun dessin() = buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "Respirer ici"); put("taille", 0.025); put("couleur", "#000000") }

    @Test
    fun `la confirmation retire ce que le NAS n'a plus, envoie d'abord la file, puis recalcule le perimetre`() {
        val shas = preparer()
        // Une annotation pas encore envoyée, sur une partie qui reste : elle part d'abord et n'est jamais retirée.
        val annotation = runBlocking { c.ecritures.creerAnnotation(gardees[0], 0, "texte", dessin()) }
        val patchsAvant = nas.modificationsMoi.size

        val bilan = runBlocking { orchestrateur.confirmerRetrait() }

        assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
        assertEquals(GardeFou.TEXTE_FAIT, GardeFou.message(bilan))
        assertFalse(c.depot.etat().gardeFou)
        for (p in gardees) assertNotNull(c.depot.ligne(p))
        for (p in effacees) assertNull("retirée : $p", c.depot.ligne(p))
        assertTrue(annotation.uuid in nas.serveur.objets)
        assertFalse(c.depot.ligne(annotation.uuid)!!.enAttente)
        // Puis, sous le même verrou, une synchro normale : le périmètre est recalculé (les PDF des
        // parties retirées en sortent, retirés après 7 jours, §12.4) et l'état part au NAS.
        for (p in effacees) assertNotNull("hors périmètre : $p", c.base.fichiers().parSha(shas.getValue(p))!!.horsPerimetreDepuis)
        for (p in gardees) assertNull(c.base.fichiers().parSha(shas.getValue(p))!!.horsPerimetreDepuis)
        assertEquals(IssueSynchro.TERMINEE, orchestrateur.dernier.value!!.issue)
        assertEquals(patchsAvant + 1, nas.modificationsMoi.size)
        assertFalse(orchestrateur.occupee)
    }

    @Test
    fun `pendant une synchro ou une liberation de place, rien n'est fait`() {
        preparer()
        nas.requetes.clear()
        // Le verrou de l'orchestrateur : celui des synchros, de « Libérer de la place » et de l'effacement.
        val bilan = runBlocking { orchestrateur.horsSynchro { orchestrateur.confirmerRetrait() } }
        assertEquals(IssueSynchro.DEJA_EN_COURS, bilan.issue)
        assertTrue(GardeFou.message(bilan).startsWith("Une synchronisation est déjà en cours."))
        assertTrue(c.depot.etat().gardeFou)
        for (p in effacees) assertNotNull(c.depot.ligne(p))
        assertTrue("rien n'est parti au NAS", nas.requetes.isEmpty())
    }

    @Test
    fun `sans garde-fou leve, rien n'est fait`() {
        preparer()
        c.depot.ecrireEtat(c.depot.etat().copy(gardeFou = false))
        val patchsAvant = nas.modificationsMoi.size
        val bilan = runBlocking { orchestrateur.confirmerRetrait() }
        assertEquals(IssueSynchro.TERMINEE, bilan.issue)
        assertEquals("Rien à confirmer : aucun retrait n'attend.", GardeFou.message(bilan))
        for (p in effacees) assertNotNull(c.depot.ligne(p))
        assertEquals("pas de synchro en plus", patchsAvant, nas.modificationsMoi.size)
    }

    @Test
    fun `en scene, rien n'est retire et l'indicateur reste leve`() {
        preparer()
        runBlocking { c.etatScene.entrer() }
        nas.requetes.clear()
        val bilan = runBlocking { orchestrateur.confirmerRetrait() }
        assertEquals(IssueSynchro.SCENE, bilan.issue)
        assertEquals("Mode scène : rien n'a été retiré. Réessayez après le concert.", GardeFou.message(bilan))
        assertTrue(c.depot.etat().gardeFou)
        for (p in effacees) assertNotNull(c.depot.ligne(p))
        assertTrue(nas.requetes.isEmpty())
    }

    @Test
    fun `NAS injoignable, rien n'est retire et la personne sait quoi faire`() {
        preparer()
        nas.close()
        val bilan = runBlocking { orchestrateur.confirmerRetrait() }
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, bilan.issue)
        assertEquals("${NasInjoignable.TEXTE} ${GardeFou.TEXTE_PAS_ENCORE}", GardeFou.message(bilan))
        assertTrue(c.depot.etat().gardeFou)
        for (p in effacees) assertNotNull(c.depot.ligne(p))
        assertFalse(orchestrateur.occupee)
    }
}
