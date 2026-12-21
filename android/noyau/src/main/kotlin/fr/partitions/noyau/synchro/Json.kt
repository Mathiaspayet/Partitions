package fr.partitions.noyau.synchro

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import java.math.BigDecimal
import java.time.Instant
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/** Petits outils JSON du moteur de synchro. */
object OutilsJson {
    /**
     * Égalité de deux valeurs JSON comme le serveur la voit (Python) : 1 et 1.0 sont égaux, une clé
     * absente vaut null. Les textes ne sont jamais égaux à des nombres.
     */
    fun egaux(a: JsonElement?, b: JsonElement?): Boolean {
        val x = a ?: JsonNull
        val y = b ?: JsonNull
        if (x is JsonNull || y is JsonNull) return x is JsonNull && y is JsonNull
        return when (x) {
            is JsonObject -> y is JsonObject && (x.keys + y.keys).all { egaux(x[it], y[it]) }
            is JsonArray -> y is JsonArray && x.size == y.size && x.indices.all { egaux(x[it], y[it]) }
            is JsonPrimitive -> {
                if (y !is JsonPrimitive) return false
                if (x.isString || y.isString) return x.isString && y.isString && x.content == y.content
                val bx = x.booleanOrNull
                val by = y.booleanOrNull
                if (bx != null || by != null) return bx == by
                val nx = x.content.toBigDecimalOrNull()
                val ny = y.content.toBigDecimalOrNull()
                if (nx != null && ny != null) return nx.compareTo(ny) == 0
                x.doubleOrNull == y.doubleOrNull
            }
        }
    }

    private fun String.toBigDecimalOrNull(): BigDecimal? = try { BigDecimal(this) } catch (e: NumberFormatException) { null }

    /** Date et heure au format de l'API : « 2026-12-21T19:15:03Z », millisecondes seulement si non nulles. */
    fun texteDate(instant: Instant): String {
        val tronque = instant.truncatedTo(ChronoUnit.MILLIS)
        val texte = DateTimeFormatter.ISO_INSTANT.format(tronque)
        return texte
    }

    fun lireDate(texte: String?): Instant? = try {
        texte?.let { Instant.parse(it) }
    } catch (e: Exception) {
        null
    }
}
