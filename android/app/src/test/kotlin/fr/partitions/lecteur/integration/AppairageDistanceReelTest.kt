package fr.partitions.lecteur.integration

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.EnTeteVersionApp
import fr.partitions.lecteur.appairage.ServiceAppairage
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.runBlocking
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okio.Buffer
import org.junit.After
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.net.ConnectException
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Relier une tablette ou un téléphone hors de la maison (§6.6, §12.11), contre le VRAI serveur Django
 * derrière un vrai HTTPS ([ProxyInverse] : certificat, en-têtes du proxy inversé de DSM). Les codes et le
 * lien du QR sont ceux que fabrique le serveur (`services.creer_codes`, `appairage.lien_qr`).
 *
 * - hors de la maison : le QR relie par https, la première synchro (fiches et PDF) passe par cette seule
 *   adresse, puis `GET /moi` rend celle de la maison ;
 * - à la maison, quand l'https ne marche pas (certificat refusé) : le code court par l'adresse locale, et le
 *   code à distance n'est jamais parti ;
 * - les refus du serveur, pour chaque code qui prendrait le chemin de l'autre.
 *
 * Seulement avec `-Pintegration` (et `-Ppython=…`). Si le serveur ne démarre pas, l'essai échoue.
 */
@RunWith(AndroidJUnit4::class)
class AppairageDistanceReelTest {
    companion object {
        /** L'adresse de la maison donnée par le NAS ; à la maison, le client de l'essai la mène au serveur ([client]). */
        private const val MAISON = "http://192.168.1.10:8050"
        private lateinit var proxy: ProxyInverse
        private lateinit var serveur: ServeurDeTest

        /**
         * Une fois pour tous les essais, mais pas en `@BeforeClass` : Robolectric n'installe le TLS d'Android
         * (Conscrypt) qu'au début du premier essai, et le certificat du proxy doit être servi par le même.
         */
        fun demarrer() {
            if (::serveur.isInitialized) return
            proxy = ProxyInverse()
            serveur = ServeurDeTest.demarrer(listOf("HJKM-NPQR"), adresses = listOf(MAISON, proxy.adresse))
            proxy.cible = serveur.adresse
        }

        @JvmStatic
        @AfterClass
        fun arreter() {
            if (::serveur.isInitialized) serveur.arreter()
            if (::proxy.isInitialized) proxy.close()
        }
    }

    private val essai = ConteneurEssai.creer(horloges = Horloges.SYSTEME)
    private val c: Conteneur get() = essai.conteneur
    private val service get() = c.declencheursSynchro.appairage

    /** Ce que la tablette a voulu envoyer : (schéma et adresse, corps de l'appairage ou null). */
    private val demandes = CopyOnWriteArrayList<Pair<String, String?>>()

    @Before
    fun preparer() {
        demarrer()
        proxy.chemins.clear()
        c.declencheursSynchro.placeLibre = { 50_000_000_000L }
    }

    @After
    fun fermer() = essai.fermer()

    /**
     * Le client de l'appli. `aLaMaison` : l'adresse locale mène au serveur, en direct ; sinon elle ne répond pas.
     * `certificatReconnu` : l'appareil fait confiance au certificat du proxy.
     */
    private fun client(aLaMaison: Boolean, certificatReconnu: Boolean = true) = ClientApi(
        adresses = { c.depot.etat().adresses },
        jeton = { c.coffre.jeton() },
        appareil = { runBlocking { c.reglages.actuels().appareilUuid } },
        base = OkHttpClient.Builder()
            .apply { if (certificatReconnu) proxy.faireConfiance(this) }
            .addInterceptor { chaine ->
                val r = chaine.request()
                val corps = if (r.url.encodedPath.endsWith("/appairage")) Buffer().also { r.body!!.writeTo(it) }.readUtf8() else null
                val adresse = "${r.url.scheme}://${r.url.host}:${r.url.port}"
                demandes += adresse to corps
                if (adresse != MAISON) return@addInterceptor chaine.proceed(r)
                if (!aLaMaison) throw ConnectException("maison hors de portée")
                val nas = serveur.adresse.toHttpUrl()
                chaine.proceed(r.newBuilder().url(r.url.newBuilder().host(nas.host).port(nas.port).build()).build())
            }
            .addInterceptor(EnTeteVersionApp(c.versionCode)).build(),
        choix = ChoixAdresse(),
    )

    private fun codesEnvoyes(): List<Pair<String, String>> = demandes.mapNotNull { (adresse, corps) ->
        corps?.let { adresse to JsonApi.decodeFromString(RequeteAppairage.serializer(), it).code }
    }

    /** « Afficher un code » sur le site, puis le lien du QR code, tel que le serveur l'écrit. */
    private fun afficherUnCode(): Appairage.LectureLien.Valide {
        val lien = serveur.python(
            "from django.contrib.auth import get_user_model; from bibliotheque import appairage; from synchro import services; " +
                "codes = services.creer_codes(get_user_model().objects.get(username='camille')); " +
                "print(appairage.lien_qr(codes.maison, services.adresses_tablettes(), codes.distant))",
        )
        val lu = Appairage.lireLienQr(lien)
        assertTrue("lien illisible : $lien", lu is Appairage.LectureLien.Valide)
        return (lu as Appairage.LectureLien.Valide).also { assertEquals(16, it.codeDistant!!.length) }
    }

