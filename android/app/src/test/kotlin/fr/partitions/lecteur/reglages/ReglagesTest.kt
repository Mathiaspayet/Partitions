package fr.partitions.lecteur.reglages

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ReglagesTest {
    private val essais = ArrayList<ConteneurEssai>()

    private fun reglages(profil: ProfilEcran = ProfilEcran.CLASSIQUE) = ConteneurEssai.creer(profil).also { essais.add(it) }.conteneur.reglages

    @After
    fun fermer() = essais.forEach { it.fermer() }

    @Test
    fun `valeurs par defaut, avec le profil presente pour l'appareil`() = runBlocking {
        val r = reglages(ProfilEcran.EINK).actuels()
        assertEquals(ProfilEcran.EINK, r.profilEcran)
        assertFalse(r.profilEcranChoisi)
        assertEquals(Apparence.APPAREIL, r.apparence)
        assertEquals(ThemeLecture.ORIGINAL, r.themeLecture)
        assertEquals(5, r.nettoyageEinkPages)
        assertEquals(Perimetres.MES_PARTIES, r.perimetre)
        assertFalse(r.premierLancementTermine)
        assertNull(r.filtreNePasDeranger)
    }

    @Test
    fun `chaque reglage est garde, la pedale comprise`() = runBlocking {
        val reglages = reglages()
        val voulu = ReglagesAppareil(
            profilEcran = ProfilEcran.EINK, profilEcranChoisi = true, apparence = Apparence.SOMBRE, themeLecture = ThemeLecture.SEPIA,
            modePage = ModePage(ModePage.DEUX_PAGES, 2),
            pedale = ReglagesPedale(mapOf(92 to ActionPedale.PRECEDENTE, 93 to ActionPedale.SUIVANTE), antiRebondMs = 250, volume = true, appareil = "PageFlip"),
            zones = ZonesTactiles(actives = false, largeurPourcent = 25, balayage = false), pedaleSeulementEnScene = true,
            gesteTete = true, tourneMinute = true, vitesseMinutePourcent = 120, styletSeulement = true, nettoyageEinkPages = 0,
            modeScene = true, filtreNePasDeranger = 1, nePasDerangerEnScene = false, epinglageEnScene = true,
            perimetre = Perimetres.TOUT, inclureAutreCompte = false, annotationsAutreCompte = true,
            appareilUuid = "a1", appareilNom = "Liseuse de Camille", premierLancementTermine = true,
        )
        reglages.modifier { voulu }
        assertEquals(voulu, reglages.actuels())
        assertEquals(voulu, reglages.flux.first())
        // Revenir à « null » efface bien la valeur gardée.
        reglages.modifier { it.copy(filtreNePasDeranger = null, appareilUuid = null) }
        assertNull(reglages.actuels().filtreNePasDeranger)
        assertNull(reglages.actuels().appareilUuid)
    }

    @Test
    fun `les valeurs hors bornes sont ramenees dans les bornes`() = runBlocking {
        val reglages = reglages()
        reglages.modifier { it.copy(vitesseMinutePourcent = 500, zones = ZonesTactiles(largeurPourcent = 90), modePage = ModePage(ModePage.UNE_PAGE, 7)) }
        val r = reglages.actuels()
        assertEquals(200, r.vitesseMinutePourcent)
        assertEquals(50, r.zones.largeurPourcent)
        assertEquals(2, r.modePage.avance)
    }

    @Test
    fun `reglages propres a un module, toujours prefixes`() = runBlocking {
        val reglages = reglages()
        assertEquals("rien", reglages.fluxModule("tournepage.essai", "rien").first())
        reglages.ecrireModule("tournepage.essai", "appris")
        assertEquals("appris", reglages.fluxModule("tournepage.essai", "rien").first())
        reglages.ecrireModule("tournepage.essai", null)
        assertEquals("rien", reglages.fluxModule("tournepage.essai", "rien").first())
        try {
            reglages.ecrireModule("sansprefixe", "x")
            fail("une clé sans préfixe de module est refusée")
        } catch (e: IllegalArgumentException) {
            assertEquals("Clé de réglage de module sans préfixe : sansprefixe", e.message)
        }
    }
}
