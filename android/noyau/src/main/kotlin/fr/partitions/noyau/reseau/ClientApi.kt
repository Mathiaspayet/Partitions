package fr.partitions.noyau.reseau

import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.appairage.PolitiqueAdresses
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseAppairage
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseIdentite
import fr.partitions.noyau.modeles.ReponseImport
import fr.partitions.noyau.modeles.ReponseImports
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteIdentite
import fr.partitions.noyau.modeles.RequeteJournal
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.VersionApplication
import fr.partitions.noyau.synchro.ApiSynchro
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import okhttp3.Call
import okhttp3.EventListener
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okio.BufferedSink
import java.io.File
import java.io.IOException
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/**
 * Choix de l'adresse du NAS (architecture §12.2, §6.6) : d'abord la dernière qui a marché, gardée
 * 15 minutes **sur le même réseau** ; délai de connexion de 3 s pour une adresse locale (http), 10 s
 * pour https. Les adresses que la politique refuse ne sont jamais essayées.
 *
 * [reseau] donne l'identifiant du réseau actuel (Wi-Fi de la maison, données mobiles, Wi-Fi d'une salle
 * de répétition…), ou null s'il est inconnu. Quand il change, l'adresse active est oubliée : la même
 * adresse privée (192.168.1.x) peut désigner un tout autre appareil sur un autre Wi-Fi. Par défaut
 * (`{ null }`), le réseau n'est jamais vu changer : comportement d'avant, pour les essais.
 */
class ChoixAdresse(
    private val horloge: () -> Long = System::currentTimeMillis,
    /** La règle des adresses permises ; seuls les tests d'intégration la remplacent (boucle locale). */
    private val permise: (String) -> Boolean = PolitiqueAdresses::estAutorisee,
    reseau: () -> String? = { null },
) {
    companion object {
        const val GARDE_MS = 15 * 60 * 1000L
        const val DELAI_LOCAL_MS = 3_000L
        const val DELAI_HTTPS_MS = 10_000L

        /**
         * Délai de connexion en https pendant l'appairage : court, car une box qui ne sait pas revenir sur sa
         * propre adresse publique ne répond rien, et l'adresse de la maison attend derrière (§6.6).
         */
        const val DELAI_APPAIRAGE_MS = 5_000L
    }

    /** L'identifiant du réseau actuel ; [ClientApi] y installe le sien s'il en reçoit un. */
    @Volatile var reseau: () -> String? = reseau

    @Volatile var active: String? = null
        private set
    @Volatile private var depuis = 0L
    /** Le réseau sur lequel [active] a répondu. */
    @Volatile private var reseauActif: String? = null

    /**
     * Les adresses à essayer, dans l'ordre : l'adresse active d'abord tant qu'elle a moins de
     * 15 minutes et que le réseau n'a pas changé, puis les autres dans l'ordre donné par le NAS (le
     * réseau local en premier).
     */
    fun ordre(adresses: List<String>): List<String> {
        val permises = adresses.mapNotNull { PolitiqueAdresses.normaliser(it) }.filter(permise).distinct()
        val derniere = encoreValable()?.takeIf { it in permises } ?: return permises
        return listOf(derniere) + (permises - derniere)
    }

    fun estPermise(adresse: String): Boolean = permise(adresse)

    /** L'adresse active encore valable (moins de 15 min, même réseau), sans rien essayer d'autre. */
    fun encoreValable(): String? = active?.takeIf { horloge() - depuis < GARDE_MS && reseau() == reseauActif }

    fun reussie(adresse: String) {
        if (active != adresse || encoreValable() == null) depuis = horloge()
        reseauActif = reseau()
        active = adresse
    }

    fun echouee(adresse: String) {
        if (active == adresse) active = null
    }

    fun delaiConnexion(adresse: String): Long = if (PolitiqueAdresses.estLocale(adresse)) DELAI_LOCAL_MS else DELAI_HTTPS_MS

    fun delaiAppairage(adresse: String): Long = minOf(delaiConnexion(adresse), DELAI_APPAIRAGE_MS)
}

