package fr.partitions.lecteur.tournepage

import android.view.KeyEvent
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
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Sur un vrai Android (émulateur de la CI) : une touche de pédale injectée par le système passe par
 * `ActivitePrincipale.dispatchKeyEvent` AVANT Compose (§12.7) et tourne la page une seule fois ; une
 * touche non apprise n'est pas prise.
 */
@RunWith(AndroidJUnit4::class)
class PedaleReelleTest {
    private val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
    private val conteneur get() = appli.conteneur
    private var avant: ReglagesPedale? = null

    @Before
    fun preparer() = runBlocking {
        avant = conteneur.reglages.actuels().pedale
        val pedale = ReglagesPedale(affectations = mapOf(KeyEvent.KEYCODE_PAGE_DOWN to ActionPedale.SUIVANTE))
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
        ActivityScenario.launch(ActivitePrincipale::class.java).use {
            val recepteur = conteneur.recepteurTouches as RecepteurPedale
            val ecoute = CoroutineScope(Dispatchers.Default).launch { conteneur.bus.commandes.collect { recues += it } }
            try {
                val instrumentation = InstrumentationRegistry.getInstrumentation()
                instrumentation.waitForIdleSync()
                // Le collecteur démarre sur un autre fil : on attend qu'il écoute vraiment le bus.
                attendre { conteneur.bus.ecoute }
                // Un écran d'accueil (premier lancement) ne doit pas avoir laissé un apprentissage ouvert.
                instrumentation.runOnMainSync { recepteur.arreterApprentissage() }
                instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_PAGE_DOWN)
                // Une touche que la pédale n'a pas apprise : elle suit son chemin habituel.
                instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_SPACE)
                instrumentation.waitForIdleSync()
                attendre { recues.isNotEmpty() }
                Thread.sleep(300)
                assertEquals(listOf(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)), recues.toList())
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

    /** Attend (5 s au plus) que [condition] devienne vraie ; le test vérifie ensuite ce qu'il attend. */
    private fun attendre(condition: () -> Boolean) {
        val limite = System.currentTimeMillis() + 5_000
        while (!condition() && System.currentTimeMillis() < limite) Thread.sleep(20)
    }
}
