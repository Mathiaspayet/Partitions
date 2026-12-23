package fr.partitions.noyau.reseau

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.modeles.CorpsErreur
import fr.partitions.noyau.modeles.DonneesAnnotation
import fr.partitions.noyau.modeles.DonneesChoixPartie
import fr.partitions.noyau.modeles.DonneesEnsemble
import fr.partitions.noyau.modeles.DonneesFavori
import fr.partitions.noyau.modeles.DonneesInstrument
import fr.partitions.noyau.modeles.DonneesLecture
import fr.partitions.noyau.modeles.DonneesMorceauArchive
import fr.partitions.noyau.modeles.DonneesOeuvre
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesPupitre
import fr.partitions.noyau.modeles.DonneesRepertoire
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.DonneesUtilisateur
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
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.modeles.VersionApplication
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Réponses de référence de l'API v1 (contrats/api_v1/, écrites par le serveur Django) lues par les
 * modèles du noyau. Une référence qui ne se lit plus signale une rupture de l'API entre le serveur et
 * l'appli (architecture §6.7). Lecture double : avec [JsonApi] (celui du client) et avec un JSON qui
 * ne corrige aucune valeur (un type changé côté serveur échoue ici au lieu d'être remplacé en silence).
 */
class ReponsesApiContratTest {
    private val sansCorrection = Json { ignoreUnknownKeys = true }

    private fun reference(nom: String): JsonObject = Contrats.lire("api_v1/$nom")

    private fun <T> lireLesDeux(serialiseur: KSerializer<T>, element: JsonObject): T {
        val sansRien = sansCorrection.decodeFromJsonElement(serialiseur, element)
        val parLeClient = JsonApi.decodeFromJsonElement(serialiseur, element)
        assertEquals("le client a dû corriger une valeur : un type a changé côté serveur", sansRien, parLeClient)
        return parLeClient
    }

    private fun <T> reponse(nom: String, serialiseur: KSerializer<T>): T =
        lireLesDeux(serialiseur, reference(nom)["reponse"]!!.jsonObject)

    private fun <T> corps(nom: String, serialiseur: KSerializer<T>): T =
        lireLesDeux(serialiseur, reference(nom)["requete"]!!.jsonObject["corps"]!!.jsonObject)

    @Test
    fun `toutes les references sont couvertes`() {
        val attendus = setOf(
            "appairage.json", "application.json", "erreur.json", "identite.json", "imports_envoi.json",
            "imports_etat.json", "journal.json", "moi.json", "moi_modifier.json", "synchro_envoi.json",
            "synchro_tirage.json",
        )
        val presents = File(Contrats.dossier, "api_v1").listFiles { f -> f.name.endsWith(".json") }!!.map { it.name }.toSet()
        assertEquals("Une nouvelle référence de l'API doit être lue par ce test", attendus, presents)
    }

    @Test
    fun `appairage et identite`() {
        val requete = corps("appairage.json", RequeteAppairage.serializer())
        assertTrue(requete.code.isNotEmpty())
        val appairage = reponse("appairage.json", ReponseAppairage.serializer())
        assertTrue(appairage.jeton.isNotEmpty())
        assertTrue(appairage.appareil.uuid.isNotEmpty())
        assertNotNull(appairage.epoque)
        corps("identite.json", RequeteIdentite.serializer())
        assertEquals(64, reponse("identite.json", ReponseIdentite.serializer()).preuve.length)
    }

    @Test
    fun `moi en lecture et en modification`() {
        for (nom in listOf("moi.json", "moi_modifier.json")) {
            val moi = reponse(nom, ReponseMoi.serializer())
            assertNotNull(moi.utilisateur)
            assertNotNull(moi.appareil)
            assertNotNull(moi.serveur.epoque)
        }
        val modification = corps("moi_modifier.json", RequeteMoi.serializer())
        assertNotNull(modification.etat)
    }

    @Test
    fun `tirage avec les treize types lus par les fiches typees`() {
        val tirage = reponse("synchro_tirage.json", ReponseTirage.serializer())
        val fiches: Map<String, KSerializer<*>> = mapOf(
            "utilisateur" to DonneesUtilisateur.serializer(), "instrument" to DonneesInstrument.serializer(),
            "ensemble" to DonneesEnsemble.serializer(), "pupitre" to DonneesPupitre.serializer(),
            "oeuvre" to DonneesOeuvre.serializer(), "repertoire" to DonneesRepertoire.serializer(),
            "partie" to DonneesPartie.serializer(), "choix_partie" to DonneesChoixPartie.serializer(),
            "lecture" to DonneesLecture.serializer(), "setlist" to DonneesSetlist.serializer(),
            "annotation" to DonneesAnnotation.serializer(), "favori" to DonneesFavori.serializer(),
            "morceau_archive" to DonneesMorceauArchive.serializer(),
        )
        assertEquals(fiches.keys, tirage.objets.map { it.type }.toSet())
        for (objet in tirage.objets) {
            assertTrue("type inconnu du noyau : ${objet.type}", objet.type in TypesObjet.TOUS)
            lireLesDeux(fiches.getValue(objet.type), objet.donnees)
        }
    }

    @Test
    fun `envoi de changements`() {
        val requete = corps("synchro_envoi.json", RequeteEnvoi.serializer())
        val envoi = reponse("synchro_envoi.json", ReponseEnvoi.serializer())
        assertEquals(requete.changements.size, envoi.resultats.size)
        assertEquals("applique", envoi.resultats.single().statut)
    }

    @Test
    fun `imports, application, journal et erreur`() {
        assertEquals("recu", reponse("imports_envoi.json", ReponseImport.serializer()).import.etat)
        assertEquals(1, reponse("imports_etat.json", ReponseImports.serializer()).imports.size)
        assertTrue(reponse("application.json", VersionApplication.serializer()).versionCode > 0)
        assertEquals(2, corps("journal.json", RequeteJournal.serializer()).evenements.size)
        val journal = reference("journal.json")["reponse"]!!.jsonObject
        assertTrue("enregistres" in journal && "ignores" in journal)
        val erreur = reponse("erreur.json", CorpsErreur.serializer())
        val codes = Contrats.lire("erreurs.json")["reponses"]!!.jsonArray.map { it.jsonObject["code"]!!.jsonPrimitive.content }
        assertTrue("code hors de la liste fermée : ${erreur.erreur}", erreur.erreur in codes)
    }
}
