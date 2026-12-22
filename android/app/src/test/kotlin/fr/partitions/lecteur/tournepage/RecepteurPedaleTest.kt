package fr.partitions.lecteur.tournepage

import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.util.concurrent.CopyOnWriteArrayList

/** Ce que les tests de la pédale partagent : un conteneur, un « lecteur » qui écoute le bus, des réglages. */
internal class BancPedale(val essai: ConteneurEssai = ConteneurEssai.creer()) {
    val conteneur: Conteneur get() = essai.conteneur
    val recepteur: RecepteurPedale get() = conteneur.recepteurTouches as RecepteurPedale
    val recues = CopyOnWriteArrayList<CommandeLecture>()
    private var ecoute: Job? = null

    /** Un lecteur ouvert : il écoute le bus (les touches apprises sont alors consommées). */
    fun ouvrirLecteur() {
        ecoute = CoroutineScope(Dispatchers.Unconfined).launch { conteneur.bus.commandes.collect { recues += it } }
    }

    fun fermerLecteur() {
        ecoute?.cancel()
        ecoute = null
    }

    /** Écrit les réglages de la pédale et attend qu'ils soient visibles partout. */
    fun regler(pedale: ReglagesPedale) {
        runBlocking { conteneur.reglages.modifier { it.copy(pedale = pedale) } }
        attendre { it.pedale == pedale }
    }

    fun attendre(condition: (ReglagesAppareil) -> Boolean) {
        runBlocking { withTimeout(5_000) { conteneur.reglagesActuels.first(condition) } }
    }

    fun fermer() {
        fermerLecteur()
        essai.fermer()
    }
}

/**
 * Le récepteur des touches (§12.7, T2, T3) : appui seul, anti-rebond, touches inconnues laissées à
 * Android, volume seulement avec T3, apprentissage.
 */
@RunWith(AndroidJUnit4::class)
class RecepteurPedaleTest {
    private val banc = BancPedale()
    private val recepteur get() = banc.recepteur

    private val pedale = ReglagesPedale(
        affectations = mapOf(
            KeyEvent.KEYCODE_DPAD_RIGHT to ActionPedale.SUIVANTE,
            KeyEvent.KEYCODE_DPAD_LEFT to ActionPedale.PRECEDENTE,
            KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.MORCEAU_SUIVANT,
        ),
    )

    @After
    fun fermer() = banc.fermer()

