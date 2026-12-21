package fr.partitions.lecteur.donnees

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.CANON
import fr.partitions.lecteur.essai.DonneesEssai.GROUPE_POP
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.time.LocalDate

/** Les lectures de l'interface sur les données d'essai partagées (DonneesEssai). */
@RunWith(AndroidJUnit4::class)
class LectureBibliothequeTest {
    private lateinit var essai: ConteneurEssai
    private val lecture get() = essai.conteneur.bibliotheque

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    @Test
    fun `oeuvres triees, ma partie resolue par le noyau, disponibilite hors ligne`() = runBlocking {
        val oeuvres = lecture.oeuvres().first()
        assertEquals(12, oeuvres.size)
        // Tri sans les articles : « Le Beau Danube bleu » se range à B.
        assertEquals(listOf("Amazing Grace", "Le Beau Danube bleu", "Canon en ré"), oeuvres.take(3).map { it.titre })
        val radetzky = oeuvres.single { it.uuid == RADETZKY }
        assertEquals(MaPartie.Partie(RADETZKY_CLARINETTE), radetzky.maPartie)
        assertTrue(radetzky.disponible)
        assertTrue(radetzky.favori)
        assertEquals(setOf(DonneesEssai.HARMONIE), radetzky.formations)
        val saints = oeuvres.single { it.titre.startsWith("When the Saints") }
        assertFalse("PDF pas encore téléchargé", saints.disponible)
        // Sans formation : la partie de piano ; dans le groupe pop, le choix « tacet » de Camille.
        assertEquals(MaPartie.Partie(uuid("partie:canon:piano")), oeuvres.single { it.uuid == CANON }.maPartie)
        val pop = lecture.oeuvres(GROUPE_POP).first()
        assertEquals(3, pop.size)
        assertEquals(MaPartie.Tacet, pop.single { it.uuid == CANON }.maPartie)
        assertTrue(pop.single { it.uuid == CANON }.disponible)
    }

    @Test
    fun `fiche d'oeuvre et partie prete a lire`() = runBlocking {
        val fiche = lecture.ficheOeuvre(RADETZKY).first()!!
        assertEquals("Johann Strauss père", fiche.donnees.compositeur)
        assertEquals(listOf("Clarinette en Si♭ 1", "Trompette en Si♭ 2", "Conducteur"), fiche.parties.map { it.libelle })
        assertTrue(fiche.parties.all { it.presente })
        val partie = lecture.partie(RADETZKY_CLARINETTE).first()!!
        assertEquals("Marche de Radetzky", partie.titreOeuvre)
        assertEquals(3, partie.donnees.pages.size)
        assertTrue(partie.fichier!!.isFile)
        assertNull(lecture.ficheOeuvre("inconnue").first())
        assertNull(lecture.partie(uuid("partie:saints:saxophone-alto")).first()!!.fichier)
    }

    @Test
    fun `setlists par date, et celle du jour resolue element par element`() = runBlocking {
        val setlists = lecture.setlists().first()
        assertEquals(listOf("Concert de printemps", "Concert de Noël", "Répétition du jeudi", "Fête de la musique"), setlists.map { it.titre })
        val concert = lecture.setlist(DonneesEssai.CONCERT_DU_JOUR).first()!!
        assertEquals(LocalDate.of(2026, 12, 21), concert.resume.date)
        assertEquals(4, concert.resume.nbMorceaux)
        assertEquals(listOf("oeuvre", "oeuvre", "pause", "oeuvre", "texte", "oeuvre", "fichier"), concert.elements.map { it.type })
        assertTrue(concert.elements.first().enchainer)
        assertEquals(MaPartie.Partie(RADETZKY_CLARINETTE), concert.elements.first().oeuvre!!.maPartie)
        assertEquals(DonneesEssai.RECUE, concert.elements.last().import)
    }

    @Test
    fun `annotations, favoris, positions, recues et recents`() = runBlocking {
        val annotations = lecture.annotations(RADETZKY_CLARINETTE).first()
        assertEquals(4, annotations.size)
        assertEquals(1, annotations.count { it.enAttente })
        assertEquals("Plus léger", annotations.single { it.type == "texte" && !it.enAttente }.dessin["texte"].toString().trim('"'))
        assertEquals(setOf(RADETZKY, uuid("oeuvre:maple-leaf")), lecture.favoris().first())
        assertEquals(mapOf(RADETZKY_CLARINETTE to 1), lecture.positions().first())
        assertEquals(listOf("Valse en la mineur.pdf"), lecture.recues().first().map { it.nom })
        assertEquals(RADETZKY_CLARINETTE, lecture.recentes().first().first().partie)
        assertEquals(CAMILLE, lecture.moi().first())
        assertEquals(listOf("Camille", "Sacha"), lecture.profils().first().map { it.nomAffiche })
        assertEquals(3, lecture.formations().first().size)
    }

    @Test
    fun `une ecriture locale se voit aussitot dans les Flow`() = runBlocking {
        val ecritures = essai.conteneur.ecritures
        ecritures.creerAnnotation(RADETZKY_CLARINETTE, 1, "texte", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Forte") })
        assertEquals(5, lecture.annotations(RADETZKY_CLARINETTE).first().size)
        ecritures.definirFavori(RADETZKY, false)
        assertFalse(RADETZKY in lecture.favoris().first())
        assertFalse(lecture.oeuvres().first().single { it.uuid == RADETZKY }.favori)
        ecritures.choisirPartie(RADETZKY, null, DonneesEssai.RADETZKY_TROMPETTE)
        assertEquals(MaPartie.Partie(DonneesEssai.RADETZKY_TROMPETTE), lecture.ficheOeuvre(RADETZKY).first()!!.resume.maPartie)
        assertNotNull(essai.conteneur.depot.lignesEnAttente().firstOrNull { it.type == "choix_partie" })
    }
}
