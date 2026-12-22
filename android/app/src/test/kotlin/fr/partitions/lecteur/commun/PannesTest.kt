package fr.partitions.lecteur.commun

import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.IOException

/** Une panne imprévue d'un travail de fond : notée, jamais une appli fermée pendant qu'on joue. */
@RunWith(AndroidJUnit4::class)
class PannesTest {
    @Test
    fun `une panne est signalee et les autres travaux continuent`() = runBlocking {
        val recue = CompletableDeferred<Throwable>()
        val portee = Pannes.portee(Dispatchers.Default) { recue.complete(it) }
        try {
            // Ce que fait Android pour une fonction absente de sa version : une Error, pas une Exception.
            portee.launch { throw NoSuchMethodError("LocalDate.ofInstant") }
            assertEquals("LocalDate.ofInstant", withTimeout(5_000) { recue.await() }.message)
            val apres = CompletableDeferred<Unit>()
            portee.launch { apres.complete(Unit) }
            withTimeout(5_000) { apres.await() }
        } finally {
            portee.cancel()
        }
    }

    @Test
    fun `la ligne du journal dit l'erreur, sa cause et d'ou elle vient, sans depasser ce que le NAS garde`() {
        val panne = ExceptionInInitializerError(IOException("x".repeat(3_000)))
        val court = Pannes.texte("Synchronisation", IllegalStateException("base fermée", IOException("disque plein")))
        assertTrue(court, court.startsWith("Synchronisation : panne imprévue, l'appli continue. java.lang.IllegalStateException (base fermée) à "))
        assertTrue(court, "java.io.IOException (disque plein)" in court)
        assertTrue(court, "PannesTest" in court)
        assertTrue(Pannes.texte("Synchronisation", panne).length <= 2_000)
    }
}
