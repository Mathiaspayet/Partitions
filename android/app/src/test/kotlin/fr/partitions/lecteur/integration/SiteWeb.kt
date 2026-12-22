package fr.partitions.lecteur.integration

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.FormBody
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.junit.Assert.assertEquals
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Le site de Partitions, utilisé comme le ferait le musicien dans son navigateur : connexion, page
 * « Importer » (dépôt d'un PDF), page de vérification de l'import, bouton « Valider ». Les mêmes
 * requêtes que le JavaScript des pages (jeton CSRF dans l'en-tête, réponses JSON).
 */
class SiteWeb(private val adresse: String) {
    private val cookies = HashMap<String, Cookie>()
    private val http = OkHttpClient.Builder()
        .cookieJar(
            object : CookieJar {
                override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
                    for (c in cookies) this@SiteWeb.cookies[c.name] = c
                }

                override fun loadForRequest(url: HttpUrl): List<Cookie> = cookies.values.toList()
            },
        )
        .followRedirects(false)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    private val csrf: String get() = cookies["partitions_csrftoken"]?.value ?: error("pas de jeton CSRF : se connecter d'abord")

    private fun texte(requete: Request): Pair<Int, String> = http.newCall(requete).execute().use { it.code to it.body.string() }

    /** La page de connexion, puis le formulaire rempli (nom d'utilisateur et mot de passe). */
    fun connecter(utilisateur: String, motDePasse: String) {
        val (_, page) = texte(Request.Builder().url("$adresse/comptes/connexion/").build())
        val jeton = Regex("name=\"csrfmiddlewaretoken\" value=\"([^\"]+)\"").find(page)?.groupValues?.get(1)
            ?: error("formulaire de connexion sans jeton CSRF")
        val corps = FormBody.Builder().add("csrfmiddlewaretoken", jeton).add("username", utilisateur).add("password", motDePasse).build()
        val (code, _) = texte(Request.Builder().url("$adresse/comptes/connexion/").post(corps).build())
        assertEquals("connexion au site refusée", 302, code)
    }

    /** Page « Importer » : un fichier déposé. Renvoie l'uuid de l'import créé. */
    fun deposer(pdf: File): String {
        val corps = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("fichier", pdf.name, pdf.asRequestBody("application/pdf".toMediaType()))
            .build()
        val (code, reponse) = texte(
            Request.Builder().url("$adresse/import/deposer/").post(corps)
                .header("X-CSRFToken", csrf).header("Accept", "application/json").build(),
        )
        assertEquals("dépôt refusé : $reponse", 201, code)
        return Json.parseToJsonElement(reponse).jsonObject["import"]!!.jsonObject["uuid"]!!.jsonPrimitive.content
    }

    /** L'état d'un import (`recu`, `analyse`, `a_verifier`, `valide`, `ecarte`, `erreur`) et son message. */
    fun etat(uuid: String): Pair<String, String> {
        val (_, reponse) = texte(Request.Builder().url("$adresse/import/etats/?uuid=$uuid").header("Accept", "application/json").build())
        val imp = Json.parseToJsonElement(reponse).jsonObject["imports"]!!.jsonArray.single().jsonObject
        return imp["etat"]!!.jsonPrimitive.content to imp["message"]!!.jsonPrimitive.content
    }

    /** Attend que l'import quitte `recu`/`analyse` (le worker l'analyse), ou atteigne [voulu]. */
    fun attendre(uuid: String, voulu: String, serveur: ServeurDeTest, delaiS: Long = 240): String {
        val limite = System.nanoTime() + TimeUnit.SECONDS.toNanos(delaiS)
        while (true) {
            val (etat, message) = etat(uuid)
            if (etat == voulu) return etat
            if (etat == "erreur" || etat == "ecarte") throw AssertionError("import $etat : $message\n${serveur.journalDuWorker()}")
            serveur.verifierWorker()
            if (System.nanoTime() > limite) throw AssertionError("import resté « $etat » :\n${serveur.journalDuWorker()}")
            Thread.sleep(500)
        }
    }

    /** Les données de la page de vérification (le JSON que la page passe à son JavaScript). */
    fun verification(uuid: String): JsonObject {
        val (code, page) = texte(Request.Builder().url("$adresse/import/$uuid/").build())
        assertEquals(200, code)
        val json = Regex("<script id=\"donnees-verification\" type=\"application/json\">(.*?)</script>", RegexOption.DOT_MATCHES_ALL)
            .find(page)?.groupValues?.get(1) ?: error("page de vérification sans données (import pas prêt ?)")
        return Json.parseToJsonElement(json).jsonObject
    }

    /** Bouton « Valider » de la page de vérification, avec la proposition (éventuellement corrigée). */
    fun valider(uuid: String, proposition: JsonObject) {
        val corps = buildJsonObject { put("proposition", proposition) }.toString().toRequestBody("application/json".toMediaType())
        val (code, reponse) = texte(
            Request.Builder().url("$adresse/import/$uuid/valider").post(corps)
                .header("X-CSRFToken", csrf).header("Accept", "application/json").build(),
        )
        assertEquals("validation refusée : $reponse", 200, code)
    }

    companion object {
        /** La proposition avec, en plus, les formations au répertoire desquelles ajouter l'œuvre. */
        fun avecFormations(proposition: JsonObject, formations: List<String>): JsonObject =
            JsonObject(proposition + ("ensembles" to JsonArray(formations.map { JsonPrimitive(it) })))
    }
}