/**
 * Client de l'API v1 des tablettes (architecture §6.1), sur OkHttp. Toutes les requêtes portent
 * `Authorization: Bearer <jeton>` sauf l'appairage et la preuve d'identité ; avant d'envoyer le jeton
 * à une adresse `http://`, le client vérifie que le NAS qui répond connaît bien ce jeton (§6.6).
 *
 * Erreurs : [ErreurApi] (le NAS a répondu une erreur ; un 401 ne fait rien effacer) ou
 * [NasInjoignable] (aucune adresse ne répond).
 *
 * `reseau` (facultatif) : l'identifiant du réseau actuel, fourni par l'appli (ConnectivityManager). Il
 * entre dans la clé du cache des preuves d'identité et est installé dans [choix] : sur un autre réseau,
 * la preuve est refaite et l'adresse active oubliée (§6.6). Sans lui, c'est celui que [choix] connaît.
 */
class ClientApi(
    private val adresses: () -> List<String>,
    private val jeton: () -> String?,
    private val appareil: () -> String?,
    private val base: OkHttpClient = OkHttpClient(),
    val choix: ChoixAdresse = ChoixAdresse(),
    private val horloge: () -> Long = System::currentTimeMillis,
    private val aleatoire: SecureRandom = SecureRandom(),
    reseau: (() -> String?)? = null,
) : ApiSynchro, SourceFichiers {
    init {
        if (reseau != null) choix.reseau = reseau
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()
        const val PREFIXE = "/api/v1"
    }

    /**
     * Résultat de la preuve d'identité par adresse, par jeton (un ré-appairage refait la preuve) et par
     * réseau (la même adresse privée sur un autre Wi-Fi est un autre appareil) : (concorde, quand).
     * Gardé 15 minutes.
     */
    private val identites = ConcurrentHashMap<String, Pair<Boolean, Long>>()

    private fun client(adresse: String): OkHttpClient {
        val delai = choix.delaiConnexion(adresse)
        return base.newBuilder()
            // Jamais de redirection : le jeton ne doit partir que vers une adresse choisie et vérifiée.
            .followRedirects(false)
            .followSslRedirects(false)
            .connectTimeout(delai, TimeUnit.MILLISECONDS)
            .readTimeout(maxOf(30_000L, delai), TimeUnit.MILLISECONDS)
            .build()
    }

    private fun url(adresse: String, chemin: String) = adresse.trimEnd('/') + PREFIXE + chemin

    /** Lève [ErreurApi] si la réponse n'est pas un succès. */
    private fun verifier(reponse: Response) {
        if (reponse.isSuccessful) return
        val erreur = ErreurApi.depuis(reponse)
        reponse.close()
        throw erreur
    }

    /** La preuve d'identité (§6.6) : le NAS à cette adresse connaît-il notre jeton ? */
    fun verifierIdentite(adresse: String): Boolean {
        if (!PolitiqueAdresses.estLocale(adresse)) return true // https : le certificat suffit
        val j = jeton() ?: return false
        val a = appareil() ?: return false
        val cle = adresse + " " + Appairage.empreinte(j) + " " + (choix.reseau() ?: "?")
        val maintenant = horloge()
        identites[cle]?.let { (ok, quand) -> if (maintenant - quand < ChoixAdresse.GARDE_MS) return ok }
        val defi = Appairage.nouveauDefi(aleatoire)
        val corps = JsonApi.encodeToString(RequeteIdentite.serializer(), RequeteIdentite(a, defi)).toRequestBody(JSON)
        // Une IOException ici (NAS éteint) remonte telle quelle : l'adresse est alors simplement injoignable.
        val ok = client(adresse).newCall(Request.Builder().url(url(adresse, "/identite")).post(corps).build()).execute().use { r ->
            when {
                r.isSuccessful -> {
                    val preuve = runCatching { JsonApi.decodeFromString(ReponseIdentite.serializer(), r.body.string()).preuve }.getOrNull()
                    preuve != null && Appairage.preuveConcorde(preuve, Appairage.empreinte(j), defi)
                }
                // 404 : ce serveur ne connaît pas (ou plus) cette tablette, ou ce n'est pas notre NAS.
                r.code == 404 -> false
                // NAS occupé, trop d'essais… : adresse écartée pour cette fois, sans retenir la réponse.
                else -> return false
            }
        }
        identites[cle] = ok to maintenant
        return ok
    }

    /**
     * Exécute une requête sur la première adresse qui répond (et dont l'identité est prouvée) ;
     * `fabriquer` reçoit l'adresse et construit la requête. La réponse est rendue ouverte.
     */
    fun executer(avecJeton: Boolean = true, fabriquer: (String) -> Request.Builder): Response {
        val liste = choix.ordre(adresses())
        if (liste.isEmpty()) throw NasInjoignable("Aucune adresse utilisable du NAS n’est enregistrée.")
        var derniere: IOException? = null
        for (adresse in liste) {
            try {
                if (avecJeton && !verifierIdentite(adresse)) {
                    choix.echouee(adresse)
                    continue // autre appareil à la même adresse (Wi-Fi étranger) : on ne lui donne pas le jeton
                }
                val requete = fabriquer(adresse)
                if (avecJeton) jeton()?.let { requete.header("Authorization", "Bearer $it") }
                val reponse = client(adresse).newCall(requete.build()).execute()
                choix.reussie(adresse)
                return reponse
            } catch (e: IOException) {
                choix.echouee(adresse)
                derniere = e
            }
        }
        throw NasInjoignable(NasInjoignable.TEXTE, derniere)
    }

    private fun <T> lire(reponse: Response, serialiseur: KSerializer<T>): T = reponse.use {
        verifier(it)
        JsonApi.decodeFromString(serialiseur, it.body.string())
    }

    private fun <T> json(serialiseur: KSerializer<T>, valeur: T): RequestBody = JsonApi.encodeToString(serialiseur, valeur).toRequestBody(JSON)

    // --- Appairage (sans jeton) ---

    /**
     * POST /api/v1/appairage à une adresse donnée (QR ou saisie) ; renvoie le jeton (à garder chiffré).
     *
     * Dernière barrière du §6.6 : le code à distance (16 caractères) ne part jamais vers une adresse http,
     * quoi que demande l'appelant ([IllegalArgumentException], rien n'est envoyé).
     *
     * [NasInjoignable.demandePartie] dit si la demande était partie quand la connexion s'est coupée ; une
     * réponse qui n'est pas celle de Partitions donne une [ErreurApi] dont `duNas` est faux.
     */
    fun appairer(adresse: String, requete: RequeteAppairage): ReponseAppairage {
        val normalisee = PolitiqueAdresses.normaliser(adresse)?.takeIf { choix.estPermise(it) }
            ?: throw IllegalArgumentException("Adresse refusée : seules les adresses https, ou http sur le réseau local, sont permises.")
        require(PolitiqueAdresses.estHttps(normalisee) || Appairage.normaliserCodeDistant(requete.code) == null) {
            "Le code à distance ne part qu'en https."
        }
        val envoi = SuiviEnvoi()
        val client = client(normalisee).newBuilder()
            .connectTimeout(choix.delaiAppairage(normalisee), TimeUnit.MILLISECONDS)
            .eventListener(envoi)
            .build()
        val resultat = try {
            val reponse = client.newCall(Request.Builder().url(url(normalisee, "/appairage")).post(UnSeulEnvoi(json(RequeteAppairage.serializer(), requete))).build()).execute()
            reponse.use {
                verifier(it)
                val corps = it.body.string()
                try {
                    JsonApi.decodeFromString(ReponseAppairage.serializer(), corps)
                } catch (e: SerializationException) {
                    // « 200 » d'une box ou d'un portail Wi-Fi : ce n'est pas notre NAS qui a répondu.
                    throw ErreurApi(it.code, ErreurApi.codeDuStatut(it.code), corps.take(200), duNas = false)
                }
            }
        } catch (e: IOException) {
            throw NasInjoignable(NasInjoignable.TEXTE, e, demandePartie = envoi.partie)
        }
        choix.reussie(normalisee)
        return resultat
    }

    /**
     * Un corps envoyé une fois au plus. OkHttp renvoie de lui-même une demande dont la connexion se coupe ; ici, le
     * NAS a peut-être déjà accepté le code, et le second envoi ferait croire à un code périmé.
     */
    private class UnSeulEnvoi(private val corps: RequestBody) : RequestBody() {
        override fun contentType() = corps.contentType()
        override fun contentLength() = corps.contentLength()
        override fun writeTo(sink: BufferedSink) = corps.writeTo(sink)
        override fun isOneShot() = true
    }

    /** Retient si la demande a commencé à partir (connexion établie, certificat vérifié en https). */
    private class SuiviEnvoi : EventListener() {
        @Volatile var partie = false
            private set

        override fun requestHeadersStart(call: Call) {
            partie = true
        }
    }

    // --- Synchro ---

    override fun moi(): ReponseMoi = lire(executer { Request.Builder().url(url(it, "/moi")).get() }, ReponseMoi.serializer())

    override fun modifierMoi(requete: RequeteMoi): ReponseMoi =
        lire(executer { Request.Builder().url(url(it, "/moi")).patch(json(RequeteMoi.serializer(), requete)) }, ReponseMoi.serializer())

    override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage = lire(
        executer { Request.Builder().url(url(it, "/synchro?depuis=$depuis&limite=$limite" + if (complet) "&complet=1" else "")).get() },
        ReponseTirage.serializer(),
    )

    override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi =
        lire(executer { Request.Builder().url(url(it, "/synchro")).post(json(RequeteEnvoi.serializer(), requete)) }, ReponseEnvoi.serializer())

    // --- Fichiers ---

    /**
     * GET d'un fichier (PDF ou APK), à partir de l'octet `debut` : `Range: bytes=<debut>-` et
     * `If-Range: "<etag>"`. La réponse est rendue ouverte (200, 206, ou une erreur à traiter par
     * l'appelant : 416, 409, 503…).
     */
    override fun ouvrir(chemin: String, debut: Long, etag: String?): Response = executer {
        val r = Request.Builder().url(url(it, chemin)).get()
        if (debut > 0) {
            r.header("Range", "bytes=$debut-")
            etag?.let { e -> r.header("If-Range", "\"$e\"") }
        }
        r
    }

    fun cheminFichier(sha256: String) = "/fichiers/$sha256"

    fun cheminMiniature(sha256: String, page: Int, largeur: Int) = "/fichiers/$sha256/pages/$page.jpg?largeur=$largeur"

    /**
     * Le haut d'une page, cadré sur le titre et les premières portées (§6.1), tournée comme dans le lecteur. Un NAS plus
     * ancien ignore `cadre` et répond la page entière.
     */
    fun cheminMiniatureTitre(sha256: String, page: Int, rotation: Int) =
        "/fichiers/$sha256/pages/$page.jpg?cadre=titre" + if (rotation == 0) "" else "&rotation=$rotation"

    // --- Imports, application, journal ---

    /** POST /api/v1/imports : un fichier par requête (§12.11). 200 si cet uuid existait déjà. */
    fun envoyerImport(uuid: String, fichier: File, nom: String, typeMime: String, uuidPartie: String?): ReponseImport {
        val corps = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("uuid", uuid)
            .addFormDataPart("nom", nom)
            .apply { uuidPartie?.let { addFormDataPart("uuid_partie", it) } }
            .addFormDataPart("fichier", nom, fichier.asRequestBody(typeMime.toMediaType()))
            .build()
        return lire(executer { Request.Builder().url(url(it, "/imports")).post(corps) }, ReponseImport.serializer())
    }

    fun imports(uuids: List<String>): ReponseImports =
        lire(executer { Request.Builder().url(url(it, "/imports?uuids=" + uuids.joinToString(","))).get() }, ReponseImports.serializer())

    /** GET /api/v1/application ; null si le NAS n'a pas d'APK (404). */
    fun application(): VersionApplication? {
        val reponse = executer { Request.Builder().url(url(it, "/application")).get() }
        if (reponse.code == 404) {
            reponse.close()
            return null
        }
        return lire(reponse, VersionApplication.serializer())
    }

    fun journal(requete: RequeteJournal) {
        executer { Request.Builder().url(url(it, "/journal")).post(json(RequeteJournal.serializer(), requete)) }.use { verifier(it) }
    }
}
