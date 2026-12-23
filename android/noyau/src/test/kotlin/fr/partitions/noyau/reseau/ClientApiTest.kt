package fr.partitions.noyau.reseau

import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.modeles.Changement
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteIdentite
import fr.partitions.noyau.modeles.EtatTablette
import fr.partitions.noyau.modeles.RequeteMoi
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import mockwebserver3.SocketEffect
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Le client de l'API v1 contre un faux NAS (MockWebServer) : en-têtes, preuve d'identité avant
 * d'envoyer le jeton en http, choix d'adresse, lecture des erreurs de contrats/erreurs.json.
 */
class ClientApiTest {
    private var jeton = "jeton-de-test-0123456789"
    private val appareil = "6f1c2a8e-0000-4000-8000-000000000001"
    private lateinit var nas: MockWebServer
    private val recues = CopyOnWriteArrayList<RecordedRequest>()
    private var maintenant = 1_000_000L

    /** Ce que le faux NAS répond, chemin par chemin (sans la preuve d'identité, gérée à part). */
    private var reponses: (RecordedRequest) -> MockResponse = { MockResponse.Builder().code(404).build() }
    private var preuveFausse = false

    private fun json(code: Int, corps: String, vararg entetes: Pair<String, String>) = MockResponse.Builder().code(code)
        .addHeader("Content-Type", "application/json").apply { entetes.forEach { addHeader(it.first, it.second) } }.body(corps).build()

