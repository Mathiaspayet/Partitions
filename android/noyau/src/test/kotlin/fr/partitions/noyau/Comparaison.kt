package fr.partitions.noyau

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import org.junit.Assert.fail
import kotlin.math.abs

/** Transforme une valeur Kotlin simple (nombres, textes, listes, maps) en JSON, pour la comparer aux contrats. */
fun versJson(valeur: Any?): JsonElement = when (valeur) {
    null -> JsonNull
    is JsonElement -> valeur
    is Boolean -> JsonPrimitive(valeur)
    is Number -> JsonPrimitive(valeur)
    is String -> JsonPrimitive(valeur)
    is Map<*, *> -> JsonObject(valeur.entries.associate { it.key.toString() to versJson(it.value) })
    is Iterable<*> -> JsonArray(valeur.map { versJson(it) })
    is DoubleArray -> JsonArray(valeur.map { JsonPrimitive(it) })
    is IntArray -> JsonArray(valeur.map { JsonPrimitive(it) })
    else -> error("Type non pris en charge : ${valeur::class}")
}

/**
 * Compare un résultat à la valeur attendue d'un contrat : nombres à la tolérance près, listes de même
 * longueur, objets attendus éventuellement partiels (les clés absentes de l'attendu ne comptent pas).
 */
fun assertProche(message: String, attendu: JsonElement?, obtenu: JsonElement?, tolerance: Double = 1e-6, partiel: Boolean = false) {
    val ecart = ecart(attendu ?: JsonNull, obtenu ?: JsonNull, tolerance, partiel, "")
    if (ecart != null) fail("$message : $ecart\nattendu : $attendu\nobtenu  : $obtenu")
}

private fun ecart(attendu: JsonElement, obtenu: JsonElement, tolerance: Double, partiel: Boolean, chemin: String): String? {
    when (attendu) {
        is JsonNull -> return if (obtenu is JsonNull) null else "$chemin : null attendu, $obtenu obtenu"
        is JsonPrimitive -> {
            if (obtenu !is JsonPrimitive || obtenu is JsonNull) return "$chemin : $attendu attendu, $obtenu obtenu"
            if (attendu.isString) return if (obtenu.isString && obtenu.content == attendu.content) null else "$chemin : $attendu attendu, $obtenu obtenu"
            val booleen = attendu.booleanOrNull
            if (booleen != null && !attendu.content.first().isDigit()) {
                return if (obtenu.booleanOrNull == booleen && !obtenu.isString) null else "$chemin : $attendu attendu, $obtenu obtenu"
            }
            val a = attendu.doubleOrNull ?: return "$chemin : nombre illisible $attendu"
            val b = if (obtenu.isString) null else obtenu.doubleOrNull
            return if (b != null && abs(a - b) <= tolerance) null else "$chemin : $attendu attendu, $obtenu obtenu"
        }
        is JsonArray -> {
            if (obtenu !is JsonArray) return "$chemin : liste attendue, $obtenu obtenu"
            if (obtenu.size != attendu.size) return "$chemin : ${attendu.size} éléments attendus, ${obtenu.size} obtenus"
            for (i in attendu.indices) ecart(attendu[i], obtenu[i], tolerance, partiel, "$chemin[$i]")?.let { return it }
            return null
        }
        is JsonObject -> {
            if (obtenu !is JsonObject) return "$chemin : objet attendu, $obtenu obtenu"
            if (!partiel && obtenu.keys != attendu.keys) return "$chemin : clés ${attendu.keys} attendues, ${obtenu.keys} obtenues"
            for ((cle, valeur) in attendu) {
                val o = obtenu[cle] ?: return "$chemin.$cle : absent"
                ecart(valeur, o, tolerance, partiel, "$chemin.$cle")?.let { return it }
            }
            return null
        }
    }
}
