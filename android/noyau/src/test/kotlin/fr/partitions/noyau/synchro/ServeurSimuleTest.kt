package fr.partitions.noyau.synchro

import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/**
 * Le serveur simulé doit rester le miroir de echanges.py (et de setlists.auteur_version) sur les cas que
 * l'étape « ecrire » des scénarios partagés ne sait pas jouer : une version écrite par Claude.
 */
class ServeurSimuleTest {
    private val sacha = "c0000000-0000-4000-8000-000000000002"
    private val s1 = "5e000000-0000-4000-8000-000000000001"
    private val debut = Instant.parse("2026-12-22T19:00:00Z")

    private fun serveur() = ServeurSimule(debut).apply {
        creerObjet("utilisateur", sacha, buildJsonObject { put("nom_affiche", "Sacha") })
        creerObjet("setlist", s1, buildJsonObject { put("titre", "Concert de printemps"); put("lieu", "Salle des fêtes") })
    }

    private fun changementLieu(id: String, lieu: String, base: Long, ageMs: Long) = buildJsonObject {
        put("type", "setlist"); put("uuid", s1); put("id_changement", id); put("supprime", false)
        put("base_revision", base); put("modifie_le", JsonNull); put("age_ms", ageMs)
        put("donnees", buildJsonObject { put("lieu", lieu) })
        put("base", buildJsonObject { put("lieu", "Salle des fêtes") })
    }

    private fun titres(serveur: ServeurSimule) =
        serveur.objets.values.filter { it.type == "setlist" }.map { (it.donnees["titre"] as JsonPrimitive).content }

    @Test
    fun `la version de Claude qui perd est gardee au nom de Claude`() {
        val serveur = serveur()
        val base = serveur.compteur
        // Claude écrit la setlist (comme setlists.enregistrer_setlist, via « claude », sans appareil).
        serveur.appliquer(listOf(changementLieu("1d000000-0000-4000-8000-000000000001", "Salle de Claude", base, 0)), sacha, null, "claude", null)
        serveur.maintenant = debut.plusSeconds(600)
        // La tablette, partie de la version d'avant, change le lieu après Claude : elle gagne.
        val resultat = serveur.appliquer(
            listOf(changementLieu("1d000000-0000-4000-8000-000000000002", "Salle de la tablette", base, 60_000)),
            sacha, "Tablette de Sacha", "tablette", null,
        ).single()
        val message = (resultat["message"] as JsonPrimitive).content
        assertTrue(message, message.contains("(version de Claude)"))
        assertEquals(listOf("Concert de printemps", "Concert de printemps (version de Claude)"), titres(serveur).sorted())
        assertEquals("Salle de la tablette", (serveur.objets.getValue(s1).donnees["lieu"] as JsonPrimitive).content)
    }

    @Test
    fun `la trace du changement en cours ne fait pas de la tablette l auteur de la version perdante`() {
        val serveur = serveur()
        val base = serveur.compteur
        serveur.appliquer(listOf(changementLieu("1d000000-0000-4000-8000-000000000003", "Salle A", base, 0)), sacha, "Liseuse de Camille", "tablette", null)
        serveur.maintenant = debut.plusSeconds(600)
        serveur.appliquer(listOf(changementLieu("1d000000-0000-4000-8000-000000000004", "Salle B", base, 60_000)), sacha, "Tablette de Sacha", "tablette", null)
        assertEquals(listOf("Concert de printemps", "Concert de printemps (version de Liseuse de Camille)"), titres(serveur).sorted())
        assertTrue(serveur.historique.none { it.action == "conflit" && it.details.contains("\"copie\": null") })
    }
}
