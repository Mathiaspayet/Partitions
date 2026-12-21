package fr.partitions.lecteur

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ConteneurTest {
    @Test
    fun `X-Version-App part seulement avec le jeton`() {
        val nas = MockWebServer()
        nas.start()
        try {
            repeat(2) { nas.enqueue(MockResponse.Builder().code(200).body("{}").build()) }
            val http = OkHttpClient.Builder().addInterceptor(EnTeteVersionApp(321)).build()
            http.newCall(Request.Builder().url(nas.url("/api/v1/identite")).build()).execute().close()
            http.newCall(Request.Builder().url(nas.url("/api/v1/moi")).header("Authorization", "Bearer x").build()).execute().close()
            assertNull(nas.takeRequest().headers["X-Version-App"])
            assertEquals("321", nas.takeRequest().headers["X-Version-App"])
        } finally {
            nas.close()
        }
    }

    @Test
    fun `memoire basse, journal et demarrage unique`() = runBlocking {
        val essai = ConteneurEssai.creer()
        try {
            val c = essai.conteneur
            var vides = 0
            c.siMemoireBasse { vides++ }
            c.siMemoireBasse { error("cache cassé") }
            c.siMemoireBasse { vides++ }
            c.memoireBasse()
            assertEquals("un cache cassé n'empêche pas les autres de se vider", 2, vides)
            assertTrue(c.base.journal().aEnvoyer(10).any { it.message.startsWith("Vidage de cache impossible") })

            c.demarrer()
            c.demarrer()
            assertTrue(c.dossiers.fichiers.isDirectory)
            assertFalse(c.etatScene.enScene)
            assertSame(c.clientApi, c.clientApi)
        } finally {
            essai.fermer()
        }
    }

    @Test
    fun `le vrai conteneur se cree sans toucher au Keystore ni au reseau`() {
        val appli = ApplicationProvider.getApplicationContext<AppliPartitions>()
        val c = Conteneur.pourAppli(appli)
        try {
            assertEquals(BuildConfig.VERSION_CODE.toLong(), c.versionCode)
            assertEquals("Partitions (essai)", appli.getString(R.string.nom_appli))
        } finally {
            c.base.close()
        }
    }
}
