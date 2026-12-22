package fr.partitions.lecteur.donnees

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteDriver
import androidx.sqlite.driver.AndroidSQLiteDriver
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CyclicBarrier
import java.util.concurrent.atomic.AtomicInteger

/**
 * La base en mémoire des essais n'ouvre qu'une seule connexion, dès sa création.
 *
 * Room 3 ouvre sa connexion à la première requête. Quand un écran s'ouvre, une dizaine de flux la
 * demandent en même temps, et Room peut alors en ouvrir deux (vu sur la sonde de NavigationTest :
 * chaque échec « no such table » correspondait à une seconde ouverture). Sur un fichier, les deux
 * connexions voient les mêmes tables ; mais chaque connexion à « :memory: » est une base vide à part,
 * sans tables : l'essai qui affiche l'écran échouait au hasard. On ouvre donc la base avant de la
 * partager.
 */
@RunWith(AndroidJUnit4::class)
class BaseEnMemoireTest {
    /** Le pilote de l'appli, qui compte les connexions ouvertes. */
    private class PiloteCompte : SQLiteDriver {
        private val pilote = AndroidSQLiteDriver()
        val ouvertures = AtomicInteger()
        override val hasConnectionPool: Boolean get() = pilote.hasConnectionPool
        override fun open(fileName: String): SQLiteConnection {
            ouvertures.incrementAndGet()
            return pilote.open(fileName)
        }
    }

    @Test
    fun `la connexion est ouverte et le schema cree avant que les flux arrivent, une seule fois`() {
        val contexte = ApplicationProvider.getApplicationContext<android.content.Context>()
        val lecteurs = 16
        repeat(20) { essai ->
            val pilote = PiloteCompte()
            val base = BaseLecteur.enMemoire(contexte, pilote)
            try {
                assertEquals("essai ${essai + 1} : base ouverte dès sa création", 1, pilote.ouvertures.get())
                // Puis plusieurs flux à la fois, comme un écran qui s'ouvre : aucune autre connexion.
                val depart = CyclicBarrier(lecteurs)
                val erreurs = runBlocking {
                    (1..lecteurs).map { i ->
                        async(Dispatchers.IO) {
                            depart.await()
                            runCatching {
                                when (i % 4) {
                                    0 -> base.utilisateurs().fluxActives().first()
                                    1 -> base.instruments().fluxToutes().first()
                                    2 -> base.pupitres().fluxToutes().first()
                                    else -> base.etatSynchro().flux().first()
                                }
                            }.exceptionOrNull()
                        }
                    }.awaitAll().filterNotNull()
                }
                assertEquals("essai ${essai + 1}", emptyList<Throwable>(), erreurs)
                assertEquals("essai ${essai + 1} : une seule connexion", 1, pilote.ouvertures.get())
            } finally {
                base.close()
            }
        }
    }
}
