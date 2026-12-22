package fr.partitions.lecteur.aide

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** L'aide du dépôt (../aide) est embarquée telle quelle dans l'APK, sous assets/aide/ (§12.1). */
@RunWith(AndroidJUnit4::class)
class AideAssetsTest {
    @Test
    fun `chaque fichier d'aide est copie dans les assets`() {
        val source = File(System.getProperty("partitions.aide") ?: "../../aide")
        val attendus = source.listFiles { f -> f.name.endsWith(".md") }!!.sortedBy { it.name }
        assertTrue(attendus.size >= 10)
        val assets = ApplicationProvider.getApplicationContext<Context>().assets
        assertEquals(attendus.map { it.name }, assets.list("aide")!!.sorted())
        for (f in attendus) {
            assertEquals(f.name, f.readText(), assets.open("aide/${f.name}").bufferedReader().readText())
        }
    }
}
