package fr.partitions.noyau.integration

import fr.partitions.noyau.annotations.Encre
import fr.partitions.noyau.annotations.PointEncre
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.DepotMemoire
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonPrimitive
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.BeforeClass
import org.junit.Test
import java.io.File
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.time.Instant
import java.time.ZoneId
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * Essai d'intégration contre un VRAI serveur Django (architecture §12.2), lancé par
 * `ci/serveur_de_test.sh` sur une base neuve avec les données de démonstration. Seulement avec
 * `./gradlew :noyau:test -Pintegration` (et `-Ppython=…` pour l'interpréteur du serveur,
 * `-Pserveur=…` pour un autre dossier serveur/). Si le serveur ne démarre pas, l'essai échoue.
 *
 * Parcours : appairage, synchro complète, périmètre et téléchargements, annotation créée hors ligne
 * puis envoyée, conflit entre deux tablettes, révocation (rien n'est effacé), ré-appairage.
 */
class ServeurReelTest {
    companion object {
        private val CODES = listOf("ABCD-EFGH", "JKMN-PQRS", "TVWX-YZ23")
        private lateinit var dossier: File
        private lateinit var serveur: Process
        private var port = 0
        private val adresse get() = "http://127.0.0.1:$port"
        private val depot = File(System.getProperty("partitions.depot") ?: error("propriété partitions.depot absente"))
        private val script get() = File(depot, "ci/serveur_de_test.sh")
        private val python = System.getProperty("partitions.python") ?: "python3"

        private fun environnement(pb: ProcessBuilder) = pb.apply {
            environment()["DOSSIER"] = File(dossier, "serveur").absolutePath
            environment()["PYTHON"] = python
            System.getProperty("partitions.serveur")?.let { environment()["SERVEUR"] = it }
        }

        @JvmStatic
        @BeforeClass
        fun demarrer() {
            dossier = Files.createTempDirectory("partitions-integration").toFile()
            File(dossier, "serveur").mkdirs()
            port = ServerSocket(0).use { it.localPort }
            val journal = File(dossier, "serveur.log")
            serveur = environnement(ProcessBuilder(listOf("bash", script.absolutePath, port.toString()) + CODES))
                .redirectErrorStream(true).redirectOutput(journal).start()
            val limite = System.nanoTime() + TimeUnit.SECONDS.toNanos(120)
            while (true) {
                val pret = runCatching { Socket().use { it.connect(InetSocketAddress("127.0.0.1", port), 500) } }.isSuccess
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

        /** Du code Python dans la base du serveur (révocation, vérifications de l'historique). */
        fun python(code: String): String {
            val p = environnement(ProcessBuilder("bash", script.absolutePath, "--python", code)).redirectErrorStream(true).start()
            val sortie = p.inputStream.bufferedReader().readText()
            assertTrue("python a échoué : $sortie", p.waitFor(60, TimeUnit.SECONDS) && p.exitValue() == 0)
            return sortie.trim()
        }
    }

    /** Horloges d'une tablette : on peut vieillir ses modifications (age_ms) pour départager un conflit. */
    private class HorlogesReglables : Horloges {
        var avance = 0L
        override fun maintenant(): Instant = Instant.now()
        override fun ecouleMs() = System.nanoTime() / 1_000_000 + avance
        override fun boot(): Long? = 1
    }

    /** Une tablette : dépôt en mémoire, client réel, moteur réel. */
    private inner class Tablette(val nom: String) {
        val depot = DepotMemoire()
        val horloges = HorlogesReglables()
        var jeton: String? = null
        var appareil: String? = null
        var horsLigne = false
        val fichiers = File(dossier, "fichiers-$nom").apply { mkdirs() }
        private val eteint = "http://127.0.0.1:" + ServerSocket(0).use { it.localPort } // port fermé : NAS « éteint »
        var client = nouveauClient()
        val moteur = MoteurSynchro(depot, DelegationApi { client }, horloges, versionCode = 1, verrou = Mutex())

        fun nouveauClient() = ClientApi({ listOf(if (horsLigne) eteint else adresse) }, { jeton }, { appareil }, choix = ChoixAdresse(permise = { true }))

        val profil: String get() = depot.etat().utilisateur!!

        fun appairer(code: String) {
            val r = nouveauClient().appairer(adresse, RequeteAppairage(code, "Tablette $nom", "JVM", "essai"))
            jeton = r.jeton
            appareil = r.appareil.uuid
            moteur.apresAppairage(r.utilisateur.uuid, r.epoque)
        }

        fun synchroniser(): BilanSynchro = moteur.synchroniser()

        fun donnees(uuid: String): JsonObject = depot.ligne(uuid)!!.donnees
    }

    /** Le moteur garde la même API ; on change seulement le client derrière (nouveau client = cache vide). */
    private class DelegationApi(val client: () -> ClientApi) : fr.partitions.noyau.synchro.ApiSynchro {
        override fun moi() = client().moi()
        override fun tirer(depuis: Long, limite: Int, complet: Boolean) = client().tirer(depuis, limite, complet)
        override fun envoyer(requete: fr.partitions.noyau.modeles.RequeteEnvoi) = client().envoyer(requete)
        override fun modifierMoi(requete: fr.partitions.noyau.modeles.RequeteMoi) = client().modifierMoi(requete)
    }

    private fun trait(couleur: String) = Encre.donneesTrait(listOf(PointEncre(0.1, 0.1), PointEncre(0.3, 0.2), PointEncre(0.5, 0.4)), couleur, 0.003)

    @Test
    fun `parcours complet d'une tablette contre le vrai serveur`() {
        // 1. Appairage et première synchro complète.
        val a = Tablette("A")
        a.appairer(CODES[0])
        val premier = a.synchroniser()
        assertEquals(premier.message, IssueSynchro.TERMINEE, premier.issue)
        val lignes = a.depot.lignes()
        assertTrue("des œuvres sont arrivées", lignes.count { it.type == TypesObjet.OEUVRE } >= 5)
        assertTrue("des parties sont arrivées", lignes.count { it.type == TypesObjet.PARTIE } >= 10)
        assertNotNull(a.depot.etat().epoque)

        // 2. Périmètre « mes parties » et téléchargements vérifiés (SHA-256).
        val donnees = LignesPerimetre.depuis(a.depot.lignes())
        val aujourdHui = Instant.now().atZone(ZoneId.systemDefault()).toLocalDate()
        val ctx = Perimetre.Contexte(a.profil, Perimetres.MES_PARTIES, true, aujourdHui, Instant.now())
        val aTelecharger = Perimetre.aTelecharger(donnees, ctx)
        assertTrue("le périmètre contient des PDF", aTelecharger.isNotEmpty())
        assertTrue("le périmètre « mes parties » est plus petit que « tout »", aTelecharger.size < Perimetre.aTelecharger(donnees, ctx.copy(perimetre = Perimetres.TOUT)).size)
        val telechargeur = Telechargeur(a.fichiers, a.client, { Long.MAX_VALUE / 4 })
        val passe = telechargeur.telechargerTout(aTelecharger.take(3).map { Telechargeur.AFaire(it.sha256, it.taille) })
        assertEquals(passe.issues.toString(), 3, passe.prets)
        aTelecharger.take(3).forEach { assertEquals(it.sha256, Telechargeur.sha256(telechargeur.fichier(it.sha256))) }
        // Une miniature, pour finir.
        a.client.ouvrir(a.client.cheminMiniature(aTelecharger[0].sha256, 0, 200)).use { assertEquals(200, it.code) }

        // 3. Annotation créée hors ligne, envoyée au retour du réseau.
        val partie = donnees.fichiers.entries.first { it.value.sha256 == aTelecharger[0].sha256 }.key
        val annotation = UUID.randomUUID().toString()
        a.horsLigne = true
        a.client = a.nouveauClient()
        a.moteur.creer(
            TypesObjet.ANNOTATION,
            annotation,
            JsonObject(
                mapOf(
                    "utilisateur" to JsonPrimitive(a.profil), "partie" to JsonPrimitive(partie), "page" to JsonPrimitive(0),
                    "type" to JsonPrimitive("trait"), "donnees" to trait("#000000"),
                ),
            ),
        )
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, a.synchroniser().issue)
        assertEquals(1, a.moteur.file().size)
        a.horsLigne = false
        a.client = a.nouveauClient()
        val envoi = a.synchroniser()
        assertEquals(envoi.message, IssueSynchro.TERMINEE, envoi.issue)
        assertEquals(mapOf(Statuts.APPLIQUE to 1), envoi.statuts)
        assertTrue(a.moteur.file().isEmpty())

        // 4. Une deuxième tablette du même compte reçoit l'annotation.
        val b = Tablette("B")
        b.appairer(CODES[1])
        assertEquals(IssueSynchro.TERMINEE, b.synchroniser().issue)
        assertEquals("#000000", (b.donnees(annotation)["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)

        // 5. Conflit : les deux modifient la même annotation ; celle de B est la plus ancienne et perd.
        a.moteur.modifier(annotation, JsonObject(mapOf("donnees" to trait("#C00000"))))
        a.horloges.avance += 60_000 // modifiée il y a une minute
        b.moteur.modifier(annotation, JsonObject(mapOf("donnees" to trait("#0000C0"))))
        b.horloges.avance += 600_000 // modifiée il y a dix minutes
        assertEquals(mapOf(Statuts.APPLIQUE to 1), a.synchroniser().statuts)
        val conflit = b.synchroniser()
        assertEquals(mapOf(Statuts.CONFLIT to 1), conflit.statuts)
        assertEquals(IssueSynchro.TERMINEE, a.synchroniser().issue)
        for (t in listOf(a, b)) {
            assertEquals("#C00000", (t.donnees(annotation)["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)
            assertTrue(t.moteur.file().isEmpty())
        }
        val traces = python(
            "from bibliotheque.models import Historique; " +
                "print(Historique.objects.filter(action='conflit', objet_uuid='$annotation').count())",
        )
        assertEquals("le perdant est noté dans l'historique", "1", traces.lines().last())

        // 6. Révocation de A : la synchro s'arrête, rien n'est effacé.
        val avant = a.depot.lignes().size
        python(
            "from synchro.models import Appareil; from synchro import services; " +
                "a = Appareil.objects.get(uuid='${a.appareil}'); services.revoquer(a, par=a.utilisateur)",
        )
        val revoquee = a.synchroniser()
        assertEquals(IssueSynchro.JETON_REFUSE, revoquee.issue)
        assertTrue(a.depot.etat().jetonRefuse)
        assertEquals(avant, a.depot.lignes().size)
        aTelecharger.take(3).forEach { assertTrue(telechargeur.present(it.sha256)) }
        // On continue d'annoter hors synchro : rien ne se perd.
        val apres = UUID.randomUUID().toString()
        a.moteur.creer(
            TypesObjet.ANNOTATION,
            apres,
            JsonObject(
                mapOf(
                    "utilisateur" to JsonPrimitive(a.profil), "partie" to JsonPrimitive(partie), "page" to JsonPrimitive(1),
                    "type" to JsonPrimitive("trait"), "donnees" to trait("#008000"),
                ),
            ),
        )
        // Un client neuf (sans preuve d'identité en cache) ne donne jamais son jeton : le NAS dit ne
        // plus connaître l'appareil, l'adresse est écartée.
        a.client = a.nouveauClient()
        assertEquals(IssueSynchro.JETON_REFUSE, a.synchroniser().issue) // l'état « jeton refusé » est gardé
        assertEquals(1, a.moteur.file().size)
        val sansCache = runCatching { a.client.moi() }.exceptionOrNull()
        assertTrue("sans preuve d'identité, NAS jugé injoignable : $sansCache", sansCache is fr.partitions.noyau.reseau.NasInjoignable)

        // 7. Ré-appairage avec un nouveau code : tout repart, l'annotation en attente est envoyée.
        a.appairer(CODES[2])
        a.client = a.nouveauClient()
        val reprise = a.synchroniser()
        assertEquals(reprise.message, IssueSynchro.TERMINEE, reprise.issue)
        assertEquals(mapOf(Statuts.APPLIQUE to 1), reprise.statuts)
        assertFalse(a.depot.etat().jetonRefuse)
        assertTrue(a.moteur.file().isEmpty())
        assertTrue(a.depot.lignes().size > avant)
    }
}