    @Test
    fun `une touche apprise est consommee et tourne la page, une seule fois par appui`() {
        banc.regler(pedale)
        banc.ouvrirLecteur()
        val droite = KeyEvent.KEYCODE_DPAD_RIGHT
        assertTrue(recepteur.recevoir(droite, appui = true, repetition = 0, t = 1_000))
        // Répétitions (touche maintenue) et relâchement : avalés, sans nouvelle commande.
        assertTrue(recepteur.recevoir(droite, appui = true, repetition = 1, t = 1_400))
        assertTrue(recepteur.recevoir(droite, appui = true, repetition = 2, t = 1_450))
        assertTrue(recepteur.recevoir(droite, appui = false, repetition = 0, t = 1_500))
        assertEquals(listOf(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)), banc.recues)

        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_LEFT, appui = true, repetition = 0, t = 2_000))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_DOWN, appui = true, repetition = 0, t = 3_000))
        assertEquals(
            listOf(ActionLecture.SUIVANTE, ActionLecture.PRECEDENTE, ActionLecture.MORCEAU_SUIVANT),
            banc.recues.map { it.action },
        )
    }

    @Test
    fun `l'anti-rebond avale un second appui trop proche et se regle`() {
        banc.regler(pedale)
        banc.ouvrirLecteur()
        val droite = KeyEvent.KEYCODE_DPAD_RIGHT
        recepteur.recevoir(droite, true, 0, 10_000)
        recepteur.recevoir(droite, false, 0, 10_050)
        // 200 ms plus tard : un rebond de la pédale (consommé, sans commande).
        assertTrue(recepteur.recevoir(droite, true, 0, 10_200))
        assertEquals(1, banc.recues.size)
        // 300 ms après le premier appui : un vrai second appui.
        recepteur.recevoir(droite, true, 0, 10_300)
        assertEquals(2, banc.recues.size)

        // Anti-rebond porté à 600 ms : 400 ms ne suffisent plus.
        banc.regler(pedale.copy(antiRebondMs = 600))
        recepteur.recevoir(droite, true, 0, 20_000)
        recepteur.recevoir(droite, true, 0, 20_400)
        assertEquals(3, banc.recues.size)
        recepteur.recevoir(droite, true, 0, 20_600)
        assertEquals(4, banc.recues.size)
    }

    @Test
    fun `une touche non apprise n'est pas consommee`() {
        banc.regler(pedale)
        banc.ouvrirLecteur()
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_SPACE, true, 0, 1_000))
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_SPACE, false, 0, 1_050))
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_BACK, true, 0, 2_000))
        assertTrue(banc.recues.isEmpty())
    }

    @Test
    fun `sans lecteur ouvert, meme une touche apprise suit son chemin`() {
        banc.regler(pedale)
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 1_000))
        // Puis le lecteur s'ouvre : rien n'a été gardé pour plus tard.
        banc.ouvrirLecteur()
        assertTrue(banc.recues.isEmpty())
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 2_000))
        assertEquals(1, banc.recues.size)
    }

    @Test
    fun `le volume n'est pris que si T3 est active`() {
        banc.regler(pedale)
        banc.ouvrirLecteur()
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_VOLUME_DOWN, true, 0, 1_000))
        assertTrue(banc.recues.isEmpty())

        banc.regler(pedale.copy(volume = true))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_VOLUME_DOWN, true, 0, 2_000))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_VOLUME_DOWN, false, 0, 2_050))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_VOLUME_UP, true, 0, 3_000))
        assertEquals(listOf(ActionLecture.SUIVANTE, ActionLecture.PRECEDENTE), banc.recues.map { it.action })
    }

    @Test
    fun `l'apprentissage retient la premiere touche et l'ecrit dans les reglages`() {
        banc.ouvrirLecteur()
        recepteur.commencerApprentissage(ActionPedale.SUIVANTE)
        assertEquals(EtatApprentissage(ActionPedale.SUIVANTE), recepteur.apprentissageEnCours.value)

        // Les touches système et le volume ne s'apprennent jamais : elles suivent leur chemin.
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_BACK, true, 0, 500))
        assertFalse(recepteur.recevoir(KeyEvent.KEYCODE_VOLUME_DOWN, true, 0, 600))
        assertNull(recepteur.apprentissageEnCours.value?.apprise)

        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_DOWN, true, 0, 1_000))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_DOWN, false, 0, 1_080))
        assertEquals(ToucheApprise(KeyEvent.KEYCODE_PAGE_DOWN, ActionPedale.SUIVANTE, null), recepteur.apprentissageEnCours.value?.apprise)
        banc.attendre { it.pedale.affectations[KeyEvent.KEYCODE_PAGE_DOWN] == ActionPedale.SUIVANTE }
        // Pendant l'apprentissage, rien ne part au lecteur.
        assertTrue(banc.recues.isEmpty())

        // Étape suivante : un rebond de la touche qu'on vient d'apprendre n'est pas une nouvelle touche.
        recepteur.commencerApprentissage(ActionPedale.PRECEDENTE)
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_DOWN, true, 0, 1_150))
        assertNull(recepteur.apprentissageEnCours.value?.apprise)
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_UP, true, 0, 2_000))
        banc.attendre { it.pedale.affectations[KeyEvent.KEYCODE_PAGE_UP] == ActionPedale.PRECEDENTE }
        assertEquals(ActionPedale.SUIVANTE, banc.conteneur.reglagesActuels.value.pedale.affectations[KeyEvent.KEYCODE_PAGE_DOWN])

        // Fin de l'apprentissage : les touches apprises tournent les pages.
        recepteur.arreterApprentissage()
        assertNull(recepteur.apprentissageEnCours.value)
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_DOWN, true, 0, 5_000))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_PAGE_UP, true, 0, 6_000))
        assertEquals(listOf(ActionLecture.SUIVANTE, ActionLecture.PRECEDENTE), banc.recues.map { it.action })
    }

    @Test
    fun `une touche refusee par l'assistant est avalee sans etre apprise`() {
        recepteur.commencerApprentissage(ActionPedale.PRECEDENTE, refuser = { it == KeyEvent.KEYCODE_DPAD_RIGHT })
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, true, 0, 1_000))
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_RIGHT, false, 0, 1_050))
        val etat = recepteur.apprentissageEnCours.value
        assertEquals(KeyEvent.KEYCODE_DPAD_RIGHT, etat?.refusee)
        assertNull(etat?.apprise)
        assertTrue(recepteur.recevoir(KeyEvent.KEYCODE_DPAD_LEFT, true, 0, 2_000))
        assertEquals(ToucheApprise(KeyEvent.KEYCODE_DPAD_LEFT, ActionPedale.PRECEDENTE, null), recepteur.apprentissageEnCours.value?.apprise)
    }

    @Test
    fun `l'appareil d'une touche n'est retenu que pour un peripherique externe`() {
        // Un évènement sans périphérique (clavier virtuel, injection) : aucun appareil à surveiller.
        assertNull(RecepteurPedale.appareilDe(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT)))
    }

    @Test
    fun `les noms des touches sont en francais`() {
        assertEquals("Flèche droite", NomsTouches.nom(KeyEvent.KEYCODE_DPAD_RIGHT))
        assertEquals("Page suivante", NomsTouches.nom(KeyEvent.KEYCODE_PAGE_DOWN))
        assertEquals("Touche A", NomsTouches.nom(KeyEvent.KEYCODE_A))
        assertEquals("Touche n° 999", NomsTouches.nom(999))
    }
}

