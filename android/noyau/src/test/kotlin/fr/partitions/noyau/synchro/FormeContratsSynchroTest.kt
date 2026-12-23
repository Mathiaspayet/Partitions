package fr.partitions.noyau.synchro

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.modeles.Changement
import fr.partitions.noyau.modeles.DonneesAnnotation
import fr.partitions.noyau.modeles.DonneesChoixPartie
import fr.partitions.noyau.modeles.DonneesEnsemble
import fr.partitions.noyau.modeles.DonneesFavori
import fr.partitions.noyau.modeles.DonneesLecture
import fr.partitions.noyau.modeles.DonneesMorceauArchive
import fr.partitions.noyau.modeles.DonneesOeuvre
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.RequeteEnvoi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Les quatre fichiers de contrats/synchro/ vus par les modèles du noyau : chaque corps d'envoi
 * (tel qu'une tablette ou le lecteur web l'écrit) se lit avec [RequeteEnvoi] et se réécrit à
 * l'identique (base_revision toujours présente, base absente pour une création) ; chaque objet décrit
 * (état initial, créations des tablettes, objets attendus) se lit avec les modèles typés. Le
 * comportement du moteur est rejoué par [ScenariosTablettesTest] ; celui du serveur, par les tests
 * Python et par l'essai d'intégration.
 */
class FormeContratsSynchroTest {
    private val strict = Json { ignoreUnknownKeys = false }
    private val fichiers = listOf("tirage", "envoi", "corbeille", "tablettes")

    private val typés: Map<String, KSerializer<*>> = mapOf(
        "oeuvre" to DonneesOeuvre.serializer(), "ensemble" to DonneesEnsemble.serializer(), "setlist" to DonneesSetlist.serializer(),
        "annotation" to DonneesAnnotation.serializer(), "favori" to DonneesFavori.serializer(), "choix_partie" to DonneesChoixPartie.serializer(),
        "lecture" to DonneesLecture.serializer(), "morceau_archive" to DonneesMorceauArchive.serializer(),
    )

    private fun JsonElement?.texte() = (this as? JsonPrimitive)?.contentOrNull

    /** Les révisions symboliques (« marque:… », « actuelle:… ») deviennent un nombre quelconque. */
    private fun sansSymboles(e: JsonElement): JsonElement = when (e) {
        is JsonObject -> JsonObject(e.mapValues { sansSymboles(it.value) })
        is JsonArray -> JsonArray(e.map { sansSymboles(it) })
        is JsonPrimitive -> if (e.isString && (e.content.startsWith("marque:") || e.content.startsWith("actuelle:"))) JsonPrimitive(7) else e
        else -> e
    }

    private fun etapes(scenario: JsonObject): List<JsonObject> {
        val toutes = ArrayList<JsonObject>()
        fun parcourir(liste: JsonElement?) {
            for (e in (liste as? JsonArray).orEmpty()) {
                val o = e.jsonObject
                toutes.add(o)
                when (val p = o["pendant"]) {
                    is JsonArray -> parcourir(p)
                    is JsonObject -> parcourir(p["etapes"])
                    else -> Unit
                }
            }
        }
        parcourir(scenario["etapes"])
        return toutes
    }

    /** Un corps qu'une tablette correcte peut écrire : forme valide, sans champ inconnu. */
    private fun corpsBienForme(corps: JsonObject): Boolean = corps["changements"]?.jsonArray?.all { c ->
        val o = c as? JsonObject ?: return@all false
        o["uuid"].texte()?.matches(Regex("[0-9a-f-]{36}")) == true && o["id_changement"].texte() != null && "base_revision" in o &&
            o["donnees"] is JsonObject && o["type"].texte() in setOf("annotation", "favori", "choix_partie", "lecture", "setlist", "partie", "morceau_archive")
    } == true

    @Test
    fun `chaque corps d'envoi se relit et se reecrit a l'identique`() {
        var relus = 0
        for (nom in fichiers) {
            for (s in Contrats.lire("synchro/$nom.json")["scenarios"]!!.jsonArray) {
                for (etape in etapes(s.jsonObject)) {
                    val corps = (etape["corps"] as? JsonObject)?.let { sansSymboles(it).jsonObject } ?: continue
                    if (!corpsBienForme(corps)) continue // corps volontairement abîmés des tests de validation
                    val requete = strict.decodeFromJsonElement(RequeteEnvoi.serializer(), corps)
                    val reecrit = JsonApi.encodeToJsonElement(RequeteEnvoi.serializer(), requete)
                    assertTrue("${s.jsonObject["nom"]} : $corps\n devient $reecrit", OutilsJson.egaux(corps, reecrit) && sousEnsemble(corps, reecrit))
                    for (c in requete.changements) {
                        assertTrue("base absente pour une création", c.baseRevision != null || c.base == null || c.base!!.isEmpty())
                        val texte = JsonApi.encodeToString(Changement.serializer(), c)
                        assertTrue("base_revision toujours écrite : $texte", texte.contains("\"base_revision\":"))
                    }
                    relus++
                }
            }
        }
        assertTrue("corps relus : $relus", relus >= 40)
    }

    private fun lireType(type: String, donnees: JsonObject, ou: String) {
        if (type == "partie") {
            // Une partie décrite donne seulement son fichier : les champs manquants ont leur valeur par défaut.
            JsonApi.decodeFromJsonElement(DonneesPartie.serializer(), donnees)
            return
        }
        val serialiseur = typés[type] ?: return
        try {
            JsonApi.decodeFromJsonElement(serialiseur, donnees)
        } catch (e: Exception) {
            throw AssertionError("$ou : $type illisible ($donnees) : ${e.message}", e)
        }
    }

    @Test
    fun `chaque objet decrit se lit avec les modeles types`() {
        var lus = 0
        for (nom in fichiers) {
            for (s in Contrats.lire("synchro/$nom.json")["scenarios"]!!.jsonArray) {
                val scenario = s.jsonObject
                val ou = "$nom/${scenario["nom"].texte()}"
                for (o in (scenario["etat_initial"]?.jsonObject?.get("objets") as? JsonArray).orEmpty()) {
                    val d = o.jsonObject["donnees"] as? JsonObject ?: continue
                    lireType(o.jsonObject["type"].texte()!!, d, ou)
                    lus++
                }
                for (etape in etapes(scenario)) {
                    if (etape["tablette"] != null && etape["action"].texte() == "creer") {
                        lireType(etape["type"].texte()!!, etape["donnees"]!!.jsonObject, ou)
                        lus++
                    }
                    val objets = (etape["attendu"] as? JsonObject)?.get("objets")
                    if (objets is JsonObject) {
                        for ((uuid, objet) in objets) {
                            val partiel = objet.jsonObject
                            if ("type" in partiel && "uuid" in partiel && "donnees" in partiel) {
                                JsonApi.decodeFromJsonElement(ObjetSynchro.serializer(), partiel)
                                lus++
                            }
                            assertTrue(uuid.isNotEmpty())
                        }
                    }
                }
            }
        }
        assertTrue("objets lus : $lus", lus >= 100)
    }

    @Test
    fun `les quatre fichiers sont bien la`() {
        for (nom in fichiers) {
            val contrat = Contrats.lire("synchro/$nom.json")
            assertEquals(1, (contrat["version"] as JsonPrimitive).content.toInt())
            assertTrue(contrat["scenarios"]!!.jsonArray.isNotEmpty())
        }
    }
}
