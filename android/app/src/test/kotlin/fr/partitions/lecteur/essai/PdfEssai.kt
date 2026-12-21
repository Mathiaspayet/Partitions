package fr.partitions.lecteur.essai

import fr.partitions.noyau.Contrats
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject

/**
 * Les pages des PDF d'essai de contrats/pdf, au format de Partie.pages (§5.3) plus « taille » (taille du
 * repère des annotations, en points) : pdf/essais.json pour partie-essai.pdf et tailles-mixtes.pdf,
 * reperes.json pour reperes.pdf (ni rotation ni rognage).
 */
object PdfEssai {
    val NOMS = listOf("partie-essai.pdf", "tailles-mixtes.pdf", "reperes.pdf")

    private val pages: Map<String, List<JsonObject>> by lazy {
        val essais = Contrats.lire("pdf/essais.json")["fichiers"]!!.jsonObject
        val depuisEssais = essais.keys.associateWith { nom -> (essais[nom]!!.jsonObject["pages"] as JsonArray).map { it.jsonObject } }
        val reperes = (Contrats.lire("reperes.json")["pages"] as JsonArray).map { p ->
            buildJsonObject {
                put("taille", p.jsonObject["taille_repere"]!!)
                put("rotation", JsonPrimitive(0))
                put("rognage", JsonNull)
                put("rognage_auto", JsonNull)
                put("coupure", JsonNull)
                put("coupure_auto", JsonNull)
            }
        }
        depuisEssais + ("reperes.pdf" to reperes)
    }

    fun pages(nom: String): List<JsonObject> = pages[nom] ?: error("PDF d'essai inconnu : $nom")

    fun nbPages(nom: String): Int = pages(nom).size
}
