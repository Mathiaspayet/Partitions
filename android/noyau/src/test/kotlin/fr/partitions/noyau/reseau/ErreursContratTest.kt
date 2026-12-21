package fr.partitions.noyau.reseau

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Tous les cas de contrats/erreurs.json : l'appli affiche exactement les textes du site. */
class ErreursContratTest {
    private val contrat = Json.parseToJsonElement(File(System.getProperty("partitions.contrats"), "erreurs.json").readText()).jsonObject

    private fun reponse(statut: Int, corps: String) = Response.Builder().request(Request.Builder().url("http://192.168.1.2:8050/").build())
        .protocol(Protocol.HTTP_1_1).code(statut).message("").body(corps.toResponseBody()).build()

    @Test
    fun `chaque erreur de la liste fermee est connue du noyau, avec ses textes`() {
        val toutes = contrat["reponses"]!!.jsonArray + contrat["par_changement"]!!.jsonArray
        assertTrue(toutes.size >= 18)
        for (e in toutes.map { it.jsonObject }) {
            val code = e["code"]!!.jsonPrimitive.content
            val definition = CatalogueErreurs.definition(code) ?: throw AssertionError("code inconnu du noyau : $code")
            assertEquals(code, e["message"]!!.jsonPrimitive.content, definition.message)
            assertEquals(code, e["action"]?.jsonPrimitive?.content ?: "", definition.action)
            assertTrue("message vide pour $code", definition.message.isNotBlank())
        }
        assertEquals(toutes.size, CatalogueErreurs.erreurs.size)
    }

    @Test
    fun `chaque reponse d'erreur du NAS se lit en ErreurApi, avec ou sans corps`() {
        for (e in contrat["reponses"]!!.jsonArray.map { it.jsonObject }) {
            val code = e["code"]!!.jsonPrimitive.content
            val statut = e["statut_http"]!!.jsonPrimitive.int
            val lue = ErreurApi.depuis(reponse(statut, """{"erreur": "$code", "message": "texte du serveur", "detail": "A1B2"}"""))
            assertEquals(code, lue.code)
            assertEquals(statut, lue.statut)
            assertEquals(e["message"]!!.jsonPrimitive.content, lue.texte)
            assertEquals(statut == 401, lue.jetonRefuse)
            // Sans corps lisible (page d'erreur d'un proxy), le code par défaut du statut est lui aussi dans la liste.
            val sansCorps = ErreurApi.depuis(reponse(statut, "<html>erreur</html>"))
            assertTrue("${sansCorps.code} hors de la liste", CatalogueErreurs.definition(sansCorps.code) != null)
            assertEquals(statut, (CatalogueErreurs.erreurs.getValue(sansCorps.code).statutHttp ?: statut))
        }
        assertTrue(CatalogueErreurs.definition(ErreurApi.codeDuStatut(500)) != null)
        assertTrue(contrat["reponses"]!!.jsonArray.all { it is JsonObject })
    }
}