    @Before
    fun demarrer() {
        nas = MockWebServer()
        nas.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                recues += request
                if (request.url.encodedPath == "/api/v1/identite") {
                    val corps = JsonApi.decodeFromString(RequeteIdentite.serializer(), request.body!!.utf8())
                    if (corps.appareil != appareil) return json(404, """{"erreur": "", "message": "Cet appareil n'est pas connu de ce serveur."}""")
                    val cle = if (preuveFausse) Appairage.empreinte("autre jeton") else Appairage.empreinte(jeton)
                    return json(200, """{"preuve": "${Appairage.preuveIdentite(cle, corps.defi)}"}""")
                }
                return reponses(request)
            }
        }
        nas.start()
    }

    @After
    fun arreter() = nas.close()

    private fun adresse() = nas.url("/").toString().trimEnd('/')

    /** La boucle locale est refusée par la politique réelle : ces tests l'autorisent explicitement. */
    private fun client(adresses: List<String> = listOf(adresse()), choix: ChoixAdresse = ChoixAdresse({ maintenant }, { true })) =
        ClientApi({ adresses }, { jeton }, { appareil }, choix = choix, horloge = { maintenant })

    private fun chemins() = recues.map { it.url.encodedPath }

    /** Vérifie que le bloc lève une exception du type T, et la rend. */
    private inline fun <reified T : Throwable> echoue(bloc: () -> Unit): T {
        try {
            bloc()
        } catch (e: Throwable) {
            if (e is T) return e
            throw AssertionError("attendu ${T::class.simpleName}, reçu $e", e)
        }
        throw AssertionError("attendu ${T::class.simpleName}, rien n'a été levé")
    }

    private val moi = """{"utilisateur": {"uuid": "u1", "nom_affiche": "Essai"}, "appareil": {"uuid": "$appareil", "nom": "Tablette"},
        "serveur": {"version": "1", "revision": 12, "seuil": 3, "epoque": "e1", "version_app_minimale": 4}, "adresses": ["http://192.168.1.2:8050"], "inconnu": 1}"""

    @Test
    fun `le jeton n'est envoye qu'apres la preuve d'identite, gardee 15 minutes`() {
        reponses = { json(200, moi) }
        val c = client()
        val r = c.moi()
        assertEquals(12L, r.serveur.revision)
        assertEquals(4L, r.serveur.versionAppMinimale)
        assertEquals(listOf("/api/v1/identite", "/api/v1/moi"), chemins())
        assertNull("la preuve d'identité part sans jeton", recues[0].headers["Authorization"])
        assertEquals("Bearer $jeton", recues[1].headers["Authorization"])
        // Défi : 32 octets en base64 standard (44 caractères).
        val defi = JsonApi.decodeFromString(RequeteIdentite.serializer(), recues[0].body!!.utf8()).defi
        assertEquals(44, defi.length)
        assertEquals(32, Appairage.decoderDefi(defi)!!.size)

        c.moi()
        assertEquals("pas de nouvelle preuve avant 15 minutes", 3, recues.size)
        maintenant += ChoixAdresse.GARDE_MS
        c.moi()
        assertEquals(listOf("/api/v1/identite", "/api/v1/moi", "/api/v1/moi", "/api/v1/identite", "/api/v1/moi"), chemins())
        // Nouveau jeton (ré-appairage) : la preuve est refaite aussitôt.
        jeton = "nouveau-jeton-apres-reappairage"
        c.moi()
        assertEquals("/api/v1/identite", chemins()[5])
        assertEquals("Bearer nouveau-jeton-apres-reappairage", recues.last().headers["Authorization"])
    }

    @Test
    fun `un NAS occupe a la preuve d'identite est reessaye a l'appel suivant`() {
        reponses = { json(200, moi) }
        var occupe = true
        val dispatcher = nas.dispatcher
        nas.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (occupe && request.url.encodedPath == "/api/v1/identite") {
                    recues += request
                    return json(503, """{"erreur": "serveur_occupe", "message": ""}""", "Retry-After" to "5")
                }
                return dispatcher.dispatch(request)
            }
        }
        val c = client()
        echoue<NasInjoignable> { c.moi() }
        occupe = false
        assertEquals(12L, c.moi().serveur.revision)
        assertEquals(listOf("/api/v1/identite", "/api/v1/identite", "/api/v1/moi"), chemins())
    }

    @Test
    fun `une redirection n'est jamais suivie avec le jeton`() {
        reponses = { MockResponse.Builder().code(302).addHeader("Location", "http://192.168.1.99:8050/api/v1/moi").build() }
        val e = echoue<ErreurApi> { client().moi() }
        assertEquals(302, e.statut)
        assertEquals(listOf("/api/v1/identite", "/api/v1/moi"), chemins())
    }

    @Test
    fun `une preuve fausse fait ignorer l'adresse sans jamais lui donner le jeton`() {
        preuveFausse = true
        reponses = { json(200, moi) }
        echoue<NasInjoignable> { client().moi() }
        assertEquals(listOf("/api/v1/identite"), chemins())
        assertTrue(recues.none { it.headers["Authorization"] != null })
    }

    @Test
    fun `un appareil inconnu du serveur (404 a la preuve) ne recoit pas le jeton`() {
        reponses = { json(200, moi) }
        val c = ClientApi({ listOf(adresse()) }, { jeton }, { "autre-appareil" }, choix = ChoixAdresse({ maintenant }, { true }), horloge = { maintenant })
        echoue<NasInjoignable> { c.moi() }
        assertTrue(recues.none { it.headers["Authorization"] != null })
    }

    @Test
    fun `une adresse eteinte est sautee, la suivante devient l'adresse active`() {
        val eteint = MockWebServer().apply { start() }
        val adresseEteinte = eteint.url("/").toString().trimEnd('/')
        eteint.close()
        reponses = { json(200, moi) }
        val choix = ChoixAdresse({ maintenant }, { true })
        val c = client(listOf(adresseEteinte, adresse()), choix)
        c.moi()
        assertEquals(adresse(), choix.active)
        assertEquals(listOf(adresse(), adresseEteinte), choix.ordre(listOf(adresseEteinte, adresse())))
        // Après 15 minutes, on revient à l'ordre du NAS (le réseau local d'abord).
        maintenant += ChoixAdresse.GARDE_MS
        assertEquals(listOf(adresseEteinte, adresse()), choix.ordre(listOf(adresseEteinte, adresse())))
    }

    @Test
    fun `sur un autre reseau, la preuve d'identite est refaite et l'adresse active oubliee`() {
        reponses = { json(200, moi) }
        var reseau: String? = "wifi-maison"
        val choix = ChoixAdresse({ maintenant }, { true })
        val c = ClientApi({ listOf(adresse()) }, { jeton }, { appareil }, choix = choix, horloge = { maintenant }, reseau = { reseau })
        c.moi()
        c.moi()
        assertEquals(listOf("/api/v1/identite", "/api/v1/moi", "/api/v1/moi"), chemins())
        assertEquals(adresse(), choix.encoreValable())
        // Wi-Fi d'une salle de répétition : la même adresse privée peut y être un tout autre appareil.
        reseau = "wifi-salle"
        assertNull("l'adresse active est oubliée sur un autre réseau", choix.encoreValable())
        c.moi()
        assertEquals(listOf("/api/v1/identite", "/api/v1/moi", "/api/v1/moi", "/api/v1/identite", "/api/v1/moi"), chemins())
        assertEquals("Bearer $jeton", recues.last().headers["Authorization"])
        assertEquals(adresse(), choix.encoreValable())
        // Plus de réseau connu (null) : encore un autre « réseau », la preuve est refaite.
        reseau = null
        c.moi()
        assertEquals("/api/v1/identite", chemins()[5])
    }

    @Test
    fun `sur un autre reseau, un appareil qui ne prouve rien ne recoit pas le jeton`() {
        reponses = { json(200, moi) }
        var reseau: String? = "wifi-maison"
        val c = ClientApi({ listOf(adresse()) }, { jeton }, { appareil }, choix = ChoixAdresse({ maintenant }, { true }), horloge = { maintenant }, reseau = { reseau })
        c.moi()
        val avant = recues.size
        // Même adresse, autre Wi-Fi, et l'appareil qui y répond ne connaît pas notre jeton.
        reseau = "wifi-etranger"
        preuveFausse = true
        echoue<NasInjoignable> { c.moi() }
        assertEquals(listOf("/api/v1/identite"), chemins().drop(avant))
        assertNull(recues.last().headers["Authorization"])
    }

    @Test
    fun `l'ordre des adresses revient a celui du NAS quand le reseau change`() {
        var reseau: String? = "wifi-maison"
        val choix = ChoixAdresse({ maintenant }, { true }, { reseau })
        val locale = "http://192.168.1.2:8050"
        val externe = "https://partitions.exemple.org"
        choix.reussie(externe)
        assertEquals(listOf(externe, locale), choix.ordre(listOf(locale, externe)))
        reseau = "donnees-mobiles"
        assertEquals(listOf(locale, externe), choix.ordre(listOf(locale, externe)))
        choix.reussie(externe)
        assertEquals("gardée 15 minutes sur le nouveau réseau", listOf(externe, locale), choix.ordre(listOf(locale, externe)))
        maintenant += ChoixAdresse.GARDE_MS
        assertEquals(listOf(locale, externe), choix.ordre(listOf(locale, externe)))
    }

    @Test
    fun `sans identifiant de reseau, le client garde celui de son choix d'adresse`() {
        val propre = ChoixAdresse({ maintenant }, { true }, { "wifi-du-choix" })
        ClientApi({ emptyList() }, { null }, { null }, choix = propre)
        assertEquals("wifi-du-choix", propre.reseau())
        val installe = ChoixAdresse({ maintenant }, { true })
        ClientApi({ emptyList() }, { null }, { null }, choix = installe, reseau = { "wifi-du-client" })
        assertEquals("wifi-du-client", installe.reseau())
        assertNull("par défaut : réseau inconnu, jamais vu changer", ChoixAdresse().reseau())
    }

    @Test
    fun `toutes les adresses eteintes donnent NasInjoignable, avec le texte rassurant`() {
        val eteint = MockWebServer().apply { start() }
        val adresseEteinte = eteint.url("/").toString().trimEnd('/')
        eteint.close()
        val e = echoue<NasInjoignable> { client(listOf(adresseEteinte)).moi() }
        assertEquals(NasInjoignable.TEXTE, e.message)
    }

    @Test
    fun `la politique reelle refuse la boucle locale en http et rien n'est contacte`() {
        val c = ClientApi({ listOf(adresse()) }, { jeton }, { appareil }, horloge = { maintenant })
        echoue<NasInjoignable> { c.moi() }
        assertTrue(recues.isEmpty())
        echoue<IllegalArgumentException> { c.appairer("http://8.8.8.8", RequeteAppairage("ABCD", "T", "M", "1")) }
        assertTrue(ChoixAdresse().delaiConnexion("http://192.168.1.2:8050") == ChoixAdresse.DELAI_LOCAL_MS)
        assertTrue(ChoixAdresse().delaiConnexion("https://nas.exemple.org") == ChoixAdresse.DELAI_HTTPS_MS)
    }

    @Test
    fun `https se passe de la preuve d'identite (le certificat suffit)`() {
        assertTrue(client().verifierIdentite("https://nas.exemple.org"))
        assertTrue(recues.isEmpty())
    }

    @Test
    fun `les erreurs sont lues dans la liste fermee`() {
        reponses = { json(401, """{"erreur": "jeton_invalide", "message": "x", "detail": "A12"}""") }
        val e401 = echoue<ErreurApi> { client().moi() }
        assertTrue(e401.jetonRefuse)
        assertEquals("jeton_invalide", e401.code)
        assertEquals("Cette tablette n'est plus reconnue par le serveur.", e401.texte)

        reponses = { json(503, """{"erreur": "serveur_occupe", "message": "occupé"}""", "Retry-After" to "300") }
        val e503 = echoue<ErreurApi> { client().tirer(0, 500, false) }
        assertEquals(300L, e503.retryAfterS)
        assertEquals("serveur_occupe", e503.code)

        reponses = { MockResponse.Builder().code(413).body("<html>trop gros</html>").build() }
        val e413 = echoue<ErreurApi> { client().envoyer(RequeteEnvoi(null, emptyList())) }
        assertTrue(e413.tropGros)
        assertEquals("requete_trop_grosse", e413.code)

        reponses = { json(426, """{"erreur": "version_trop_ancienne", "message": ""}""") }
        assertTrue(echoue<ErreurApi> { client().moi() }.miseAJourRequise)
    }

    @Test
    fun `tirage, envoi et modification de moi`() {
        reponses = { r ->
            when (r.url.encodedPath) {
                "/api/v1/synchro" -> if (r.method == "GET") {
                    json(200, """{"revision": 40, "revision_serveur": 50, "seuil": 2, "epoque": "e", "encore": true, "objets": [
                        {"type": "oeuvre", "uuid": "o1", "revision": 39, "supprime": false, "donnees": {"titre": "Boléro"}},
                        {"type": "type_futur", "uuid": "x", "revision": 40, "supprime": false, "donnees": {}}]}""")
                } else {
                    json(200, """{"resultats": [{"id_changement": "c1", "uuid": "a1", "statut": "applique", "revision": 51, "message": ""}]}""")
                }
                "/api/v1/moi" -> json(200, moi)
                else -> json(404, "{}")
            }
        }
        val c = client()
        val t = c.tirer(12, 500, true)
        assertEquals(40L, t.revision)
        assertTrue(t.encore)
        assertEquals(2, t.objets.size)
        val get = recues.last()
        assertEquals("12", get.url.queryParameter("depuis"))
        assertEquals("500", get.url.queryParameter("limite"))
        assertEquals("1", get.url.queryParameter("complet"))
        c.tirer(40, 500, false)
        assertNull(recues.last().url.queryParameter("complet"))

        val envoi = RequeteEnvoi(
            "2026-12-21T10:00:00Z",
            listOf(Changement(type = "annotation", uuid = "a1", idChangement = "c1", supprime = false, baseRevision = null, modifieLe = "2026-12-21T09:59:00Z", ageMs = 60000, donnees = JsonObject(mapOf("page" to JsonPrimitive(0))))),
        )
        val rep = c.envoyer(envoi)
        assertEquals("applique", rep.resultats.single().statut)
        val post = recues.last()
        assertEquals("POST", post.method)
        assertTrue(post.headers["Content-Type"]!!.startsWith("application/json"))
        assertEquals(JsonApi.encodeToString(RequeteEnvoi.serializer(), envoi), post.body!!.utf8())

        c.modifierMoi(RequeteMoi(perimetre = "tout"))
        val patch = recues.last()
        assertEquals("PATCH", patch.method)
        assertEquals("""{"perimetre":"tout"}""", patch.body!!.utf8())

        // L'état de fin de synchro part en entier, zéros compris : pour le NAS, un champ absent est
        // « inconnu » (page Tablettes), pas zéro.
        c.modifierMoi(RequeteMoi(etat = EtatTablette()))
        assertEquals(
            """{"etat":{"setlists":[],"fichiers_manquants":0,"place_libre":0,"en_attente":0,"rejets":0}}""",
            recues.last().body!!.utf8(),
        )
    }

    @Test
    fun `fichiers, reprise par Range et If-Range, miniature`() {
        reponses = { json(206, "x") }
        val c = client()
        c.ouvrir(c.cheminFichier("ab12"), debut = 1000, etag = "ab12").close()
        val r = recues.last()
        assertEquals("/api/v1/fichiers/ab12", r.url.encodedPath)
        assertEquals("bytes=1000-", r.headers["Range"])
        assertEquals("\"ab12\"", r.headers["If-Range"])
        assertEquals("Bearer $jeton", r.headers["Authorization"])
        c.ouvrir(c.cheminFichier("ab12")).close()
        assertNull("pas de Range pour un fichier pris depuis le début", recues.last().headers["Range"])
        c.ouvrir(c.cheminMiniature("ab12", 0, 400)).close()
        assertEquals("/api/v1/fichiers/ab12/pages/0.jpg", recues.last().url.encodedPath)
        assertEquals("400", recues.last().url.queryParameter("largeur"))
        c.ouvrir(c.cheminMiniatureTitre("ab12", 0, 0)).close()
        assertEquals("/api/v1/fichiers/ab12/pages/0.jpg?cadre=titre", recues.last().url.let { "${it.encodedPath}?${it.encodedQuery}" })
        c.ouvrir(c.cheminMiniatureTitre("ab12", 3, 270)).close()
        assertEquals("/api/v1/fichiers/ab12/pages/3.jpg?cadre=titre&rotation=270", recues.last().url.let { "${it.encodedPath}?${it.encodedQuery}" })
    }

    @Test
    fun `imports, application et journal`() {
        reponses = { r ->
            when (r.url.encodedPath) {
                "/api/v1/imports" -> if (r.method == "POST") json(201, """{"import": {"uuid": "i1", "etat": "en_attente", "nom": "scan.pdf"}}""")
                else json(200, """{"imports": [{"uuid": "i1", "etat": "pret", "oeuvres": ["o1"], "parties": ["p1"]}]}""")
                "/api/v1/application" -> json(404, """{"erreur": "fichier_introuvable", "message": ""}""")
                "/api/v1/journal" -> json(200, "{}")
                else -> json(404, "{}")
            }
        }
        val c = client()
        val fichier: File = Files.createTempFile("scan", ".pdf").toFile().apply { writeText("%PDF-1.4 essai"); deleteOnExit() }
        val imp = c.envoyerImport("i1", fichier, "scan.pdf", "application/pdf", "p9")
        assertEquals("i1", imp.import.uuid)
        val corps = recues.last().body!!.utf8()
        assertTrue(recues.last().headers["Content-Type"]!!.startsWith("multipart/form-data"))
        for (morceau in listOf("name=\"uuid\"", "name=\"nom\"", "name=\"uuid_partie\"", "name=\"fichier\"; filename=\"scan.pdf\"", "%PDF-1.4 essai")) {
            assertTrue("le multipart contient $morceau", morceau in corps)
        }
        assertEquals(listOf("p1"), c.imports(listOf("i1", "i2")).imports.single().parties)
        assertEquals("i1,i2", recues.last().url.queryParameter("uuids"))
        assertNull("pas d'APK sur le NAS : null, pas une erreur", c.application())
        c.journal(fr.partitions.noyau.modeles.RequeteJournal(listOf(fr.partitions.noyau.modeles.EvenementJournal("2026-12-21T10:00:00Z", "info", "essai"))))
        val j = JsonApi.parseToJsonElement(recues.last().body!!.utf8()).jsonObject
        assertEquals("essai", j["evenements"]!!.let { (it as kotlinx.serialization.json.JsonArray)[0].jsonObject["message"]!!.jsonPrimitive.content })
    }

    @Test
    fun `l'appairage part sans jeton et retient l'adresse`() {
        reponses = { json(201, """{"jeton": "nouveau", "appareil": {"uuid": "$appareil", "nom": "T", "perimetre": "mes_parties"},
            "utilisateur": {"uuid": "u1", "nom_affiche": "Essai"}, "adresses": ["http://192.168.1.2:8050"], "epoque": "e1"}""") }
        val choix = ChoixAdresse({ maintenant }, { true })
        val c = ClientApi({ emptyList() }, { null }, { null }, choix = choix, horloge = { maintenant })
        val r = c.appairer(adresse() + "/", RequeteAppairage("ABCD-EFGH", "Tablette", "Modèle", "1.0"))
        assertEquals("nouveau", r.jeton)
        assertEquals(listOf("/api/v1/appairage"), chemins())
        assertNull(recues.single().headers["Authorization"])
        assertEquals(adresse(), choix.active)

        reponses = { json(422, """{"erreur": "code_expire", "message": "", "detail": ""}""") }
        val e = echoue<ErreurApi> { c.appairer(adresse(), RequeteAppairage("ABCD-EFGH", "Tablette", "Modèle", "1.0")) }
        assertEquals("Ce code ne marche plus : il a déjà servi, ou il a plus de 10 minutes.", e.texte)
        assertTrue(e.duNas)
        assertFalse(e.jetonRefuse)
    }

    private val appairageAccepte = """{"jeton": "nouveau", "appareil": {"uuid": "$appareil", "nom": "T"},
        "utilisateur": {"uuid": "u1", "nom_affiche": "Essai"}, "adresses": [], "epoque": "e1"}"""

    @Test
    fun `le code a distance ne part jamais vers une adresse http`() {
        reponses = { json(201, appairageAccepte) }
        val c = client()
        for (code in listOf("ABCDEFGHJKMNPQRS", "ABCD-EFGH-JKMN-PQRS", "abcd efgh jkmn pqrs")) {
            for (a in listOf(adresse(), adresse().removePrefix("http://"), "http://192.168.1.10:8050")) {
                echoue<IllegalArgumentException> { c.appairer(a, RequeteAppairage(code, "Tablette", "Modèle", "1.0")) }
            }
        }
        assertTrue("rien n'est parti", recues.isEmpty())
        // Le code de la maison, lui, part vers cette même adresse.
        assertEquals("nouveau", c.appairer(adresse(), RequeteAppairage("ABCDEFGH", "Tablette", "Modèle", "1.0")).jeton)
    }

    @Test
    fun `une reponse perdue apres l'envoi se distingue d'un NAS eteint`() {
        val requete = RequeteAppairage("ABCDEFGH", "Tablette", "Modèle", "1.0")
        val eteint = MockWebServer().apply { start() }
        val adresseEteinte = eteint.url("/").toString().trimEnd('/')
        eteint.close()
        assertFalse("rien n'est parti : le code n'a pas pu servir", echoue<NasInjoignable> { client().appairer(adresseEteinte, requete) }.demandePartie)

        // Le NAS a reçu la demande, puis la connexion se coupe avant la réponse.
        reponses = { json(201, appairageAccepte).newBuilder().onResponseStart(SocketEffect.CloseSocket()).build() }
        assertTrue(echoue<NasInjoignable> { client().appairer(adresse(), requete) }.demandePartie)

        // Même sur une connexion déjà ouverte : la demande n'est pas renvoyée en douce (le code semblerait périmé).
        reponses = { json(201, appairageAccepte) }
        val c = client()
        c.appairer(adresse(), requete)
        reponses = { json(201, appairageAccepte).newBuilder().onResponseStart(SocketEffect.CloseSocket()).build() }
        val avant = recues.size
        assertTrue(echoue<NasInjoignable> { c.appairer(adresse(), requete) }.demandePartie)
        assertEquals("une seule demande", 1, recues.size - avant)

        // La réponse se coupe au milieu.
        reponses = { MockResponse.Builder().code(201).body(appairageAccepte).setHeader("Content-Length", appairageAccepte.toByteArray().size + 50).onResponseEnd(SocketEffect.CloseSocket()).build() }
        val choix = ChoixAdresse({ maintenant }, { true })
        assertTrue(echoue<NasInjoignable> { client(choix = choix).appairer(adresse(), requete) }.demandePartie)
        assertNull("une adresse sans réponse complète n'est pas retenue", choix.active)
    }

    @Test
    fun `une reponse qui n'est pas de Partitions n'est pas prise pour celle du NAS`() {
        val requete = RequeteAppairage("ABCDEFGH", "Tablette", "Modèle", "1.0")
        val choix = ChoixAdresse({ maintenant }, { true })
        val c = client(choix = choix)
        for ((statut, corps) in listOf(200 to "<html>Ma box</html>", 200 to """{"ok": true}""", 404 to "<html>", 502 to "<html>", 403 to """{"error": "forbidden"}""")) {
            reponses = { MockResponse.Builder().code(statut).body(corps).build() }
            val e = echoue<ErreurApi> { c.appairer(adresse(), requete) }
            assertEquals(statut, e.statut)
            assertFalse("$statut $corps", e.duNas)
        }
        assertNull(choix.active)
        reponses = { json(429, """{"erreur": "trop_d_essais", "message": ""}""") }
        assertTrue(echoue<ErreurApi> { c.appairer(adresse(), requete) }.duNas)
    }

    @Test
    fun `une redirection n'emmene jamais le code ailleurs`() {
        // 307 et 308 demandent de renvoyer le même corps : un https qui renverrait vers une adresse http y ferait partir le code.
        for (statut in listOf(301, 302, 307, 308)) {
            recues.clear()
            reponses = { MockResponse.Builder().code(statut).addHeader("Location", adresse() + "/ailleurs").build() }
            val e = echoue<ErreurApi> { client().appairer(adresse(), RequeteAppairage("ABCDEFGH", "Tablette", "Modèle", "1.0")) }
            assertEquals(statut, e.statut)
            assertFalse(e.duNas)
            assertEquals(listOf("/api/v1/appairage"), chemins())
        }
    }

    @Test
    fun `pendant l'appairage, une adresse https muette ne fait pas attendre longtemps`() {
        val choix = ChoixAdresse()
        assertEquals(5_000L, choix.delaiAppairage("https://partitions.exemple.fr"))
        assertEquals(ChoixAdresse.DELAI_LOCAL_MS, choix.delaiAppairage("http://192.168.1.10:8050"))
        assertEquals("la synchro garde son délai", ChoixAdresse.DELAI_HTTPS_MS, choix.delaiConnexion("https://partitions.exemple.fr"))
    }
}
