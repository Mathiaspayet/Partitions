package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.EnTeteVersionApp
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.modeles.AppareilDistant
import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.ImportDistant
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseAppairage
import fr.partitions.noyau.modeles.ReponseImport
import fr.partitions.noyau.modeles.ReponseImports
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.RequeteIdentite
import fr.partitions.noyau.modeles.RequeteJournal
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.UtilisateurDistant
import fr.partitions.noyau.modeles.VersionApplication
import fr.partitions.noyau.regles.Identifiants
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.ServeurSimule
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import mockwebserver3.SocketEffect
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Response
import okio.Buffer
import java.net.ConnectException
import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDate
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Un faux NAS pour les tests de l'appli : un vrai serveur HTTP local (MockWebServer) qui répond comme
 * l'API v1 (§6), avec le NAS simulé du noyau ([ServeurSimule], mêmes règles que Django) pour la
 * synchro. Il sait aussi : appairer avec un code (à la maison, ou à distance par son adresse https), prouver son identité, servir les PDF avec reprise
 * (`Range` / `If-Range`), couper un téléchargement, refuser le jeton (401), exiger une version (426),
 * recevoir les partitions reçues, le journal, et proposer un APK.
 */
class FauxNas(maintenant: Instant) : AutoCloseable {
    val serveur = ServeurSimule(maintenant)
    private val nas = MockWebServer()
    val requetes = CopyOnWriteArrayList<RecordedRequest>()

    /** Les deux codes d'une même demande (§6.6) : celui de la maison, et le code à distance (null : pas d'https). */
    var code = "ABCD2345"
    var codeDistant: String? = null

    /** Comme sur le vrai NAS : se servir d'un des deux codes use les deux (422 code_expire ensuite). */
    @Volatile var codeAUsageUnique = false
    @Volatile var codeUtilise = false

    /**
     * L'adresse https du NAS, vue de la tablette (null : pas d'accès extérieur). Le client ([client]) y joint
     * ce faux NAS comme à travers le proxy inversé de DSM : en-têtes `X-Forwarded-Proto: https` et
     * `X-Real-IP`. (Le vrai TLS est essayé dans `integration/AppairageDistanceReelTest`.)
     */
    @Volatile var adresseHttps: String? = null

    /** Pas de réponse par Internet (box qui ne sait pas revenir sur sa propre adresse publique, 4G coupée). */
    @Volatile var internetCoupe = false

    /** La tablette n'est pas à la maison : l'adresse locale ne répond pas. */
    @Volatile var maisonHorsDePortee = false

    /** Le proxy inversé ne dit pas que la demande est en https (réglage manquant). */
    @Volatile var proxyMuet = false

    /** Une réponse du proxy lui-même (statut), sans que Partitions soit joint : 502 si l'appli est arrêtée. */
    @Volatile var panneDuProxy: Int? = null

    /** 429 trop_d_essais pour les demandes venues d'Internet (comptées à part de la maison). */
    @Volatile var tropDEssaisDistants = false

    /** L'appairage est accepté par le NAS, mais la connexion se coupe avant sa réponse (une seule fois). */
    @Volatile var perdreReponseAppairage = false

    /** Ce que la tablette a voulu envoyer à l'appairage, dans l'ordre : (adresse visée, code), même sans réponse. */
    val codesEnvoyes = CopyOnWriteArrayList<Pair<String, String>>()
    var jeton = "jeton-essai-" + "0123456789abcdef".repeat(2)
    val appareil = "6f1c2a8e-0000-4000-8000-0000000000a1"
    var nomAppareil = "Tablette de Camille"
    var utilisateur = UTILISATEUR
    var nomAffiche = "Camille"

    /** 401 jeton_invalide sur toute requête authentifiée (tablette révoquée). */
    @Volatile var jetonRefuse = false

    /** 426 version_trop_ancienne pour la synchro et les imports si X-Version-App est plus petit. */
    @Volatile var versionMinimale: Long? = null

    /** 403 appairage_hors_maison sur POST /appairage (NAS joint à travers le proxy de DSM, §6.6). */
    @Volatile var horsMaison = false

