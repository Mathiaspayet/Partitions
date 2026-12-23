package fr.partitions.lecteur.synchro

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.essai.ReseauEssai
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.etat.MessagesEtat
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.noyau.modeles.Perimetres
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
import java.io.File
import java.time.LocalDate
import java.time.ZoneId

/**
 * La synchro en données mobiles (§12.4), sur un téléphone relié au NAS par son adresse extérieure. D'origine,
 * tout vient comme en Wi-Fi. Si la personne a coupé « Télécharger aussi en 4G et 5G » (le cas de tous les
 * autres essais), les fiches et les annotations passent, mais aucun PDF ni aucune mise à jour : elle sait ce
 * qui attend, peut le télécharger quand même, et tout vient seul en Wi-Fi.
 */
@RunWith(AndroidJUnit4::class)
class DonneesMobilesTest {
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val c get() = essai.conteneur
    private val nas = FauxNas(horloges.maintenant)
    private val orchestrateur get() = c.declencheursSynchro.orchestrateur

    @Before
    fun preparer() {
        nas.brancher(c)
        nas.remplir(LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault()))
        runBlocking {
            c.reglages.modifier { it.copy(perimetre = Perimetres.TOUT, inclureAutreCompte = true, telechargerEnMobile = false) }
            c.declencheursSynchro.appairage.appairer(nas.adresse(), "abcd-2345")
        }
        ReseauEssai.donneesMobiles()
        nas.requetes.clear()
    }

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    private fun synchroniser(memeFacture: Boolean = false, setlist: String? = null) =
        runBlocking { orchestrateur.synchroniser(setlistPrioritaire = setlist, memeFacture = memeFacture) }

    private fun present(partie: String): Boolean {
        val fichier = c.depot.ligne(partie)!!.donnees["fichier"] as JsonObject
        val sha = (fichier["sha256"] as JsonPrimitive).content
        return c.dossiers.pdf(sha).isFile && c.base.fichiers().parSha(sha)?.etat == EtatsFichier.PRESENT
    }

    private fun telechargements() = nas.chemins().filter { it.startsWith("/fichiers/") }

    @Test
    fun `d origine, partitions et mises a jour viennent aussi en 4G`() {
        runBlocking { c.reglages.modifier { it.copy(telechargerEnMobile = ReglagesAppareil().telechargerEnMobile) } }
        nas.proposerApk(2, "1.1")
        val r = synchroniser()
        assertNull(r.attenteWifi)
        assertEquals(0, r.fichiersManquants)
        assertTrue(present(FauxNas.partie(1, "clarinette")))
        runBlocking { c.declencheursSynchro.miseAJour.verifier() }
        assertEquals(2L, c.declencheursSynchro.miseAJour.disponible.value!!.versionCode)
    }

    @Test
    fun `fiches et annotations passent, aucun PDF ne se telecharge sans qu on l ait demande`() {
        val r = synchroniser()
        assertEquals(IssueSynchro.TERMINEE, r.issue)
        // Les fiches sont là, les PDF non, et l'on sait combien ils pèsent (10 PDF de 40 000 octets).
        assertNotNull(c.depot.ligne(FauxNas.partie(1, "clarinette")))
        assertEquals(emptyList<String>(), telechargements())
        assertEquals(AttenteWifi(10, 400_000), r.attenteWifi)
        assertEquals(10, r.fichiersManquants)
        assertNull("ce n'est pas un manque de place", r.placeManquante)

        // Une annotation part quand même : rien ne s'accumule sur le téléphone (règle d'or 5).
        val dessin = buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "Respirer ici"); put("taille", 0.025); put("couleur", "#000000") }
        val annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin) }
        synchroniser()
        assertTrue(annotation.uuid in nas.serveur.objets)

        // La bibliothèque le dit, et mène à l'écran où l'on peut télécharger quand même.
        val message = MessagesEtat.principal(SituationSynchro(c.depot.etat(), jetonPresent = true, dernier = orchestrateur.dernier.value))!!
        assertEquals("Données mobiles : 10 partitions (1 Mo) attendent le Wi-Fi.", message.texte)
        assertEquals(RouteEtatSynchro, message.route)
    }

    @Test
    fun `de retour en Wi-Fi, tout vient a la synchro suivante`() {
        synchroniser()
        ReseauEssai.wifi()
        val r = synchroniser()
        assertNull(r.attenteWifi)
        assertEquals(0, r.fichiersManquants)
        assertTrue(present(FauxNas.partie(5, "trompette")))
        assertNull(MessagesEtat.principal(SituationSynchro(c.depot.etat(), jetonPresent = true, dernier = r)))
    }

    @Test
    fun `telecharger maintenant - tout vient, meme en donnees mobiles`() {
        synchroniser()
        val r = runBlocking { c.declencheursSynchro.synchroniserMaintenant(memeFacture = true) }
        assertNull(r.attenteWifi)
        assertEquals(0, r.fichiersManquants)
        assertTrue(present(FauxNas.partie(1, "clarinette")))
        // Une seule fois : la synchro automatique suivante ne redevient pas permissive.
        c.dossiers.fichiers.listFiles()!!.first { it.name.endsWith(".pdf") }.delete()
        assertEquals(AttenteWifi(1, 40_000), synchroniser().attenteWifi)
    }

    @Test
    fun `tout telecharger une setlist - seulement ses partitions, le reste attend`() {
        val r = synchroniser(setlist = FauxNas.SETLIST)
        assertTrue(present(FauxNas.partie(2, "clarinette")))
        assertTrue(present(FauxNas.partie(2, "trompette")))
        assertFalse(present(FauxNas.partie(1, "clarinette")))
        assertEquals(AttenteWifi(8, 320_000), r.attenteWifi)
    }

    @Test
    fun `le Wi-Fi coupe en route - le reste attend, ce qui est arrive reste`() {
        // Le réseau est relu avant chaque fichier : les trois premiers passent en Wi-Fi.
        var lectures = 0
        c.declencheursSynchro.reseauFacture = { ++lectures > 3 }
        val r = synchroniser()
        assertEquals(AttenteWifi(7, 280_000), r.attenteWifi)
        assertEquals(3, c.dossiers.fichiers.listFiles()!!.count { it.name.endsWith(".pdf") })
    }

    @Test
    fun `mise a jour de l appli - annoncee, telechargee en Wi-Fi ou sur demande`() {
        nas.proposerApk(2, "1.1")
        val maj = c.declencheursSynchro.miseAJour
        runBlocking { maj.verifier() }
        assertNull(maj.disponible.value)
        assertEquals("1.1" to 30_000L, maj.enAttenteDeWifi.value!!.let { it.versionNom to it.taille })
        assertFalse(File(c.dossiers.maj, "partitions-2.apk").exists())

        runBlocking { maj.verifier(memeFacture = true) }
        assertEquals(2L, maj.disponible.value!!.versionCode)
        assertNull("elle n'attend plus", maj.enAttenteDeWifi.value)
        // Déjà téléchargée : rien n'attend, même toujours en données mobiles.
        runBlocking { maj.verifier() }
        assertNull(maj.enAttenteDeWifi.value)
    }
}
