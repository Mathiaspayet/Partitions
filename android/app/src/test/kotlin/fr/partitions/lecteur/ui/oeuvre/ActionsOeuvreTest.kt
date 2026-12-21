package fr.partitions.lecteur.ui.oeuvre

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.CANON
import fr.partitions.lecteur.essai.DonneesEssai.GROUPE_POP
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_TROMPETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.noyau.regles.Identifiants
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** Les choix de la fiche d'œuvre : « toujours celle-ci », tacet et retour, ordre des parties. */
@RunWith(AndroidJUnit4::class)
class ActionsOeuvreTest {
    private lateinit var essai: ConteneurEssai
    private lateinit var actions: ActionsOeuvre
    private val lecture get() = essai.conteneur.bibliotheque

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
        actions = ActionsOeuvre(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun maPartie(oeuvre: String, ensemble: String?) = runBlocking { lecture.ficheOeuvre(oeuvre, ensemble).first()!!.resume.maPartie }

    @Test
    fun `toujours celle-ci, puis je ne joue pas, puis je joue`() = runBlocking {
        assertEquals(MaPartie.Partie(RADETZKY_CLARINETTE), maPartie(RADETZKY, HARMONIE))
        actions.choisir(RADETZKY, HARMONIE, RADETZKY_TROMPETTE)
        assertEquals(MaPartie.Partie(RADETZKY_TROMPETTE), maPartie(RADETZKY, HARMONIE))
        val choix = essai.conteneur.depot.ligne(Identifiants.choixPartie(CAMILLE, RADETZKY, HARMONIE))!!
        assertTrue("écrit hors ligne, à envoyer au NAS", choix.enAttente)

        actions.tacet(RADETZKY, HARMONIE)
        assertEquals(MaPartie.Tacet, maPartie(RADETZKY, HARMONIE))
        assertEquals(1, actions.annulerTacet(RADETZKY, HARMONIE))
        assertEquals("retour à la partie de mon pupitre", MaPartie.Partie(RADETZKY_CLARINETTE), maPartie(RADETZKY, HARMONIE))
        assertEquals("rien à retirer", 0, actions.annulerTacet(RADETZKY, HARMONIE))
    }

    @Test
    fun `je joue le canon au groupe pop`() = runBlocking {
        assertEquals(MaPartie.Tacet, maPartie(CANON, GROUPE_POP))
        assertEquals(1, actions.annulerTacet(CANON, GROUPE_POP))
        assertEquals(MaPartie.Partie(uuid("partie:canon:piano")), maPartie(CANON, GROUPE_POP))
    }

    @Test
    fun `un choix de partie precise n'est pas retire par je joue`() = runBlocking {
        actions.choisir(RADETZKY, null, RADETZKY_TROMPETTE)
        assertEquals(0, actions.annulerTacet(RADETZKY, null))
        assertEquals(MaPartie.Partie(RADETZKY_TROMPETTE), maPartie(RADETZKY, null))
    }

    @Test
    fun `ma partie d'abord dans la liste des parties`() = runBlocking {
        actions.choisir(RADETZKY, HARMONIE, RADETZKY_TROMPETTE)
        val fiche = lecture.ficheOeuvre(RADETZKY, HARMONIE).first()!!
        val ordre = partiesOrdonnees(fiche).map { it.libelle }
        assertEquals(listOf("Trompette en Si♭ 2", "Clarinette en Si♭ 1", "Conducteur"), ordre)
    }
}
