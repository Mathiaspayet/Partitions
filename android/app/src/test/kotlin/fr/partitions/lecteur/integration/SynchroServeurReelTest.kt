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
import javax.imageio.ImageIO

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
        private lateinit var serveur: ServeurDeTest
        private val port get() = serveur.port

        @JvmStatic
        @BeforeClass
        fun demarrer() {
            serveur = ServeurDeTest.demarrer(CODES)
        }

        @JvmStatic
        @AfterClass
        fun arreter() {
            if (::serveur.isInitialized) serveur.arreter()
        }

        /** Du code Python dans la base du serveur (vérifications). Renvoie la dernière ligne affichée. */
        fun python(code: String): String = serveur.python(code)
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
        // Le haut de la première page de chacun, cadré par le NAS (560 × 728).
        for (f in presents) {
            val miniature = c.dossiers.miniatureTitre(f.sha256)
            if (!miniature.isFile) {
                // Pour comprendre l'échec : ce que le NAS répond pour elle.
                val detail = client().let { cl -> cl.ouvrir(cl.cheminMiniatureTitre(f.sha256, 0, 0), 0, null).use { "${it.code} ${it.body.string().take(500)}" } }
                throw AssertionError("miniature de ${f.sha256} non téléchargée ; le NAS répond : $detail")
            }
            val image = ImageIO.read(miniature)
            assertEquals("560 x 728", "${image.width} x ${image.height}")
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
