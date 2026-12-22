package fr.partitions.lecteur.integration

import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okio.Buffer
import org.junit.Assert.assertTrue
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.KeyStore
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/**
 * Le proxy inversé de DSM, pour les essais contre le vrai serveur : il reçoit en HTTPS (un vrai certificat,
 * fait par `keytool` pour cet essai seulement) et relaie en HTTP vers Django, avec les en-têtes que DSM
 * ajoute (`X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto: https`).
 *
 * Le créer avant le serveur (qui a besoin de son [adresse]), puis lui donner [cible].
 */
class ProxyInverse : AutoCloseable {
    private val dossier: File = Files.createTempDirectory("partitions-proxy").toFile()
    private val serveur = MockWebServer()
    private val relais = OkHttpClient.Builder().followRedirects(false).readTimeout(60, TimeUnit.SECONDS).build()

    /** Le serveur Django derrière le proxy (`http://127.0.0.1:<port>`). */
    @Volatile var cible: String? = null

    /** Les chemins demandés à travers le proxy. */
    val chemins = CopyOnWriteArrayList<String>()

    /** Ce qui fait accepter ce certificat à un client ; sans cela, il le refuse, comme Android. */
    val confiance: X509TrustManager
    private val contexteServeur: SSLContext

    val adresse: String get() = "https://127.0.0.1:${serveur.port}"

    init {
        val magasin = File(dossier, "certificat.p12")
        val motDePasse = "essai-jetable"
        val p = ProcessBuilder(
            File(System.getProperty("java.home"), "bin/keytool").path, "-genkeypair", "-alias", "proxy", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "2", "-dname", "CN=partitions.exemple.fr", "-ext", "san=dns:localhost,ip:127.0.0.1",
            "-storetype", "PKCS12", "-keystore", magasin.path, "-storepass", motDePasse,
        ).redirectErrorStream(true).start()
        val sortie = p.inputStream.bufferedReader().readText()
        assertTrue("keytool a échoué : $sortie", p.waitFor(60, TimeUnit.SECONDS) && p.exitValue() == 0)

        val cles = KeyStore.getInstance("PKCS12").apply { magasin.inputStream().use { load(it, motDePasse.toCharArray()) } }
        val gestionCles = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(cles, motDePasse.toCharArray()) }
        contexteServeur = SSLContext.getInstance("TLS").apply { init(gestionCles.keyManagers, null, null) }
        val certificats = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("proxy", cles.getCertificate("proxy"))
        }
        confiance = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(certificats) }
            .trustManagers.filterIsInstance<X509TrustManager>().first()

        serveur.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                chemins += request.url.encodedPath
                return try {
                    relayer(request)
                } catch (e: IOException) {
                    MockResponse.Builder().code(502).body("<html>Bad Gateway : ${e.message}</html>").build()
                }
            }
        }
        serveur.useHttps(contexteServeur.socketFactory)
        serveur.start()
    }

    /** Un client qui fait confiance à ce certificat (comme à celui de Let's Encrypt sur la vraie tablette). */
    fun faireConfiance(client: OkHttpClient.Builder): OkHttpClient.Builder =
        client.sslSocketFactory(SSLContext.getInstance("TLS").apply { init(null, arrayOf(confiance), null) }.socketFactory, confiance)

    private fun relayer(demande: RecordedRequest): MockResponse {
        val url = (cible ?: throw IOException("pas de serveur")) + demande.url.encodedPath + (demande.url.encodedQuery?.let { "?$it" } ?: "")
        val entetes = demande.headers.newBuilder()
        // Propres à chaque connexion : OkHttp remet les siens vers Django.
        for (nom in listOf("Host", "Connection", "Content-Length", "Transfer-Encoding", "Accept-Encoding")) entetes.removeAll(nom)
        entetes["X-Real-IP"] = "203.0.113.7"
        entetes["X-Forwarded-For"] = "203.0.113.7"
        entetes["X-Forwarded-Proto"] = "https"
        val corps = demande.body?.toByteArray()?.toRequestBody() ?: if (demande.method in setOf("POST", "PATCH", "PUT")) ByteArray(0).toRequestBody() else null
        val requete = Request.Builder().url(url).headers(entetes.build()).method(demande.method, corps).build()
        return relais.newCall(requete).execute().use { r ->
            val reponse = MockResponse.Builder().code(r.code)
            val octets = r.body.bytes()
            for ((nom, valeur) in r.headers) {
                if (nom.lowercase() !in setOf("content-length", "transfer-encoding", "connection", "content-encoding")) reponse.addHeader(nom, valeur)
            }
            reponse.body(Buffer().write(octets)).build()
        }
    }

    override fun close() {
        serveur.close()
        relais.connectionPool.evictAll()
        dossier.deleteRecursively() // certificat jetable de l'essai
    }
}
