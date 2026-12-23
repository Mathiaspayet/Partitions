package fr.partitions.lecteur.ui.bibliotheque

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.GROUPE_POP
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant
import java.time.LocalDate
import java.util.TimeZone

/** Les lectures propres à l'accueil (formations, pupitres, récents, setlists à venir), sur DonneesEssai. */
@RunWith(AndroidJUnit4::class)
class SourceBibliothequeTest {
    private lateinit var essai: ConteneurEssai
    private lateinit var source: SourceBibliotheque
    private val fuseau = TimeZone.getDefault()

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
        source = SourceBibliotheque(essai.conteneur)
    }

    @After
    fun fermer() {
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    @Test
    fun `mes formations d'abord, chacune avec son nombre d'oeuvres et mon pupitre`() = runBlocking {
        val formations = source.formations().first()
        assertEquals(listOf("Big band du jeudi", "Groupe pop", "Harmonie de démonstration"), formations.map { it.formation.nom })
        assertTrue(formations.all { it.mienne })
        assertEquals(mapOf(HARMONIE to 6, BIG_BAND to 3, GROUPE_POP to 3), formations.associate { it.formation.uuid to it.nbOeuvres })
        val pupitres = source.mesPupitres().first()
        assertEquals(3, pupitres.size)
        assertEquals("Clarinette en Si♭ 1", pupitres.single { it.ensemble == HARMONIE }.libelle)
        assertEquals("Saxophone alto en Mi♭ 1", pupitres.single { it.ensemble == BIG_BAND }.libelle)
    }

    @Test
    fun `une formation compte a part ce que j'ai archive`() = runBlocking {
        EssaiBibliotheque.saxophones(essai.conteneur)
        val f = source.formations().first().single { it.formation.uuid == EssaiBibliotheque.HARMONIE_SAX }
        assertEquals(listOf(9, 6, 3), listOf(f.nbOeuvres, f.nbEnCours, f.nbArchives))
    }

    @Test
    fun `parties presentes ou pas sur la tablette`() = runBlocking {
        val parties = source.parties().first()
        assertTrue(parties.getValue(RADETZKY_CLARINETTE).presente)
        assertEquals("Clarinette en Si♭ 1", parties.getValue(RADETZKY_CLARINETTE).libelle)
        assertFalse("PDF pas encore téléchargé", parties.getValue(uuid("partie:saints:saxophone-alto")).presente)
    }

    @Test
    fun `recents, recues et setlists a venir`() = runBlocking {
        val recentes = source.recentes().first()
        assertEquals(listOf("Marche de Radetzky", "Maple Leaf Rag"), recentes.map { it.titreOeuvre })
        assertEquals(Instant.parse("2026-12-21T17:40:00Z"), recentes.first().derniere)
        assertEquals(listOf("Valse en la mineur.pdf"), source.recues().first().map { it.nom })
        assertEquals(LocalDate.of(2026, 12, 21), source.aujourdHui())
        // La setlist passée (printemps) n'est pas « à venir » ; celle du jour l'est.
        assertEquals(
            listOf("Concert de Noël", "Répétition du jeudi", "Fête de la musique"),
            source.setlistsAVenir().first().map { it.titre },
        )
    }

    @Test
    fun `etat de plusieurs setlists d'un coup`() = runBlocking {
        val repetition = uuid("setlist:repetition-jeudi")
        val etats = source.etatsSetlists(listOf(CONCERT_DU_JOUR, repetition)).first()
        assertTrue(etats.getValue(CONCERT_DU_JOUR).prete)
        assertEquals(1, etats.getValue(repetition).problemes)
        assertEquals(emptyMap<String, Any>(), source.etatsSetlists(emptyList()).first())
    }

    @Test
    fun `une tablette vide ne casse rien`() = runBlocking {
        val vide = ConteneurEssai.creer()
        try {
            val s = SourceBibliotheque(vide.conteneur)
            assertEquals(emptyList<Any>(), s.formations().first())
            assertEquals(emptyList<Any>(), s.mesPupitres().first())
            assertEquals(emptyList<Any>(), s.recentes().first())
            assertEquals(emptyList<Any>(), s.setlistsAVenir().first())
            assertEquals(null, s.etatSetlist("inconnue").first())
        } finally {
            vide.fermer()
        }
    }
}