    @Test
    fun `hors de la maison, le QR code relie par https et la premiere synchro n a que cette adresse`() {
        c.declencheursSynchro.utiliserClient(client(aLaMaison = false))
        val qr = afficherUnCode()
        assertEquals(listOf(MAISON, proxy.adresse), qr.adresses)
        val lien = Appairage.lienQr(qr.code, qr.adresses, qr.codeDistant)
        val pre = service.lireLien(lien)!!
        assertEquals("la page montre cette adresse et ce code dans le même cadre", proxy.adresse to Appairage.afficherCode(qr.codeDistant!!), pre.adresse to pre.code)

        val r = runBlocking { service.appairer(pre.adresse, pre.code, pre.lien) }
        assertTrue("appairage : $r", r is ServiceAppairage.Resultat.Reussi)
        assertEquals(listOf(proxy.adresse to qr.codeDistant), codesEnvoyes())
        assertEquals("seule l'adresse https est connue", listOf(proxy.adresse), c.depot.etat().adresses)

        // Première synchro complète, par cette seule adresse.
        val orchestrateur = c.declencheursSynchro.orchestrateur
        val bilan = runBlocking { orchestrateur.synchroniser() }
        assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
        assertEquals(0, bilan.fichiersManquants)
        assertTrue(c.depot.lignes().count { it.type == TypesObjet.OEUVRE } >= 5)
        val presents = c.base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }
        assertTrue("des PDF sont sur l'appareil", presents.isNotEmpty())
        for (f in presents) assertEquals(f.sha256, Telechargeur.sha256(c.dossiers.pdf(f.sha256)))
        assertEquals("rien n'est parti ailleurs", setOf(proxy.adresse), demandes.map { it.first }.toSet())
        assertFalse("pas de preuve d'identité à demander en https", "/api/v1/identite" in proxy.chemins)
        // L'adresse de la maison revient par GET /moi, dans l'ordre du NAS : elle servira la première, une fois rentré.
        assertEquals(listOf(MAISON, proxy.adresse), c.depot.etat().adresses)

        // Se servir du code long a usé aussi le code court, à la maison comme ailleurs.
        val refus = runCatching { client(aLaMaison = true).appairer(MAISON, requete(qr.code)) }.exceptionOrNull()
        assertEquals("code_expire", (refus as ErreurApi).code)
    }

    @Test
    fun `quand l https ne marche pas, la maison prend le relais et le code a distance n est jamais parti`() {
        // Certificat que l'appareil ne reconnaît pas (box qui répond à la place du NAS, nom mal réglé…).
        c.declencheursSynchro.utiliserClient(client(aLaMaison = true, certificatReconnu = false))
        val qr = afficherUnCode()
        val r = runBlocking { service.appairer(proxy.adresse, qr.codeDistant!!, qr) }
        assertTrue("appairage : $r", r is ServiceAppairage.Resultat.Reussi)
        assertEquals(listOf(proxy.adresse to qr.codeDistant, MAISON to qr.code), codesEnvoyes())
        assertEquals("la connexion s'arrête au certificat : aucune demande n'est arrivée au proxy", emptyList<String>(), proxy.chemins)
        for ((adresse, corps) in demandes) if (adresse.startsWith("http://")) assertFalse(corps.orEmpty().contains(qr.codeDistant!!))
        assertEquals("les https du NAS et celle qui vient de servir", listOf(MAISON, proxy.adresse), c.depot.etat().adresses)
        val bilan = runBlocking { c.declencheursSynchro.orchestrateur.synchroniser() }
        assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
    }

    @Test
    fun `chaque code refuse sur le chemin de l autre ne sert pas, et reste bon sur le sien`() {
        val qr = afficherUnCode()
        val api = client(aLaMaison = true)
        // Le code court à travers le proxy.
        assertEquals("appairage_hors_maison", (runCatching { api.appairer(proxy.adresse, requete(qr.code)) }.exceptionOrNull() as ErreurApi).code)
        // Le code long en http : l'appli ne l'envoie jamais, alors on l'écrit à la main pour voir ce que répond le NAS.
        assertTrue(runCatching { api.appairer(MAISON, requete(qr.codeDistant!!)) }.exceptionOrNull() is IllegalArgumentException)
        val corps = JsonApi.encodeToString(RequeteAppairage.serializer(), requete(qr.codeDistant!!)).toRequestBody()
        val refus = OkHttpClient().newCall(Request.Builder().url(serveur.adresse + "/api/v1/appairage").post(corps).build()).execute().use { ErreurApi.depuis(it) }
        assertEquals("appairage_sans_https", refus.code)
        assertEquals(403, refus.statut)
        // Ces refus n'ont pas usé le code.
        assertTrue(api.appairer(proxy.adresse, requete(qr.codeDistant!!)).jeton.isNotEmpty())
        assertNull("rien n'a été enregistré par ces essais directs", c.coffre.jeton())
    }

    private fun requete(code: String) = RequeteAppairage(code, "Téléphone d'essai", "JVM", "1")
}
