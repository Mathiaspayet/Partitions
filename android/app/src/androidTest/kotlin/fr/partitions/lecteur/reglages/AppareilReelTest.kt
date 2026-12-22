package fr.partitions.lecteur.reglages

import android.security.NetworkSecurityPolicy
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Ce que seul un vrai Android vérifie : le Keystore et la configuration réseau (§12.1, §12.12). */
@RunWith(AndroidJUnit4::class)
class AppareilReelTest {
    private val contexte = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun le_jeton_est_chiffre_par_le_keystore() {
        val fichier = File(contexte.noBackupFilesDir, "jeton-essai.bin").apply { delete() }
        val coffre = CoffreJeton(fichier)
        coffre.enregistrer("jeton-secret-de-test")
        assertFalse("le jeton ne doit jamais être écrit en clair", String(fichier.readBytes(), Charsets.ISO_8859_1).contains("jeton-secret"))
        // Une nouvelle instance (appli redémarrée) relit le jeton avec la clé du Keystore.
        assertEquals("jeton-secret-de-test", CoffreJeton(fichier).jeton())
        fichier.delete()
    }

    @Test
    fun le_http_vers_le_nas_de_la_maison_est_permis() {
        // 10.0.2.2 = l'ordinateur hôte vu depuis l'émulateur (un NAS sur le réseau local, en http).
        assertTrue(NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted("10.0.2.2"))
        assertTrue(NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted("192.168.1.20"))
    }
}
