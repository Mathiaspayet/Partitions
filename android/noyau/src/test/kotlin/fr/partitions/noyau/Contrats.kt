package fr.partitions.noyau

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import java.io.File

/**
 * Accès aux contrats partagés du dépôt (dossier `contrats/`, architecture §15). Gradle donne leur
 * chemin par la propriété système « partitions.contrats » ; à défaut (lancement depuis un éditeur),
 * on les cherche en remontant depuis le dossier courant.
 */
object Contrats {
    val dossier: File by lazy {
        System.getProperty("partitions.contrats")?.let { File(it) }?.takeIf { it.isDirectory }
            ?: generateSequence(File("").absoluteFile) { it.parentFile }
                .map { File(it, "contrats") }
                .firstOrNull { File(it, "uuid.json").isFile }
            ?: error("Dossier contrats/ introuvable")
    }

    val json = Json { ignoreUnknownKeys = true }

    fun fichier(nom: String): File = File(dossier, nom).also { require(it.isFile) { "Contrat absent : $it" } }

    fun lire(nom: String): JsonObject = json.parseToJsonElement(fichier(nom).readText()).jsonObject
}

// Petits raccourcis de lecture des contrats (JSON quelconque).
val JsonElement?.obj: JsonObject get() = (this ?: error("objet attendu")).jsonObject
val JsonElement?.arr: JsonArray get() = (this ?: error("liste attendue")).jsonArray
val JsonElement?.estNul: Boolean get() = this == null || this is JsonNull
val JsonElement?.str: String? get() = if (this.estNul) null else this!!.jsonPrimitive.content
val JsonElement?.int: Int? get() = if (this.estNul) null else this!!.jsonPrimitive.intOrNull
val JsonElement?.long: Long? get() = if (this.estNul) null else this!!.jsonPrimitive.longOrNull
val JsonElement?.double: Double? get() = if (this.estNul) null else this!!.jsonPrimitive.doubleOrNull
val JsonElement?.bool: Boolean? get() = if (this.estNul) null else this!!.jsonPrimitive.booleanOrNull
fun JsonElement?.liste(): List<JsonElement> = if (this.estNul) emptyList() else this!!.jsonArray
fun JsonPrimitive.estTexte(): Boolean = isString
