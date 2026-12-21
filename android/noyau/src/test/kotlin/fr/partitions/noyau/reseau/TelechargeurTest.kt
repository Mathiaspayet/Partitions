package fr.partitions.noyau.reseau

import fr.partitions.noyau.appairage.Appairage
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.MediaType
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody
import okio.Buffer
import okio.BufferedSource
import okio.ForwardingSource
import okio.buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.MessageDigest
import kotlin.random.Random

/** Téléchargement des PDF (§12.4) : reprise, empreinte, erreurs du NAS, place, arrêt du worker. */
class TelechargeurTest {
    private val contenu = Random(7).nextBytes(200_000)
    private val sha = MessageDigest.getInstance("SHA-256").digest(contenu).joinToString("") { "%02x".format(it) }
    private val dossier: File = Files.createTempDirectory("fichiers").toFile().apply { deleteOnExit() }
    private val beaucoup = { Long.MAX_VALUE / 4 }

    /** Une réponse HTTP fabriquée ; `coupeApres` simule une coupure réseau au milieu du corps. */
    private fun reponse(code: Int, corps: ByteArray = ByteArray(0), entetes: Map<String, String> = emptyMap(), coupeApres: Int? = null): Response {
        val envoye = if (coupeApres != null) corps.copyOf(coupeApres) else corps
        val source: BufferedSource = object : ForwardingSource(Buffer().write(envoye)) {
            override fun read(sink: Buffer, byteCount: Long): Long {
                val n = super.read(sink, byteCount)
                if (n == -1L && coupeApres != null) throw IOException("connexion coupée")
                return n
            }
        }.buffer()
        val body = object : ResponseBody() {
            override fun contentType(): MediaType? = null
            override fun contentLength() = corps.size.toLong()
            override fun source() = source
        }
        return Response.Builder().request(Request.Builder().url("http://192.168.1.2:8050/").build()).protocol(Protocol.HTTP_1_1)
            .code(code).message("").apply { entetes.forEach { (k, v) -> header(k, v) } }.body(body).build()
    }

    /** Faux NAS qui sert `contenu` en respectant Range et If-Range, avec des réponses forcées au besoin. */
    private inner class FauxNas(val forcees: ArrayDeque<(Long) -> Response> = ArrayDeque()) : SourceFichiers {
        val demandes = mutableListOf<Triple<String, Long, String?>>()
        override fun ouvrir(chemin: String, debut: Long, etag: String?): Response {
            demandes += Triple(chemin, debut, etag)
            forcees.removeFirstOrNull()?.let { return it(debut) }
            if (debut == 0L || etag != sha) return reponse(200, contenu)
            if (debut >= contenu.size) return reponse(416, entetes = mapOf("Content-Range" to "bytes */${contenu.size}"))
            return reponse(206, contenu.copyOfRange(debut.toInt(), contenu.size), mapOf("Content-Range" to "bytes $debut-${contenu.size - 1}/${contenu.size}"))
        }
    }

    private fun telechargeur(nas: SourceFichiers, place: () -> Long = beaucoup) = Telechargeur(dossier, nas, place)

