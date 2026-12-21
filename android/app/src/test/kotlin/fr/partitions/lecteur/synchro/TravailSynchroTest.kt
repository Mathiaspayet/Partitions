package fr.partitions.lecteur.synchro

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.work.Configuration
import androidx.work.ListenableWorker
import androidx.work.NetworkType
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.testing.SynchronousExecutor
import androidx.work.testing.TestListenableWorkerBuilder
import androidx.work.testing.WorkManagerTestInitHelper
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.time.LocalDate
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/**
 * Le travail périodique WorkManager (§12.3) : un seul travail « synchro », toutes les 15 minutes,
 * réseau requis, mis à jour (UPDATE) et jamais dédoublé ; il ne fait rien tant que la synchro n'est
 * pas permise, et synchronise sinon.
 */
@RunWith(AndroidJUnit4::class)
class TravailSynchroTest {
    private val contexte: Context = ApplicationProvider.getApplicationContext()
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val nas = FauxNas(horloges.maintenant)

    @Before
    fun preparer() {
        WorkManagerTestInitHelper.initializeTestWorkManager(contexte, Configuration.Builder().setExecutor(SynchronousExecutor()).build())
        (contexte as AppliPartitions).installer(essai.conteneur)
        nas.brancher(essai.conteneur)
    }

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    @Test
    fun `un seul travail periodique, 15 minutes, reseau requis`() {
        TravailSynchro.planifier(contexte)
        TravailSynchro.planifier(contexte)
        val infos = WorkManager.getInstance(contexte).getWorkInfosForUniqueWork(TravailSynchro.NOM).get()
        assertEquals(1, infos.size)
        val info = infos.single()
        assertEquals(WorkInfo.State.ENQUEUED, info.state)
        assertEquals(NetworkType.CONNECTED, info.constraints.requiredNetworkType)
        assertEquals(TimeUnit.MINUTES.toMillis(15), info.periodicityInfo!!.repeatIntervalMillis)
        // Jamais « expedited » ni au premier plan : une simple demande périodique.
        assertFalse(TravailSynchro.demande().workSpec.expedited)
    }

    @Test
    fun `le travail ne fait rien tant que la synchro n est pas permise`() {
        val travail = TestListenableWorkerBuilder<TravailSynchro>(contexte).build()
        assertEquals(ListenableWorker.Result.success(), runBlocking { travail.doWork() })
        assertTrue(nas.requetes.isEmpty())
    }

    @Test
    fun `le travail synchronise quand c est permis`() {
        val c = essai.conteneur
        nas.remplir(LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault()))
        runBlocking {
            c.declencheursSynchro.appairage.appairer(nas.adresse(), "ABCD-2345")
            c.reglages.modifier { it.copy(premierLancementTermine = true) }
        }
        nas.requetes.clear()
        val travail = TestListenableWorkerBuilder<TravailSynchro>(contexte).build()
        assertEquals(ListenableWorker.Result.success(), runBlocking { travail.doWork() })
        assertTrue("/synchro" in nas.chemins())
        assertTrue(c.depot.etat().derniereSynchro != null)
    }
}
