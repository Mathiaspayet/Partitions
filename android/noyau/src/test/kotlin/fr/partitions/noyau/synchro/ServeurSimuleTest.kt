package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.regles.Identifiants
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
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

    // --- Morceaux archivés (§4.1) et droits (§6.3), de bout en bout avec deux tablettes du même compte ---

    private val harmonie = "e0000000-0000-4000-8000-000000000001"
    private val morceau = "0e000000-0000-4000-8000-000000000001"
    private val archive = Identifiants.morceauArchive(sacha, harmonie, morceau)

    private class Api(val serveur: ServeurSimule, val profil: String, val nom: String) : ApiSynchro {
        override fun moi() = ReponseMoi(serveur = EtatServeur(version = "1", revision = serveur.compteur, epoque = serveur.epoque))
        override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage = serveur.tirer(depuis, limite, complet)
        override fun modifierMoi(requete: RequeteMoi) = moi()
        override fun envoyer(requete: RequeteEnvoi) = ReponseEnvoi(
            serveur.appliquer(
                requete.changements.map { JsonApi.encodeToJsonElement(fr.partitions.noyau.modeles.Changement.serializer(), it) as JsonObject },
                profil, nom, "tablette", requete.horlogeEnvoi, requete.restitution == true,
            ).map { JsonApi.decodeFromJsonElement(ResultatChangement.serializer(), it) },
        )
    }

    private inner class Tablette(serveur: ServeurSimule, nom: String) {
        val depot = DepotMemoire().apply { ecrireEtat(etat().copy(utilisateur = sacha, epoque = serveur.epoque)) }
        val moteur = MoteurSynchro(
            depot, Api(serveur, sacha, nom),
            object : Horloges {
                override fun maintenant() = serveur.maintenant
                override fun ecouleMs() = serveur.maintenant.toEpochMilli()
                override fun boot(): Long? = 1
            },
            verrou = Mutex(),
        )

        /** Comme EcrituresLocales.definirArchive : une ligne au même uuid, supprimée quand on remet en cours. */
        fun archiver(oui: Boolean) {
            if (!oui) {
                moteur.supprimer(archive)
            } else if (depot.ligne(archive) == null) {
                moteur.creer(TypesObjet.MORCEAU_ARCHIVE, archive, buildJsonObject { put("utilisateur", sacha); put("ensemble", harmonie); put("oeuvre", morceau) })
            } else {
                depot.ligne(archive)!!.let { l -> depot.ecrire(l.copy(supprime = false)); moteur.modifier(archive, JsonObject(emptyMap())) }
            }
        }

        fun archive() = depot.ligne(archive)?.supprime == false
        fun synchroniser() = assertEquals(IssueSynchro.TERMINEE, moteur.synchroniser().issue)
    }

    private fun bibliotheque() = serveur().apply {
        creerObjet("ensemble", harmonie, buildJsonObject { put("nom", "Harmonie de démonstration") })
        creerObjet("oeuvre", morceau, buildJsonObject { put("titre", "Africa") })
        for (i in 1..3) {
            creerObjet("partie", "9a000000-0000-4000-8000-00000000000$i", buildJsonObject { put("oeuvre", morceau) })
        }
    }

    @Test
    fun `archiver hors ligne sur deux tablettes ne fait qu'une ligne, et remettre en cours l'emporte`() {
        val serveur = bibliotheque()
        val a = Tablette(serveur, "Tablette de Sacha")
        val b = Tablette(serveur, "Téléphone de Sacha")
        a.synchroniser(); b.synchroniser()
        a.archiver(true); b.archiver(true) // chacune hors ligne
        a.synchroniser(); b.synchroniser(); a.synchroniser()
        assertTrue(a.archive() && b.archive())
        assertEquals(1, serveur.objets.values.count { it.type == "morceau_archive" })
        assertTrue("jamais un conflit", serveur.historique.none { it.action == "conflit" })
        // Remis en cours sur l'une ; l'autre le retire de ses archives au tirage suivant.
        serveur.maintenant = debut.plusSeconds(60)
        b.archiver(false)
        assertFalse(b.archive())
        b.synchroniser(); a.synchroniser()
        assertNull(a.depot.ligne(archive))
        // Puis archivé de nouveau : la même ligne revient.
        serveur.maintenant = debut.plusSeconds(120)
        a.archiver(true)
        a.synchroniser(); b.synchroniser()
        assertTrue(a.archive() && b.archive())
        assertEquals(1, serveur.objets.values.count { it.type == "morceau_archive" })
        assertTrue(a.depot.rejets().isEmpty() && b.depot.rejets().isEmpty())
    }

    @Test
    fun `morceau mis a la corbeille puis restaure, son archivage le suit`() {
        val serveur = bibliotheque()
        val a = Tablette(serveur, "Tablette de Sacha")
        a.archiver(true)
        a.synchroniser()
        serveur.mettreALaCorbeille(morceau, sacha)
        a.synchroniser()
        assertNull(a.depot.ligne(archive))
        serveur.restaurer(morceau, sacha)
        a.synchroniser()
        assertTrue(a.archive())
    }

    @Test
    fun `une formation fermee a la personne part de la tablette, avec ou sans le motif`() {
        for (publie in listOf(true, false)) {
            val serveur = bibliotheque().apply { publieMotif = publie }
            val a = Tablette(serveur, "Tablette de Sacha")
            a.archiver(true)
            a.synchroniser()
            val parties = serveur.objets.values.filter { it.type == "partie" }.map { it.uuid }
            serveur.fermer(parties + morceau + harmonie)
            a.synchroniser()
            if (!publie) {
                // Un NAS qui ne dit pas pourquoi : le garde-fou attend la personne, rien n'est retiré avant.
                assertTrue(a.depot.etat().gardeFou)
                assertEquals(3, a.depot.lignes().count { it.type == TypesObjet.PARTIE })
                a.moteur.confirmerRetrait()
            }
            assertFalse(a.depot.etat().gardeFou)
            assertNull(a.depot.ligne(morceau))
            assertEquals(0, a.depot.lignes().count { it.type == TypesObjet.PARTIE })
            assertTrue("son archivage reste, il revient avec le droit", a.archive())
            a.synchroniser()
            assertEquals(serveur.compteur, a.depot.etat().curseur)
        }
    }
}