    @Test
    fun `un fichier complet est verifie puis renomme`() {
        val nas = FauxNas()
        val t = telechargeur(nas)
        val issue = t.telecharger(sha, contenu.size.toLong())
        assertTrue(issue is Telechargeur.Issue.Pret)
        assertArrayEquals(contenu, t.fichier(sha).readBytes())
        assertFalse(t.partiel(sha).exists())
        assertEquals(Triple("/fichiers/$sha", 0L, null as String?), nas.demandes.single())
        // Déjà là : aucune nouvelle demande.
        assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Pret)
        assertEquals(1, nas.demandes.size)
    }

    @Test
    fun `une coupure garde le partiel, la reprise demande la suite avec If-Range`() {
        val nas = FauxNas(ArrayDeque(listOf({ _: Long -> reponse(200, contenu, coupeApres = 70_000) })))
        val t = telechargeur(nas)
        val premier = t.telecharger(sha, contenu.size.toLong())
        assertTrue(premier is Telechargeur.Issue.Interrompu)
        assertEquals(70_000L, t.partiel(sha).length())
        assertFalse(t.present(sha))

        assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Pret)
        assertEquals(Triple("/fichiers/$sha", 70_000L, sha), nas.demandes.last())
        assertArrayEquals(contenu, t.fichier(sha).readBytes())
    }

    @Test
    fun `sur 200 on repart de zero, sur 416 on efface le partiel`() {
        t200()
        File(dossier, "$sha.pdf").delete()
        val t = telechargeur(FauxNas(ArrayDeque(listOf({ _: Long -> reponse(416) }))))
        t.partiel(sha).writeBytes(contenu.copyOf(5000))
        assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Pret)
        assertArrayEquals(contenu, t.fichier(sha).readBytes())
    }

    private fun t200() {
        // Le NAS a changé le fichier derrière l'ETag : il renvoie 200 et le fichier entier.
        val nas = FauxNas(ArrayDeque(listOf({ _: Long -> reponse(200, contenu) })))
        val t = telechargeur(nas)
        t.partiel(sha).writeBytes(ByteArray(1234) { 9 })
        assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Pret)
        assertArrayEquals(contenu, t.fichier(sha).readBytes())
    }

    @Test
    fun `une empreinte fausse est retentee trois fois puis signalee`() {
        val abime = contenu.copyOf().also { it[10] = (it[10] + 1).toByte() }
        val nas = FauxNas(ArrayDeque(List(3) { { _: Long -> reponse(200, abime) } }))
        val t = telechargeur(nas)
        assertEquals(Telechargeur.Issue.Abime, t.telecharger(sha, contenu.size.toLong()))
        assertEquals(3, nas.demandes.size)
        assertFalse("jamais de fichier non vérifié", t.present(sha))
        assertFalse(t.partiel(sha).exists())
        assertEquals("Fichier abîmé sur le NAS.", Telechargeur.Issue.Abime.MESSAGE)
    }

    @Test
    fun `409 bloque les essais jusqu'a la synchro suivante, 503 garde le partiel`() {
        val nas = FauxNas(ArrayDeque(listOf({ _: Long -> reponse(409) }, { _: Long -> reponse(503, entetes = mapOf("Retry-After" to "300")) })))
        val t = telechargeur(nas)
        assertEquals(Telechargeur.Issue.Altere, t.telecharger(sha, contenu.size.toLong()))
        assertEquals(Telechargeur.Issue.Altere, t.telecharger(sha, contenu.size.toLong()))
        assertEquals("pas de nouvel essai après un 409", 1, nas.demandes.size)

        val suivante = telechargeur(nas) // synchro suivante : nouvel objet
        suivante.partiel(sha).writeBytes(contenu.copyOf(1000))
        assertEquals(Telechargeur.Issue.Indisponible(300), suivante.telecharger(sha, contenu.size.toLong()))
        assertEquals(1000L, suivante.partiel(sha).length())
    }

    @Test
    fun `un 401 remonte au moteur sans rien effacer`() {
        val nas = FauxNas(ArrayDeque(listOf({ _: Long -> reponse(401, """{"erreur": "jeton_invalide", "message": ""}""".toByteArray()) })))
        val t = telechargeur(nas)
        t.partiel(sha).writeBytes(contenu.copyOf(1000))
        val e = runCatching { t.telecharger(sha, contenu.size.toLong()) }.exceptionOrNull()
        assertTrue(e is ErreurApi && e.jetonRefuse)
        assertEquals(1000L, t.partiel(sha).length())
    }

    @Test
    fun `place insuffisante, marge de 500 Mo comprise`() {
        val t = telechargeur(FauxNas(), place = { Telechargeur.MARGE + 50_000 })
        val issue = t.telecharger(sha, contenu.size.toLong())
        assertTrue(issue is Telechargeur.Issue.PlaceInsuffisante)
        assertEquals(150_000L, (issue as Telechargeur.Issue.PlaceInsuffisante).manque)
        assertEquals("Place insuffisante : il manque 0,1 Go.", issue.message)
        assertEquals("2", Telechargeur.enGo(2_000_000_000))
        assertEquals("1,3", Telechargeur.enGo(1_250_000_000))
    }

    @Test
    fun `une passe respecte l'ordre, s'arrete sur demande et quand le NAS se tait`() {
        val autres = List(3) { i -> Random(i).nextBytes(1000 + i) }
        val shas = autres.map { MessageDigest.getInstance("SHA-256").digest(it).joinToString("") { b -> "%02x".format(b) } }
        val ouverts = mutableListOf<String>()
        val nas = object : SourceFichiers {
            override fun ouvrir(chemin: String, debut: Long, etag: String?): Response {
                val i = shas.indexOf(chemin.substringAfterLast('/'))
                ouverts += shas[i]
                if (i == 2) throw NasInjoignable(NasInjoignable.TEXTE)
                return reponse(200, autres[i])
            }
        }
        val t = telechargeur(nas)
        val liste = shas.mapIndexed { i, s -> Telechargeur.AFaire(s, autres[i].size.toLong()) }
        var compte = 0
        val arretee = t.telechargerTout(liste, arrete = { compte++ >= 1 })
        assertEquals(listOf(shas[0]), ouverts)
        assertNull(arretee.arret)
        val passe = t.telechargerTout(liste)
        assertEquals(shas, ouverts.distinct())
        assertEquals(2, passe.prets)
        assertTrue(passe.arret is Telechargeur.Issue.Interrompu)
    }

    @Test
    fun `de bout en bout avec le client et un faux NAS qui sert Range`() {
        val jeton = "jeton-telechargement"
        val appareil = "appareil-1"
        var coupe = true
        val nas = MockWebServer()
        nas.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.url.encodedPath == "/api/v1/identite") {
                    val defi = Regex("\"defi\":\"([^\"]+)\"").find(request.body!!.utf8())!!.groupValues[1]
                    return MockResponse.Builder().code(200).body("""{"preuve": "${Appairage.preuveIdentite(Appairage.empreinte(jeton), defi)}"}""").build()
                }
                if (request.headers["Authorization"] != "Bearer $jeton") return MockResponse.Builder().code(401).build()
                val plage = request.headers["Range"]
                if (plage == null) {
                    // Premier envoi : la moitié du fichier, puis le serveur s'arrête (comme un NAS qui s'éteint).
                    val moitie = contenu.copyOf(contenu.size / 2)
                    return if (coupe) {
                        coupe = false
                        MockResponse.Builder().code(200).body(Buffer().write(moitie)).build()
                    } else {
                        MockResponse.Builder().code(200).addHeader("ETag", "\"$sha\"").body(Buffer().write(contenu)).build()
                    }
                }
                assertEquals("\"$sha\"", request.headers["If-Range"])
                val debut = plage.removePrefix("bytes=").removeSuffix("-").toInt()
                return MockResponse.Builder().code(206).addHeader("Content-Range", "bytes $debut-${contenu.size - 1}/${contenu.size}")
                    .body(Buffer().write(contenu.copyOfRange(debut, contenu.size))).build()
            }
        }
        nas.start()
        try {
            val client = ClientApi({ listOf(nas.url("/").toString()) }, { jeton }, { appareil }, choix = ChoixAdresse(permise = { true }))
            val t = Telechargeur(dossier, client, beaucoup)
            // Le premier envoi ne contient que la moitié : le partiel attend la suite.
            assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Interrompu)
            assertEquals(contenu.size / 2L, t.partiel(sha).length())
            assertTrue(t.telecharger(sha, contenu.size.toLong()) is Telechargeur.Issue.Pret)
            assertArrayEquals(contenu, t.fichier(sha).readBytes())
        } finally {
            nas.close()
        }
    }
}
