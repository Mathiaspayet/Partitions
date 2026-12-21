package fr.partitions.noyau.tournepage

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.assertProche
import fr.partitions.noyau.double
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.int
import fr.partitions.noyau.liste
import fr.partitions.noyau.long
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.LectureContrats
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import fr.partitions.noyau.bool
import fr.partitions.noyau.estNul
import fr.partitions.noyau.versJson
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * Rejoue contrats/minutage.json (T5) et contrats/gestes_tete.json (T4), architecture §12.7 : mêmes
 * cas que bibliotheque/tests/test_navigation_tourne_page.py.
 */
class TournePageContratTest {
    private val minutage = Contrats.lire("minutage.json")
    private val tolerance = minutage["tolerance"].double!!

    private fun cas(section: String) = minutage[section].liste().map { it.obj }.also { assertTrue(section, it.size >= 5) }

    private fun evenement(o: JsonObject) =
        TourneMinute.Evenement(o["t"].long!!, o["type"].str!!, o["premiere"].int ?: 0, o["derniere"].int ?: 0)

    @Test
    fun apprentissage() {
        val codes = mutableSetOf<String>()
        for (c in cas("apprentissage")) {
            val nom = c["nom"].str!!
            val entree = c["entree"].obj
            val positions = entree["positions"].liste().map { it.int!! }
            val evenements = entree["evenements"].liste().map { evenement(it.obj) }
            val attendu = c["attendu"].obj
            if ("erreur" in attendu) {
                try {
                    TourneMinute.apprendre(positions, evenements)
                    fail("$nom : erreur attendue")
                } catch (e: TourneMinute.ErreurMinutage) {
                    assertEquals(nom, attendu["erreur"].str, e.code)
                    assertTrue(nom, !e.message.isNullOrBlank())
                    codes.add(e.code)
                }
            } else {
                val appris = TourneMinute.apprendre(positions, evenements)
                assertEquals(nom, positions, appris.positions)
                assertEquals(nom, attendu["durees_ms"].liste().map { it.long!! }, appris.dureesMs)
                // Rien ne se perd : la somme des durées est la durée du filage.
                assertEquals(nom, evenements.last().t - evenements.first().t, appris.dureesMs.sum())
                assertTrue(nom, TourneMinute.valide(appris, positions))
            }
        }
        assertEquals(setOf("sequence", "debut", "horloge", "retour_en_arriere", "saut", "incomplet", "interrompu"), codes)
    }

    @Test
    fun validite() {
        for (c in cas("validite")) {
            val entree = c["entree"].obj
            val positions = entree["positions"].liste().map { it.int!! }
            assertEquals(c["nom"].str, c["attendu"].bool, TourneMinute.valide(TourneMinute.lire(entree["minutage"]), positions))
        }
    }

    private fun minutageDe(entree: JsonObject): Minutage? = TourneMinute.lire(entree["minutage"])

    @Test
    fun delai() {
        for (c in cas("delai")) {
            val entree = c["entree"].obj
            val etat = EtatLecture(entree["etat"].obj["position"].int!!, entree["etat"].obj["demi"].bool!!, 0.0)
            val obtenu = TourneMinute.delai(
                minutageDe(entree), LectureContrats.contexte(entree), etat, entree["vitesse"].double!!,
                entree["fraction_coupure"].double ?: 0.5,
            )
            assertProche(c["nom"].str!!, c["attendu"], versJson(obtenu), tolerance)
        }
    }

    @Test
    fun fractionCoupure() {
        for (c in cas("fraction_coupure")) {
            val entree = c["entree"].obj
            val b = entree["boite_lecture"].liste().map { it.double!! }
            val obtenu = TourneMinute.fractionCoupure(Boite(b[0], b[1], b[2], b[3]), entree["coupure"].double!!)
            assertProche(c["nom"].str!!, c["attendu"], versJson(obtenu), tolerance)
        }
    }

    @Test
    fun barre() {
        for (c in cas("barre")) {
            val entree = c["entree"].obj
            val obtenu = TourneMinute.barre(entree["ecoule"].double!!, entree["delai"].double, entree["profil"].str!!)
            assertProche(c["nom"].str!!, c["attendu"], versJson(obtenu), tolerance)
        }
    }

    @Test
    fun simulation() {
        for (c in cas("simulation")) {
            val entree = c["entree"].obj
            val contexte = LectureContrats.contexte(entree)
            val pressions = entree["evenements"].liste().map {
                TourneMinute.Pression(it.obj["t"].double!!, LectureContrats.commande(kotlinx.serialization.json.buildJsonObject {
                    put("type", it.obj["commande"]!!)
                }))
            }
            val fractions = if (entree["fractions_coupure"].estNul) emptyList() else entree["fractions_coupure"].liste().map { it.double }
            val obtenu = TourneMinute.simuler(
                minutageDe(entree), contexte, Navigation.allerA(contexte, entree["depart"].obj["position"].int!!),
                pressions, entree["jusqu_a"].double!!, entree["vitesse"].double!!, fractions,
            ).map { mapOf("t" to it.t, "origine" to it.origine, "position" to it.position, "demi" to it.demi) }
            assertProche(c["nom"].str!!, c["attendu"], versJson(obtenu), tolerance)
        }
    }

    @Test
    fun `minutage mal forme ignore sans erreur`() {
        assertEquals(null, TourneMinute.lire(null))
        assertEquals(null, TourneMinute.lire(kotlinx.serialization.json.JsonPrimitive("x")))
        assertNotNull(TourneMinute.lire(Contrats.json.parseToJsonElement("""{"positions":[0],"durees_ms":[5]}""")))
        assertEquals(null, TourneMinute.lire(Contrats.json.parseToJsonElement("""{"positions":[0],"durees_ms":[5.5]}""")))
        assertEquals(null, TourneMinute.lire(Contrats.json.parseToJsonElement("""{"positions":[0],"durees_ms":[true]}""")))
    }

    // --- Geste de la tête ------------------------------------------------------------------------

    @Test
    fun `gestes de la tete`() {
        val contrat = Contrats.lire("gestes_tete.json")
        val tous = contrat["cas"].liste()
        assertTrue(tous.size >= 15)
        for (c in tous) {
            val detecteur = DetecteurGesteTete()
            val gestes = mutableListOf<Map<String, Any?>>()
            for (e in c.obj["entree"].liste()) {
                val t = e.liste()[0].long!!
                val geste = detecteur.echantillon(t, e.liste()[1].double)
                if (geste != null) gestes.add(mapOf("t" to t, "geste" to geste))
            }
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(gestes))
        }
    }

    @Test
    fun `seuils du geste conformes a l'architecture`() {
        assertEquals(25.0, DetecteurGesteTete.SEUIL_TOURNE, 0.0)
        assertEquals(10.0, DetecteurGesteTete.SEUIL_RETOUR, 0.0)
        assertEquals(150L, DetecteurGesteTete.MAINTIEN_MIN_MS)
        assertEquals(1000L, DetecteurGesteTete.PAUSE_MS)
        assertEquals(500L, DetecteurGesteTete.ABSENCE_MAX_MS)
    }
}