/** `ActivitePrincipale.dispatchKeyEvent` : la pédale passe AVANT Compose (§12.7). */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land")
class TouchesActiviteTest {
    private val banc = BancPedale()

    @After
    fun fermer() = banc.fermer()

    private fun touche(action: Int, code: Int, t: Long, repetition: Int = 0) = KeyEvent(t, t, action, code, repetition)

    @Test
    fun `dispatchKeyEvent consomme les touches apprises et laisse passer les autres`() {
        val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
        appli.installer(banc.conteneur)
        runBlocking { banc.conteneur.reglages.modifier { it.copy(premierLancementTermine = true) } }
        banc.regler(ReglagesPedale(affectations = mapOf(KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.SUIVANTE)))
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            banc.ouvrirLecteur()
            scenario.onActivity { activite ->
                assertTrue(activite.dispatchKeyEvent(touche(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN, 1_000)))
                assertTrue(activite.dispatchKeyEvent(touche(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN, 1_500, repetition = 1)))
                assertTrue(activite.dispatchKeyEvent(touche(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_PAGE_DOWN, 1_600)))
                // Une touche inconnue part vers Android et Compose : le tourne-page n'y touche pas.
                activite.dispatchKeyEvent(touche(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_SPACE, 2_000))
                activite.dispatchKeyEvent(touche(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_SPACE, 2_050))
            }
            assertEquals(listOf(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)), banc.recues)
            assertFalse(banc.recepteur.recevoir(KeyEvent.KEYCODE_SPACE, true, 0, 3_000))

            // Lecteur fermé : la touche apprise n'est plus retenue par le tourne-page.
            banc.fermerLecteur()
            assertFalse(banc.recepteur.touche(touche(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN, 4_000)))
        }
    }

    /**
     * Le scénario du test sur émulateur (PedaleReelleTest) : appli neuve (premier lancement pas
     * terminé), activité lancée par ActivityScenario, touches injectées dans la FENÊTRE (comme le fait
     * Android : la vue racine de la fenêtre qui a le focus, puis l'activité) et non par un appel direct
     * à `dispatchKeyEvent`. Ce que fait Android AVANT la fenêtre (sortie du mode tactile, qui peut avaler
     * la touche) est sauté ici : voir PremierAppuiPedaleTest. Aucun apprentissage ne reste ouvert, la
     * touche apprise tourne la page une seule fois, la touche inconnue suit son chemin.
     */
    @Test
    fun `au premier lancement, une touche injectee dans la fenetre passe par l'activite et tourne la page`() {
        val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
        appli.installer(banc.conteneur)
        banc.regler(ReglagesPedale(affectations = mapOf(KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.SUIVANTE)))
        assertFalse(runBlocking { banc.conteneur.reglages.actuels().premierLancementTermine })
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            shadowOf(Looper.getMainLooper()).idle()
            banc.ouvrirLecteur()
            var focus = false
            scenario.onActivity { focus = it.hasWindowFocus() }
            assertTrue("la fenêtre de l'activité doit avoir le focus des touches", focus)
            assertNull("aucun apprentissage de la pédale ne doit être ouvert au premier lancement", banc.recepteur.apprentissageEnCours.value)
            assertTrue(banc.conteneur.bus.ecoute)
            val automate = InstrumentationRegistry.getInstrumentation().uiAutomation
            val t = SystemClock.uptimeMillis()
            for (evenement in listOf(
                KeyEvent(t, t, KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN, 0),
                KeyEvent(t, t + 60, KeyEvent.ACTION_UP, KeyEvent.KEYCODE_PAGE_DOWN, 0),
                KeyEvent(t + 100, t + 100, KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_SPACE, 0),
                KeyEvent(t + 100, t + 160, KeyEvent.ACTION_UP, KeyEvent.KEYCODE_SPACE, 0),
            )) {
                assertTrue(automate.injectInputEvent(evenement, true))
            }
            shadowOf(Looper.getMainLooper()).idle()
            assertEquals(listOf(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)), banc.recues.toList())
        }
    }
}
