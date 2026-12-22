package fr.partitions.lecteur.tournepage

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.tournepage.TourneMinute
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import java.util.concurrent.CopyOnWriteArrayList

/** Le filage et la lecture minutée (T5) : règles pures, puis dans un « lecteur » d'essai, horloge simulée. */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class TourneMinuteTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer()
    private val conteneur get() = essai.conteneur
    private val partie = DonneesEssai.RADETZKY_CLARINETTE
    private val contexte = ContextePartie(listOf(0, 1, 2), ModePage())

    @After
    fun fermer() = essai.fermer()

    // ---------------------------------------------------------------------------------------------
    // Règles pures
    // ---------------------------------------------------------------------------------------------

    @Test
    fun `un filage complet donne une duree par page`() {
        val f = Filage(listOf(0, 1, 2))
        f.commencer(0, EcranAffiche(0, 0))
        f.ecran(10_000, EcranAffiche(1, 1))
        f.ecran(12_000, EcranAffiche(1, 1)) // le même écran (pression au bout) : ignoré
        f.ecran(25_000, EcranAffiche(2, 2))
        assertEquals(Minutage(listOf(0, 1, 2), listOf(10_000L, 15_000L, 5_000L)), f.terminer(30_000))
    }

    @Test
    fun `un filage interrompu ou incomplet est refuse avec un message clair`() {
        val f = Filage(listOf(0, 1, 2))
        f.commencer(0, EcranAffiche(0, 0))
        f.ecran(10_000, EcranAffiche(1, 1))
        val interrompu = f.interrompre(11_000)
        assertEquals("interrompu", interrompu.code)
        assertEquals("Le filage a été interrompu : recommencez-le sans arrêt.", interrompu.message)
        try {
            f.terminer(12_000)
            fail("un filage arrêté avant la dernière page ne vaut rien")
        } catch (e: TourneMinute.ErreurMinutage) {
            assertEquals("incomplet", e.code)
        }
    }

    @Test
    fun `l'ecran affiche couvre deux pages en mode deux pages`() {
        val deux = ContextePartie(listOf(0, 1, 2, 3), ModePage(ModePage.DEUX_PAGES, 2))
        assertEquals(EcranAffiche(0, 1), ecranAffiche(deux, Navigation.etatDebut(deux)))
        assertEquals(EcranAffiche(2, 2), ecranAffiche(contexte, EtatLecture(2)))
    }

    @Test
    fun `deroulement, armee, en marche, pression a la main, pause, barre`() {
        var d = DeroulementMinute()
        assertEquals(EtatMinute.ARMEE, d.etat)
        d = d.ecran(1_000, 5_000.0)
        assertNull("armée : elle attend un premier tourne-page", d.echeance())
        assertNull(d.barre(2_000, eink = false))
        d = d.pression(2_000)
        assertEquals(EtatMinute.EN_MARCHE, d.etat)
        assertEquals(7_000L, d.echeance())
        d = d.pression(4_000) // une pression à la main relance le délai d'ici
        assertEquals(9_000L, d.echeance())
        assertEquals(0.5, d.barre(6_500, eink = false)!!, 1e-9)
        assertEquals(0.4, d.barre(6_400, eink = true)!!, 1e-9) // 10 crans : 0,48 → 0,4
        d = d.pause()
        assertNull(d.echeance())
        d = d.demarrer(10_000)
        assertEquals(15_000L, d.echeance())
        assertNull(d.ecran(11_000, null).echeance()) // dernier écran : plus de délai
        assertEquals(15_334L, d.copy(delai = 5_333.4).echeance())
    }

    // ---------------------------------------------------------------------------------------------
    // Dans un lecteur d'essai
    // ---------------------------------------------------------------------------------------------

    private data class Recue(val t: Long, val commande: CommandeLecture)

    private val recues = CopyOnWriteArrayList<Recue>()

    /** Un lecteur minimal : il écoute le bus, tourne les pages selon le noyau et note l'heure de chaque commande. */
    @Composable
    private fun LecteurEssai(horloge: () -> Long) {
        var etat by remember { mutableStateOf(Navigation.etatDebut(contexte)) }
        LaunchedEffect(Unit) {
            conteneur.bus.commandes.collect { c ->
                recues += Recue(horloge(), c)
                val commande = when (c.action) {
                    ActionLecture.SUIVANTE -> Commande.Suivante
                    ActionLecture.PRECEDENTE -> Commande.Precedente
                    else -> null
                }
                if (commande != null) etat = Navigation.appliquer(contexte, etat, commande).etat
            }
        }
        Box(Modifier.fillMaxSize()) {
            Text("Écran ${etat.position}", Modifier.align(Alignment.Center))
            TourneMinuteLecteur(partie, contexte, etat, Modifier.align(Alignment.BottomEnd), horloge = horloge)
        }
    }

    private fun preparer(vitesse: Int = 100) {
        DonneesEssai.remplir(conteneur)
        runBlocking {
            conteneur.reglages.modifier { it.copy(tourneMinute = true, vitesseMinutePourcent = vitesse) }
            withTimeout(5_000) { conteneur.reglagesActuels.first { it.tourneMinute && it.vitesseMinutePourcent == vitesse } }
        }
    }

    private fun afficher(horloge: () -> Long) {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions { LecteurEssai(horloge) }
            }
        }
        compose.waitForIdle()
    }

    private fun pedale(action: ActionLecture = ActionLecture.SUIVANTE) {
        assertTrue("le lecteur d'essai écoute", conteneur.bus.emettre(CommandeLecture(action, SourceCommande.PEDALE)))
        compose.waitForIdle()
    }

    @Test
    fun `filage en repetition puis enregistrement dans Lecture minutage`() {
        preparer()
        var maintenant = 0L
        afficher { maintenant }
        // Pas encore de minutage : seulement « Filage », depuis la première page.
        compose.onNodeWithTag("minute-marche").assertDoesNotExist()
        compose.onNodeWithTag("filage-lancer").performClick()
        compose.onNodeWithTag("bandeau-filage").assertExists()
        compose.onNodeWithTag("filage-terminer").assertDoesNotExist()

        maintenant = 10_000
        pedale()
        compose.onNodeWithText("Écran 1").assertExists()
        maintenant = 25_000
        pedale()
        // Dernière page : on peut terminer (ou tourner encore la page).
        compose.onNodeWithTag("filage-terminer").assertExists()
        maintenant = 30_000
        pedale()

        val attendu = Minutage(listOf(0, 1, 2), listOf(10_000L, 15_000L, 5_000L))
        val lu = runBlocking { withTimeout(5_000) { fluxMinutage(conteneur, partie).first { it != null } } }
        assertEquals(attendu, lu)
        compose.waitForIdle()
        compose.onNodeWithTag("bandeau-filage").assertDoesNotExist()
        compose.onNodeWithText("Filage enregistré : la partition tournera seule à ce rythme.").assertExists()
        // Écrit par EcrituresLocales : l'objet Lecture part au NAS à la prochaine synchro.
        val ligne = conteneur.base.lectures().parUuid(fr.partitions.noyau.regles.Identifiants.lecture(DonneesEssai.CAMILLE, partie))
        assertTrue("la lecture est à envoyer", ligne!!.sync.versionLocale > ligne.sync.versionEnvoyee)
    }

    @Test
    fun `filage abandonne en revenant en arriere, rien n'est enregistre`() {
        preparer()
        var maintenant = 0L
        afficher { maintenant }
        compose.onNodeWithTag("filage-lancer").performClick()
        maintenant = 5_000
        pedale()
        maintenant = 6_000
        pedale(ActionLecture.PRECEDENTE)
        maintenant = 8_000
        pedale()
        maintenant = 9_000
        pedale()
        maintenant = 10_000
        pedale()
        compose.onNodeWithText("Le filage est revenu en arrière : recommencez-le sans arrêt.").assertExists()
        assertNull(runBlocking { fluxMinutage(conteneur, partie).first() })
    }

    @Test
    fun `entrer en scene pendant un filage - aucun message sur la partition, la raison va au journal`() {
        preparer()
        var maintenant = 0L
        afficher { maintenant }
        compose.onNodeWithTag("filage-lancer").performClick()
        compose.onNodeWithTag("bandeau-filage").assertExists()
        maintenant = 5_000
        pedale()
        // Le chef annonce le début : on entre en scène (bouton « Scène » ou proposition du concert).
        runBlocking { conteneur.scene.entrer() }
        compose.waitForIdle()
        compose.onNodeWithTag("bandeau-filage").assertDoesNotExist()
        // L7 : en scène, aucun message par-dessus la musique (ni pendant 8 s, ni après).
        compose.onAllNodesWithTag("message-minute", useUnmergedTree = true).assertCountEquals(0)
        compose.waitUntil(5_000) {
            conteneur.base.journal().aEnvoyer(100).any { it.message.contains("En scène, message retenu : Le filage a été interrompu") }
        }
        assertNull("rien n'est enregistré", runBlocking { fluxMinutage(conteneur, partie).first() })
    }

    @Test
    fun `hors scene, annuler un filage affiche toujours son message`() {
        preparer()
        afficher { 0L }
        compose.onNodeWithTag("filage-lancer").performClick()
        compose.onNodeWithText("Annuler").performClick()
        compose.onNodeWithTag("message-minute").assertExists()
        compose.onNodeWithText("Filage annulé : rien n'a été enregistré.").assertExists()
    }

    /** Attend (horloge réelle) que le minutage enregistré arrive jusqu'à l'écran. */
    private fun attendreBoutonMinute() {
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("minute-marche").fetchSemanticsNodes().isNotEmpty() }
    }

    @Test
    fun `rejeu minute au rythme du filage, comme le noyau le simule`() {
        preparer()
        val minutage = Minutage(listOf(0, 1, 2), listOf(4_000L, 6_000L, 5_000L))
        runBlocking { conteneur.ecritures.enregistrerLecture(partie, 0, minutage) }
        afficher { compose.mainClock.currentTime }
        attendreBoutonMinute()
        compose.onNodeWithTag("barre-minute").assertExists()

        compose.mainClock.autoAdvance = false
        val t0 = compose.mainClock.currentTime
        compose.onNodeWithTag("minute-marche").performClick()
        compose.mainClock.advanceTimeBy(12_000)
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()

        val automatiques = recues.filter { it.commande.source == SourceCommande.MINUTAGE }
        assertEquals(listOf(ActionLecture.SUIVANTE, ActionLecture.SUIVANTE), automatiques.map { it.commande.action })
        // Le noyau dit : page 1 à 4 s, page 2 à 10 s (puis plus rien : dernière page).
        val simule = TourneMinute.simuler(minutage, contexte, Navigation.etatDebut(contexte), emptyList(), jusqua = 12_000.0)
        assertEquals(listOf(4_000.0, 10_000.0), simule.map { it.t })
        // À une ou deux images près (16 ms chacune) : le temps qu'Android affiche le nouvel écran.
        automatiques.zip(simule).forEach { (recue, prevu) ->
            val ecart = (recue.t - t0) - prevu.t
            assertTrue("page automatique à ${recue.t - t0} ms au lieu de ${prevu.t}", ecart in 0.0..80.0)
        }
        compose.onNodeWithText("Écran 2").assertExists()
    }

    @Test
    fun `la pedale passe avant le minutage et le relance, la vitesse se regle`() {
        preparer(vitesse = 200)
        val minutage = Minutage(listOf(0, 1, 2), listOf(4_000L, 6_000L, 5_000L))
        runBlocking { conteneur.ecritures.enregistrerLecture(partie, 0, minutage) }
        afficher { compose.mainClock.currentTime }
        attendreBoutonMinute()

        compose.mainClock.autoAdvance = false
        val t0 = compose.mainClock.currentTime
        // Lecture armée : rien ne tourne tant qu'on n'a pas tourné une page à la main.
        compose.mainClock.advanceTimeBy(5_000)
        assertTrue(recues.isEmpty())
        // Un appui sur la pédale : page 1, et le minutage démarre (à 200 % : 6 s → 3 s).
        val tPedale = compose.mainClock.currentTime
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)))
        compose.mainClock.advanceTimeBy(1_000)
        // Nouvelle pression à la main sur la page 1 (sans effet sur la page) : le délai repart d'ici.
        val tRelance = compose.mainClock.currentTime
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.RETOUR, SourceCommande.PEDALE)))
        compose.mainClock.advanceTimeBy(4_000)
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()

        val automatique = recues.single { it.commande.source == SourceCommande.MINUTAGE }
        assertTrue(tPedale - t0 >= 5_000)
        val ecart = automatique.t - tRelance - 3_000
        assertTrue("page automatique ${automatique.t - tRelance} ms après la relance", ecart in 0..80)
        compose.onNodeWithText("Écran 2").assertExists()
    }
}
