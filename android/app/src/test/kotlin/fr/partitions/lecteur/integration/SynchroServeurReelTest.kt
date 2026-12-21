package fr.partitions.lecteur.integration

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.appairage.ServiceAppairage
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.EnTeteVersionApp
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.BeforeClass
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.util.concurrent.TimeUnit

/**
 * Essai d'intégration de l'APPLI contre un VRAI serveur Django (architecture §12.2), lancé par
 * `ci/serveur_de_test.sh` sur une base neuve avec les données de démonstration. Contrairement à
 * l'essai du noyau (dépôt en mémoire), tout passe ici par les pièces de l'appli : formulaire
 * d'appairage ([ServiceAppairage]), orchestrateur de synchro, base Room (DepotRoom), écritures locales.
 *
 * Seulement avec `./gradlew :app:testDebugUnitTest -Pintegration` (et `-Ppython=…` pour l'interpréteur
 * du serveur, `-Pserveur=…` pour un autre dossier serveur/). Si le serveur ne démarre pas, l'essai échoue.
 */
@RunWith(AndroidJUnit4::class)
class SynchroServeurReelTest {
    companion object {
        private val CODES = listOf("HJKM-NPQR")
        private lateinit var dossier: File
        private lateinit var serveur: Process
        private var port = 0
        private val depotGit = File(System.getProperty("partitions.depot") ?: error("propriété partitions.depot absente"))
        private val script get() = File(depotGit, "ci/serveur_de_test.sh")
        private val python = System.getProperty("partitions.python") ?: "python3"

        private fun environnement(pb: ProcessBuilder) = pb.apply {
            environment()["DOSSIER"] = File(dossier, "serveur").absolutePath
            environment()["PYTHON"] = python
            System.getProperty("partitions.serveur")?.let { environment()["SERVEUR"] = it }
        }

        @JvmStatic
        @BeforeClass
        fun demarrer() {
            dossier = Files.createTempDirectory("partitions-integration-appli").toFile()
            File(dossier, "serveur").mkdirs()
            port = ServerSocket(0).use { it.localPort }
            val journal = File(dossier, "serveur.log")
            serveur = environnement(ProcessBuilder(listOf("bash", script.absolutePath, port.toString()) + CODES))
                .redirectErrorStream(true).redirectOutput(journal).start()
            val limite = System.nanoTime() + TimeUnit.SECONDS.toNanos(120)
            while (true) {
                val pret = try {
                    Socket().use { it.connect(InetSocketAddress("127.0.0.1", port), 500) }
                    true
                } catch (_: java.io.IOException) {
                    false
                }
                if (pret) break
                if (!serveur.isAlive || System.nanoTime() > limite) {
                    serveur.destroy()
                    throw AssertionError("Le serveur de test n'a pas démarré :\n" + journal.readText().takeLast(4000))
                }
                Thread.sleep(250)
            }
        }

        @JvmStatic
        @AfterClass
        fun arreter() {
            if (::serveur.isInitialized) {
                serveur.destroy()
                if (!serveur.waitFor(10, TimeUnit.SECONDS)) serveur.destroyForcibly()
            }
            if (::dossier.isInitialized) dossier.deleteRecursively() // dossier jetable de l'essai
        }

        /** Du code Python dans la base du serveur (vérifications). Renvoie la dernière ligne affichée. */
        fun python(code: String): String {
            val p = environnement(ProcessBuilder("bash", script.absolutePath, "--python", code)).redirectErrorStream(true).start()
            val sortie = p.inputStream.bufferedReader().readText()
            assertTrue("python a échoué : $sortie", p.waitFor(60, TimeUnit.SECONDS) && p.exitValue() == 0)
            return sortie.trim().lines().last()
        }
    }

    // Vraie heure : le serveur juge l'expiration des codes et l'ordre des modifications avec la sienne.
    private val essai = ConteneurEssai.creer(horloges = Horloges.SYSTEME)
    private val c: Conteneur get() = essai.conteneur

    @After
    fun fermer() = essai.fermer()

    /**
     * Le client de l'appli (en-tête X-Version-App compris), mais qui accepte l'adresse http de la machine
     * elle-même (127.0.0.1), que la politique réelle réserve aux adresses du réseau local.
     */
    private fun client() = ClientApi(
        adresses = { c.depot.etat().adresses },
        jeton = { c.coffre.jeton() },
        appareil = { runBlocking { c.reglages.actuels().appareilUuid } },
        base = OkHttpClient.Builder().addInterceptor(EnTeteVersionApp(c.versionCode)).build(),
        choix = ChoixAdresse(permise = { true }),
    )