    /** Les adresses rendues par l'appairage (par défaut : celle du faux NAS). */
    @Volatile var adressesAppairage: List<String>? = null

    /** Les adresses rendues par GET /moi (par défaut : celle du faux NAS, et l'adresse https s'il y en a une). */
    @Volatile var adressesMoi: List<String>? = null

    /** Les adresses (`schéma://hôte:port`) que le client a essayé de joindre, dans l'ordre, même sans réponse. */
    val essais = CopyOnWriteArrayList<String>()

    /** 503 nas_occupe sur POST /imports (NAS en plein import). */
    @Volatile var importsOccupes = false

    /** 503 fichier_indisponible sur chaque miniature. */
    @Volatile var sansMiniatures = false

    /** Les PDF du NAS : empreinte → contenu. */
    val fichiers = ConcurrentHashMap<String, ByteArray>()

    /** Coupure : pour cette empreinte, le NAS n'envoie que tant d'octets (une seule fois). */
    val coupures = ConcurrentHashMap<String, Int>()

    /** L'APK proposé (GET /application), ou null : 404. */
    @Volatile var apk: Pair<VersionApplication, ByteArray>? = null

    /** Partitions reçues arrivées au NAS : uuid → état renvoyé par GET /imports. */
    val imports = ConcurrentHashMap<String, ImportDistant>()
    val journaux = CopyOnWriteArrayList<RequeteJournal>()
    val modificationsMoi = CopyOnWriteArrayList<RequeteMoi>()

