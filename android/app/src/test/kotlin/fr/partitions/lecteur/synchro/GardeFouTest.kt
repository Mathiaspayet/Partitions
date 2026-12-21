package fr.partitions.lecteur.synchro

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.ApiServeurSimule
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.synchro.ApiSynchro
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.ServeurSimule
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant

/**
 * Le garde-fou des 50 % dans l'appli (§6.3 étape 5) : l'indicateur se lit dans la base Room, et la
 * confirmation appelle le vrai moteur du noyau sur la vraie base, contre le NAS simulé du noyau.
 */
@RunWith(AndroidJUnit4::class)
class GardeFouTest {
    private val essai = ConteneurEssai.creer()
    private val conteneur = essai.conteneur
    private val serveur = ServeurSimule(Instant.parse("2026-12-21T18:00:00Z"))
    private val profil = "11111111-1111-4111-8111-111111111111"
    private val oeuvre = "22222222-2222-4222-8222-222222222222"
    private val parties = (1..4).map { "33333333-3333-4333-8333-00000000000$it" }
    private val annotation = "44444444-4444-4444-8444-444444444444"
    private val api = ApiServeurSimule(serveur, profil)
    private val gardeFou = GardeFou(conteneur) { api }

    @After
    fun fermer() = essai.fermer()

    private fun moteur() = MoteurSynchro(conteneur.depot, api, conteneur.horloges, verrou = Mutex())

    private fun leve() = runBlocking { gardeFou.leve().first() }

    /** Quatre parties sur la tablette ; le NAS n'en garde qu'une ; le garde-fou est levé. */
    private fun preparer() {
        conteneur.depot.ecrireEtat(EtatSynchro(utilisateur = profil, epoque = serveur.epoque))
        serveur.creerObjet("utilisateur", profil, buildJsonObject { put("nom_affiche", "Camille"); put("couleur", "#1F4E79") })
        serveur.creerObjet("oeuvre", oeuvre, buildJsonObject { put("titre", "La Marche de Radetzky"); put("compositeur", "Johann Strauss père") })
        for ((i, p) in parties.withIndex()) {
            serveur.creerObjet("partie", p, buildJsonObject {
                put("oeuvre", oeuvre); put("libelle", "Clarinette ${i + 1}")
                put("fichier", buildJsonObject { put("sha256", "c197a4f$i"); put("taille", 1000); put("nb_pages", 3) })
            })
        }
        assertEquals(IssueSynchro.TERMINEE, moteur().synchroniser().issue)
        assertEquals(4, parties.count { conteneur.depot.ligne(it) != null })
        for (p in parties.drop(1)) serveur.mettreALaCorbeille(p, null)
        serveur.viderCorbeille()
        conteneur.depot.ecrireEtat(conteneur.depot.etat().copy(gardeFou = true))
    }

    @Test
    fun `la confirmation retire ce que le NAS n'a plus, envoie d'abord la file et baisse l'indicateur`() {
        preparer()
        assertTrue(leve())
        // Une annotation pas encore envoyée, sur la partie qui reste : elle part d'abord et n'est jamais retirée.
        moteur().creer(TypesObjet.ANNOTATION, annotation, buildJsonObject {
            put("utilisateur", profil); put("partie", parties[0]); put("page", 0); put("type", "trait")
            put("donnees", buildJsonObject { put("couleur", "#000000") })
        })

        val bilan = runBlocking { gardeFou.confirmer() }

        assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
        assertEquals(GardeFou.TEXTE_FAIT, GardeFou.message(bilan))
        assertFalse(conteneur.depot.etat().gardeFou)
        assertFalse(leve())
        assertNotNull(conteneur.depot.ligne(parties[0]))
        for (p in parties.drop(1)) assertNull("retirée : $p", conteneur.depot.ligne(p))
        assertNotNull(conteneur.depot.ligne(annotation))
        assertTrue("la file est partie au NAS", conteneur.depot.lignesEnAttente().isEmpty())
        assertEquals(false, serveur.serialiser(serveur.objets.getValue(annotation)).supprime)
    }

    @Test
    fun `sans garde-fou leve, rien n'est fait`() {
        conteneur.depot.ecrireEtat(EtatSynchro(utilisateur = profil, epoque = serveur.epoque))
        assertFalse(leve())
        val bilan = runBlocking { gardeFou.confirmer() }
        assertEquals(IssueSynchro.TERMINEE, bilan.issue)
        assertEquals("Rien à confirmer : aucun retrait n'attend.", GardeFou.message(bilan))
    }

    @Test
    fun `en scene, rien n'est retire et l'indicateur reste leve`() {
        preparer()
        runBlocking { conteneur.etatScene.entrer() }
        val bilan = runBlocking { gardeFou.confirmer() }
        assertEquals(IssueSynchro.SCENE, bilan.issue)
        assertEquals("Mode scène : rien n'a été retiré. Réessayez après le concert.", GardeFou.message(bilan))
        assertTrue(leve())
        assertEquals(4, parties.count { conteneur.depot.ligne(it) != null })
    }

    @Test
    fun `NAS injoignable, rien n'est retire et la personne sait quoi faire`() {
        preparer()
        val eteint = object : ApiSynchro {
            override fun moi(): ReponseMoi = throw NasInjoignable("éteint")
            override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage = throw NasInjoignable("éteint")
            override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi = throw NasInjoignable("éteint")
            override fun modifierMoi(requete: RequeteMoi): ReponseMoi = throw NasInjoignable("éteint")
        }
        val bilan = runBlocking { GardeFou(conteneur) { eteint }.confirmer() }
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, bilan.issue)
        assertEquals("${NasInjoignable.TEXTE} ${GardeFou.TEXTE_PAS_ENCORE}", GardeFou.message(bilan))
        assertTrue(leve())
        assertEquals(4, parties.count { conteneur.depot.ligne(it) != null })
    }

    @Test
    fun `une synchro deja en cours, rien n'est fait`() {
        preparer()
        assertTrue(MoteurSynchro.VERROU_GLOBAL.tryLock())
        try {
            val bilan = runBlocking { gardeFou.confirmer() }
            assertEquals(IssueSynchro.DEJA_EN_COURS, bilan.issue)
            assertTrue(GardeFou.message(bilan).startsWith("Une synchronisation est déjà en cours."))
        } finally {
            MoteurSynchro.VERROU_GLOBAL.unlock()
        }
        assertTrue(leve())
    }
}
