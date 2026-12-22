package fr.partitions.lecteur.tournepage

import android.view.KeyEvent
import android.view.Window
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.lang.reflect.Proxy
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Sur un vrai Android (émulateur de la CI) : une touche de pédale injectée par le système passe par
 * `ActivitePrincipale.dispatchKeyEvent` AVANT Compose (§12.7) et tourne la page une seule fois ; une
 * touche non apprise n'est pas prise.
 *
 * Android n'envoie une touche qu'à la fenêtre qui a le focus, et une fenêtre qui n'a pas encore traité
 * son gain de focus JETTE la touche (« Dropping event due to no window focus »). Or
 * `ActivityScenario.launch` rend la main dès que l'activité est RESUMED, parfois avant le focus : on
 * attend donc le focus de la fenêtre avant d'injecter. La logique elle-même (fenêtre → activité →
 * récepteur → bus) est vérifiée sous Robolectric (TouchesActiviteTest). Si ce test échoue encore, son
 * message donne l'état utile (focus, apprentissage, bus, réglages lus, touches vues par la fenêtre),
 * recopié dans le journal de la CI par ci/afficher_echecs_android.sh.
 */
@RunWith(AndroidJUnit4::class)
class PedaleReelleTest {
    private val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
    private val conteneur get() = appli.conteneur
    private var avant: ReglagesPedale? = null
    private val pedale = ReglagesPedale(affectations = mapOf(KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.SUIVANTE))

    @Before
    fun preparer() = runBlocking {
        avant = conteneur.reglages.actuels().pedale
        conteneur.reglages.modifier { it.copy(pedale = pedale) }
        withTimeout(5_000) { conteneur.reglagesActuels.first { it.pedale == pedale } }
        Unit
    }

    @After
    fun remettre() = runBlocking {
        avant?.let { p -> conteneur.reglages.modifier { it.copy(pedale = p) } }
        Unit
    }

    @Test
    fun une_touche_apprise_tourne_la_page_une_seule_fois() {
        val recues = CopyOnWriteArrayList<CommandeLecture>()
        val vues = CopyOnWriteArrayList<String>()
        ActivityScenario.launch(ActivitePrincipale::class.java).use { scenario ->
            val recepteur = conteneur.recepteurTouches as RecepteurPedale
            val ecoute = CoroutineScope(Dispatchers.Default).launch { conteneur.bus.commandes.collect { recues += it } }
            try {
                val instrumentation = InstrumentationRegistry.getInstrumentation()
                instrumentation.waitForIdleSync()
                // Les touches qui arrivent vraiment à la fenêtre de l'activité (avant l'activité elle-même).
                scenario.onActivity { espionnerTouches(it.window, vues) }
                // Le collecteur démarre sur un autre fil : on attend qu'il écoute vraiment le bus.
                attendre { conteneur.bus.ecoute }
                // La fenêtre doit avoir le focus des touches AVANT l'injection (sinon Android la jette).
                val focus = attendre(10_000) { focusDe(scenario) }
                // Un écran d'accueil (premier lancement) ne doit pas avoir laissé un apprentissage ouvert.
                val apprentissageAvant = recepteur.apprentissageEnCours.value
                instrumentation.runOnMainSync { recepteur.arreterApprentissage() }
                val etat = "focus de la fenêtre avant l'injection : $focus ; apprentissage ouvert : $apprentissageAvant ; " +
                    "bus écouté : ${conteneur.bus.ecoute} ; réglages de pédale lus par le récepteur : ${conteneur.reglagesActuels.value.pedale}"
                instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_PAGE_DOWN)
                // Une touche que la pédale n'a pas apprise : elle suit son chemin habituel.
                instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_SPACE)
                instrumentation.waitForIdleSync()
                attendre { recues.isNotEmpty() }
                Thread.sleep(300)
                assertTrue("la fenêtre de l'activité n'a jamais eu le focus des touches. $etat", focus)
                assertEquals(
                    "commandes reçues par le bus. $etat ; focus après : ${focusDe(scenario)} ; touches vues par la fenêtre : $vues",
                    listOf(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)),
                    recues.toList(),
                )
                // Sans lecteur qui écoute, la même touche n'est plus retenue par le tourne-page (vérifié
                // seulement si aucun autre écran de l'appli n'écoute le bus à ce moment-là).
                ecoute.cancel()
                attendre { !conteneur.bus.ecoute }
                if (!conteneur.bus.ecoute) {
                    var prise = true
                    instrumentation.runOnMainSync {
                        prise = recepteur.touche(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN))
                    }
                    assertFalse(prise)
                }
            } finally {
                ecoute.cancel()
            }
        }
    }

    private fun focusDe(scenario: ActivityScenario<ActivitePrincipale>): Boolean {
        var focus = false
        scenario.onActivity { focus = it.hasWindowFocus() }
        return focus
    }

    /**
     * Note chaque touche reçue par la fenêtre (« PAGE_DOWN appui ») puis la passe à l'activité, sans rien
     * changer à son trajet : distingue « Android n'a rien livré » de « l'appli a reçu et n'a rien fait ».
     */
    private fun espionnerTouches(fenetre: Window, vues: MutableList<String>) {
        val origine = fenetre.callback
        fenetre.callback = Proxy.newProxyInstance(Window.Callback::class.java.classLoader, arrayOf(Window.Callback::class.java)) { _, methode, args ->
            val evenement = args?.firstOrNull()
            if (methode.name == "dispatchKeyEvent" && evenement is KeyEvent) {
                vues += KeyEvent.keyCodeToString(evenement.keyCode).removePrefix("KEYCODE_") + if (evenement.action == KeyEvent.ACTION_DOWN) " appui" else " relâché"
            }
            if (args == null) methode.invoke(origine) else methode.invoke(origine, *args)
        } as Window.Callback
    }

    /** Attend ([limiteMs] au plus) que [condition] devienne vraie ; renvoie son dernier résultat. */
    private fun attendre(limiteMs: Long = 5_000, condition: () -> Boolean): Boolean {
        val limite = System.currentTimeMillis() + limiteMs
        while (!condition() && System.currentTimeMillis() < limite) Thread.sleep(20)
        return condition()
    }
}