    @Test
    fun `appairage, synchro, PDF verifies et annotation envoyee au vrai serveur`() {
        c.declencheursSynchro.utiliserClient(client())
        c.declencheursSynchro.placeLibre = { 50_000_000_000L }
        val orchestrateur = c.declencheursSynchro.orchestrateur

        // 1. Appairage par le formulaire : adresse tapée sans « http:// », code en minuscules.
        val r = runBlocking { c.declencheursSynchro.appairage.appairer("127.0.0.1:$port", CODES[0].lowercase()) }
        assertTrue("appairage : $r", r is ServiceAppairage.Resultat.Reussi)
        val etat = c.depot.etat()
        assertTrue(etat.utilisateur != null && c.coffre.jeton() != null)
        assertTrue("http://127.0.0.1:$port" in etat.adresses)

        // 2. Synchro complète : fiches dans Room, PDF du périmètre téléchargés et vérifiés.
        val premier = runBlocking { orchestrateur.synchroniser() }
        assertEquals(premier.message, IssueSynchro.TERMINEE, premier.issue)
        assertEquals(0, premier.fichiersManquants)
        val lignes = c.depot.lignes()
        assertTrue("des œuvres sont arrivées", lignes.count { it.type == TypesObjet.OEUVRE } >= 5)
        assertTrue("des parties sont arrivées", lignes.count { it.type == TypesObjet.PARTIE } >= 10)
        val presents = c.base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }
        assertTrue("des PDF sont sur la tablette", presents.isNotEmpty())
        for (f in presents) {
            val pdf = c.dossiers.pdf(f.sha256)
            assertTrue(pdf.isFile)
            assertEquals("SHA-256 de ${pdf.name}", f.sha256, Telechargeur.sha256(pdf))
            assertEquals(f.taille, pdf.length())
        }
        if (presents.none { c.dossiers.miniature(it.sha256).isFile }) {
            // Pour comprendre l'échec : ce que le NAS répond pour la première vignette.
            val sha = presents.first().sha256
            val detail = client().let { cl -> cl.ouvrir(cl.cheminMiniature(sha, 0, 400), 0, null).use { "${it.code} ${it.body.string().take(500)}" } }
            throw AssertionError("aucune vignette téléchargée ; le NAS répond : $detail")
        }
        // L'état de la tablette et son journal sont arrivés au NAS.
        val appareil = runBlocking { c.reglages.actuels().appareilUuid }
        // (Les champs à zéro ne sont pas envoyés : le serveur les lit comme 0.)
        assertEquals(
            "50000000000 0 1",
            python(
                "from synchro.models import Appareil; a = Appareil.objects.get(uuid='$appareil'); " +
                    "print(a.etat['place_libre'], a.etat.get('fichiers_manquants', 0), a.version_app)",
            ),
        )
        assertTrue(python("from synchro.models import JournalAppareil; print(JournalAppareil.objects.count())").toInt() >= 1)

        // 3. Une annotation écrite sur la tablette (EcrituresLocales) part à la synchro suivante.
        val partie = lignes.first { l ->
            l.type == TypesObjet.PARTIE && presents.any { f -> l.donnees.toString().contains(f.sha256) }
        }.uuid
        val dessin = buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "Respirer ici"); put("taille", 0.025); put("couleur", "#000000") }
        val annotation = runBlocking { c.ecritures.creerAnnotation(partie, 0, "texte", dessin) }
        assertEquals(1, runBlocking { orchestrateur.enAttente() }.file)
        val second = runBlocking { orchestrateur.synchroniser() }
        assertEquals(second.message, IssueSynchro.TERMINEE, second.issue)
        assertEquals(0, runBlocking { orchestrateur.enAttente() }.file)
        assertFalse(c.depot.ligne(annotation.uuid)!!.enAttente)
        assertEquals(
            "Respirer ici",
            python(
                "from bibliotheque.models import Annotation; " +
                    "print(Annotation.objects.get(uuid='${annotation.uuid}').donnees['texte'])",
            ),
        )
    }
}