    init {
        nas.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requetes += request
                return try {
                    repondre(request)
                } catch (e: Exception) {
                    json(500, """{"erreur": "erreur_interne", "message": "${e.javaClass.simpleName}"}""")
                }
            }
        }
        nas.start()
    }

    override fun close() = nas.close()

    /** L'adresse du faux NAS (`http://127.0.0.1:<port>`). */
    fun adresse(): String = nas.url("/").toString().trimEnd('/')

    /** Les chemins demandés (sans le préfixe /api/v1). */
    fun chemins(): List<String> = requetes.map { it.url.encodedPath.removePrefix("/api/v1") }

    /**
     * Le client de l'appli vers ce faux NAS. Même construction que [Conteneur.clientApi], sauf la
     * politique d'adresses : la boucle locale (127.0.0.1) est permise ici, et seulement ici.
     */
    fun client(conteneur: Conteneur): ClientApi = ClientApi(
        adresses = { conteneur.depot.etat().adresses },
        jeton = { conteneur.coffre.jeton() },
        appareil = { runBlocking { conteneur.reglages.actuels().appareilUuid } },
        base = OkHttpClient.Builder()
            .addInterceptor(::acheminer)
            .addInterceptor(EnTeteVersionApp(conteneur.versionCode)).build(),
        choix = ChoixAdresse(permise = { true }),
    )

    /** Le réseau entre la tablette et ce faux NAS : note la demande, puis la laisse passer, la coupe ou la fait passer par le « proxy ». */
    private fun acheminer(chaine: Interceptor.Chain): Response {
        val demande = chaine.request()
        val url = demande.url
        essais.add("${url.scheme}://${url.host}:${url.port}")
        if (url.encodedPath.endsWith("/appairage")) {
            val corps = Buffer().also { demande.body!!.writeTo(it) }.readUtf8()
            val port = if (url.port == HttpUrl.defaultPort(url.scheme)) "" else ":${url.port}"
            codesEnvoyes.add("${url.scheme}://${url.host}$port" to JsonApi.decodeFromString(RequeteAppairage.serializer(), corps).code)
        }
        val parInternet = adresseHttps?.toHttpUrl()?.let { it.scheme == url.scheme && it.host == url.host && it.port == url.port } == true
        if (!parInternet) {
            if (maisonHorsDePortee && url.port == nas.port) throw ConnectException("maison hors de portée")
            return chaine.proceed(demande)
        }
        if (internetCoupe) throw ConnectException("Internet coupé")
        val relayee = demande.newBuilder()
            .url(url.newBuilder().scheme("http").host("127.0.0.1").port(nas.port).build())
            .header("X-Real-IP", "203.0.113.7")
        if (!proxyMuet) relayee.header("X-Forwarded-Proto", "https")
        return chaine.proceed(relayee.build())
    }

    /** Branche l'appli sur ce faux NAS. */
    fun brancher(conteneur: Conteneur) {
        conteneur.declencheursSynchro.utiliserClient(client(conteneur))
        conteneur.declencheursSynchro.placeLibre = { 50_000_000_000L }
    }

    // ------------------------------------------------------------------------------------------
    // Réponses
    // ------------------------------------------------------------------------------------------

    private fun json(code: Int, corps: String) =
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(corps).build()

    private fun erreur(code: Int, nom: String) = json(code, """{"erreur": "$nom", "message": "", "detail": "E-ESSAI"}""")

    private fun corps(r: RecordedRequest): String = r.body?.utf8() ?: ""

    private fun repondre(r: RecordedRequest): MockResponse {
        val chemin = r.url.encodedPath.removePrefix("/api/v1")
        val methode = r.method

        val relayee = r.headers["X-Real-IP"] != null // passée par le proxy inversé de DSM
        val panne = panneDuProxy
        if (relayee && panne != null) return MockResponse.Builder().code(panne).body("<html>Bad Gateway</html>").build()

        // Sans jeton : appairage et preuve d'identité (jamais rendue à travers le proxy, §6.6).
        if (chemin == "/appairage" && methode == "POST") return appairer(JsonApi.decodeFromString(RequeteAppairage.serializer(), corps(r)), r)
        if (chemin == "/identite" && methode == "POST") {
            val requete = JsonApi.decodeFromString(RequeteIdentite.serializer(), corps(r))
            if (requete.appareil != appareil || relayee) return erreur(404, "introuvable")
            return json(200, """{"preuve": "${Appairage.preuveIdentite(Appairage.empreinte(jeton), requete.defi)}"}""")
        }

        // Avec jeton.
        if (jetonRefuse || r.headers["Authorization"] != "Bearer $jeton") return erreur(401, "jeton_invalide")
        val version = r.headers["X-Version-App"]?.toLongOrNull() ?: 0
        val tropVieille = versionMinimale?.let { version < it } == true

        return when {
            chemin == "/moi" && methode == "GET" -> json(200, moi())
            chemin == "/moi" && methode == "PATCH" -> {
                modificationsMoi += JsonApi.decodeFromString(RequeteMoi.serializer(), corps(r))
                json(200, moi())
            }
            chemin == "/synchro" && tropVieille -> erreur(426, "version_trop_ancienne")
            chemin == "/synchro" && methode == "GET" -> {
                val depuis = r.url.queryParameter("depuis")?.toLongOrNull() ?: 0
                val limite = r.url.queryParameter("limite")?.toIntOrNull() ?: 500
                val complet = r.url.queryParameter("complet") == "1"
                json(200, JsonApi.encodeToString(ReponseTirage.serializer(), serveur.tirer(depuis, limite, complet)))
            }
            chemin == "/synchro" && methode == "POST" -> {
                val c = JsonApi.parseToJsonElement(corps(r)).jsonObject
                val resultats = serveur.appliquer(
                    c["changements"]!!.jsonArray.map { it.jsonObject }, utilisateur, appareil, "tablette", (c["horloge_envoi"] as? JsonPrimitive)?.content,
                )
                json(200, JsonObject(mapOf("resultats" to JsonArray(resultats))).toString())
            }
            chemin == "/imports" && tropVieille -> erreur(426, "version_trop_ancienne")
            chemin == "/imports" && methode == "POST" && importsOccupes -> erreur(503, "nas_occupe")
            chemin == "/imports" && methode == "POST" -> recevoirImport(r)
            chemin == "/imports" && methode == "GET" -> {
                val uuids = r.url.queryParameter("uuids").orEmpty().split(",").filter { it.isNotBlank() }
                json(200, JsonApi.encodeToString(ReponseImports.serializer(), ReponseImports(uuids.mapNotNull { imports[it] })))
            }
            chemin == "/journal" && methode == "POST" -> {
                journaux += JsonApi.decodeFromString(RequeteJournal.serializer(), corps(r))
                json(201, """{"recus": 1}""")
            }
            chemin == "/application" && methode == "GET" ->
                apk?.let { json(200, JsonApi.encodeToString(VersionApplication.serializer(), it.first)) } ?: erreur(404, "introuvable")
            chemin == "/application/partitions.apk" -> apk?.let { (v, octets) -> servir(r, v.sha256, octets) } ?: erreur(404, "introuvable")
            chemin.startsWith("/fichiers/") && chemin.contains("/pages/") -> {
                val sha = chemin.removePrefix("/fichiers/").substringBefore('/')
                if (!fichiers.containsKey(sha)) erreur(404, "fichier_introuvable")
                else if (sansMiniatures) erreur(503, "fichier_indisponible")
                else MockResponse.Builder().code(200).addHeader("Content-Type", "image/jpeg").body(Buffer().write(VIGNETTE)).build()
            }
            chemin.startsWith("/fichiers/") -> {
                val sha = chemin.removePrefix("/fichiers/")
                val octets = fichiers[sha] ?: return erreur(404, "fichier_introuvable")
                servir(r, sha, octets)
            }
            else -> erreur(404, "introuvable")
        }
    }

    private fun moi(): String = JsonApi.encodeToString(
        ReponseMoi.serializer(),
        ReponseMoi(
            utilisateur = UtilisateurDistant(utilisateur, nomAffiche),
            appareil = AppareilDistant(appareil, nomAppareil),
            serveur = EtatServeur(version = "essai", revision = serveur.compteur, seuil = serveur.seuil, epoque = serveur.epoque, versionAppMinimale = versionMinimale),
            adresses = adressesMoi ?: listOfNotNull(adresse(), adresseHttps),
        ),
    )

    /** Mêmes règles, dans le même ordre, que `synchro/vues_api.appairage` et `services.appairer`. */
    private fun appairer(requete: RequeteAppairage, r: RecordedRequest): MockResponse {
        val relayee = horsMaison || r.headers["X-Real-IP"] != null
        if (Appairage.normaliserCodeDistant(requete.code) != null) {
            if (r.headers["X-Forwarded-Proto"] != "https") return erreur(403, "appairage_sans_https")
        } else if (Appairage.normaliserCode(requete.code) != null && relayee) {
            return erreur(403, "appairage_hors_maison")
        }
        if (tropDEssaisDistants && relayee) return erreur(429, "trop_d_essais")
        if (requete.code != code && requete.code != codeDistant) return erreur(422, "code_invalide")
        if (codeAUsageUnique && codeUtilise) return erreur(422, "code_expire")
        codeUtilise = true
        val reponse = ReponseAppairage(
            jeton = jeton,
            appareil = AppareilDistant(appareil, nomAppareil),
            utilisateur = UtilisateurDistant(utilisateur, nomAffiche),
            adresses = adressesAppairage ?: listOfNotNull(adresse(), adresseHttps),
            epoque = serveur.epoque,
        )
        val acceptee = json(201, JsonApi.encodeToString(ReponseAppairage.serializer(), reponse))
        if (!perdreReponseAppairage) return acceptee
        perdreReponseAppairage = false
        return acceptee.newBuilder().onResponseStart(SocketEffect.CloseSocket()).build()
    }

    /** Sert un fichier entier (200) ou sa fin (206) si `Range` et `If-Range` concordent ; coupe si demandé. */
    private fun servir(r: RecordedRequest, sha: String, octets: ByteArray): MockResponse {
        val debut = r.headers["Range"]?.removePrefix("bytes=")?.substringBefore('-')?.toLongOrNull()
        val concorde = r.headers["If-Range"]?.trim('"') == sha
        val etag = "\"$sha\""
        if (debut != null && debut > 0 && concorde) {
            if (debut >= octets.size) return MockResponse.Builder().code(416).build()
            val reste = octets.copyOfRange(debut.toInt(), octets.size)
            return MockResponse.Builder().code(206).addHeader("ETag", etag).addHeader("Accept-Ranges", "bytes")
                .addHeader("Content-Range", "bytes $debut-${octets.size - 1}/${octets.size}")
                .body(Buffer().write(reste)).build()
        }
        val coupe = coupures.remove(sha)
        val envoyes = if (coupe != null) octets.copyOfRange(0, coupe) else octets
        return MockResponse.Builder().code(200).addHeader("ETag", etag).addHeader("Accept-Ranges", "bytes")
            .body(Buffer().write(envoyes)).build()
    }

    private fun recevoirImport(r: RecordedRequest): MockResponse {
        val texte = r.body?.string(Charsets.ISO_8859_1) ?: ""
        fun champ(nom: String) = Regex("name=\"$nom\"\\r?\\n(?:[^\\r\\n]*\\r?\\n)*?\\r?\\n([^\\r\\n]*)").find(texte)?.groupValues?.get(1)
        val uuid = champ("uuid") ?: return erreur(400, "requete_invalide")
        val nom = champ("nom") ?: ""
        val existant = imports[uuid]
        val distant = existant ?: ImportDistant(uuid = uuid, etat = "recu", nom = nom)
        imports[uuid] = distant
        return json(if (existant != null) 200 else 201, JsonApi.encodeToString(ReponseImport.serializer(), ReponseImport(distant)))
    }

    // ------------------------------------------------------------------------------------------
    // Données du NAS
    // ------------------------------------------------------------------------------------------

    /** Un PDF factice (le contenu importe peu : seules la taille et l'empreinte sont vérifiées). */
    fun ajouterFichier(nom: String, taille: Int = 40_000): Pair<String, Int> {
        // Contenu propre à chaque nom (deux PDF ne doivent jamais avoir la même empreinte).
        val octets = ByteArray(taille).also { java.util.Random(nom.hashCode().toLong()).nextBytes(it) }
        val sha = sha256(octets)
        fichiers[sha] = octets
        return sha to taille
    }

    /** Un APK à proposer en mise à jour. */
    fun proposerApk(versionCode: Long, versionNom: String, taille: Int = 30_000) {
        val octets = ByteArray(taille) { i -> (i % 251).toByte() }
        apk = VersionApplication(versionCode, versionNom, sha256(octets), taille.toLong()) to octets
    }

    /**
     * Remplit le NAS (§4) : Camille (clarinette) et Sacha (trompette) à l'harmonie, cinq œuvres au
     * répertoire, chacune avec une partie de clarinette et une de trompette (un PDF distinct chacune).
     * Avec `protections` : une setlist dans 20 jours avec l'œuvre 2, Camille a l'œuvre 3 en favori.
     */
    fun remplir(aujourdHui: LocalDate, protections: Boolean = true) {
        val s = serveur
        s.creerObjet("utilisateur", UTILISATEUR, buildJsonObject { put("nom_affiche", "Camille"); put("couleur", "#1F4E79") })
        s.creerObjet("utilisateur", SACHA, buildJsonObject { put("nom_affiche", "Sacha"); put("couleur", "#8E2C48") })
        for ((cle, nom) in listOf("clarinette" to "Clarinette", "trompette" to "Trompette")) {
            s.creerObjet("instrument", uuid("instrument:$cle"), buildJsonObject {
                put("nom", nom); put("famille", ""); put("transposition_defaut", "sib"); put("cle_defaut", "sol"); put("ordre", 10); put("actif", true)
            })
        }
        s.creerObjet("ensemble", HARMONIE, buildJsonObject { put("nom", "Harmonie de démonstration"); put("type", "harmonie"); put("couleur", "#1F3A5F"); put("archive", false) })
        for ((qui, instrument) in listOf(UTILISATEUR to "clarinette", SACHA to "trompette")) {
            s.creerObjet("pupitre", uuid("pupitre:$qui"), buildJsonObject {
                put("ensemble", HARMONIE); put("utilisateur", qui); put("instrument", uuid("instrument:$instrument"))
                put("transposition", "sib"); put("cle", "sol"); put("pupitre", "1"); put("principal", true)
            })
        }
        for (n in 1..5) {
            s.creerObjet("oeuvre", oeuvre(n), buildJsonObject { put("titre", "Œuvre $n"); put("compositeur", "Anonyme"); put("arrangeur", "") })
            s.creerObjet("repertoire", uuid("repertoire:$n"), buildJsonObject { put("ensemble", HARMONIE); put("oeuvre", oeuvre(n)); put("statut", "actuel") })
            for ((i, instrument) in listOf("clarinette", "trompette").withIndex()) {
                val (sha, taille) = ajouterFichier("$n-$instrument")
                s.creerObjet("partie", partie(n, instrument), buildJsonObject {
                    put("oeuvre", oeuvre(n)); put("type", "partie"); put("instrument", uuid("instrument:$instrument"))
                    put("transposition", "sib"); put("cle", "sol"); put("pupitre", "1"); put("libelle", instrument.replaceFirstChar { it.uppercase() })
                    put("ordre", i)
                    put("fichier", buildJsonObject { put("sha256", sha); put("taille", taille); put("nb_pages", 2) })
                })
            }
        }
        if (protections) {
            s.creerObjet("setlist", SETLIST, buildJsonObject {
                put("titre", "Concert d'hiver"); put("ensemble", HARMONIE); put("type", "concert"); put("date", aujourdHui.plusDays(20).toString())
                put("heure", "20:30"); put("lieu", "Salle des fêtes"); put("notes", ""); put("proprietaire", JsonNull)
                put("elements", buildJsonArray {
                    add(buildJsonObject { put("cle", "e1"); put("type", "oeuvre"); put("oeuvre", oeuvre(2)); put("note", ""); put("enchainer", false) })
                })
            })
            s.creerObjet("favori", Identifiants.favori(UTILISATEUR, oeuvre(3)), buildJsonObject { put("utilisateur", UTILISATEUR); put("oeuvre", oeuvre(3)) })
        }
    }

    /** Valide une partition reçue sur le NAS, rangée dans SA partie (créée avec ce PDF). */
    fun validerImport(uuid: String, uuidPartie: String, octets: ByteArray) {
        val sha = sha256(octets)
        fichiers[sha] = octets
        val oeuvre = uuid("oeuvre:recue:$uuid")
        serveur.creerObjet("oeuvre", oeuvre, buildJsonObject { put("titre", "Valse reçue"); put("compositeur", ""); put("arrangeur", "") })
        serveur.creerObjet("partie", uuidPartie, buildJsonObject {
            put("oeuvre", oeuvre); put("type", "partie"); put("libelle", "Clarinette")
            put("fichier", buildJsonObject { put("sha256", sha); put("taille", octets.size); put("nb_pages", 1) })
        })
        imports[uuid] = ImportDistant(uuid = uuid, etat = "valide", nom = imports[uuid]?.nom ?: "", oeuvres = listOf(oeuvre), parties = listOf(uuidPartie))
    }

    companion object {
        fun uuid(nom: String): String = UUID.nameUUIDFromBytes("faux-nas:$nom".toByteArray()).toString()

        val UTILISATEUR = uuid("utilisateur:camille")
        val SACHA = uuid("utilisateur:sacha")
        val HARMONIE = uuid("ensemble:harmonie")
        val SETLIST = uuid("setlist:concert-hiver")

        fun oeuvre(n: Int) = uuid("oeuvre:$n")
        fun partie(n: Int, instrument: String) = uuid("partie:$n:$instrument")

        /** Une petite image JPEG (en-tête seulement : la vignette n'est pas décodée ici). */
        val VIGNETTE = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xE0.toByte(), 0, 0x10, 0x4A, 0x46, 0x49, 0x46, 0, 1, 0xFF.toByte(), 0xD9.toByte())

        fun sha256(octets: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(octets).joinToString("") { "%02x".format(it) }

        /** Empreinte d'un fichier de la tablette. */
        fun sha256(fichier: java.io.File): String = Telechargeur.sha256(fichier)
    }
}
