package fr.partitions.lecteur.reglages

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files
import javax.crypto.KeyGenerator

/** Le jeton chiffré : relu après redémarrage, jamais en clair, et une clé perdue n'efface rien. */
@RunWith(AndroidJUnit4::class)
class CoffreJetonTest {
    private val dossier = Files.createTempDirectory("coffre").toFile()
    private val fichier = File(dossier, "jeton.bin")
    private val cle = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()

    @After
    fun nettoyer() {
        dossier.deleteRecursively()
    }

    @Test
    fun `jamais appairee, puis jeton garde et relu par un nouveau coffre`() {
        assertNull(CoffreJeton(fichier, { cle }).jeton())
        CoffreJeton(fichier, { cle }).enregistrer("jeton-secret-123")
        assertEquals("jeton-secret-123", CoffreJeton(fichier, { cle }).jeton())
        assertFalse("le jeton n'est jamais écrit en clair", String(fichier.readBytes(), Charsets.ISO_8859_1).contains("jeton-secret"))
        // Un ré-appairage remplace le jeton.
        CoffreJeton(fichier, { cle }).enregistrer("nouveau")
        assertEquals("nouveau", CoffreJeton(fichier, { cle }).jeton())
    }

    @Test
    fun `cle perdue ou fichier abime, pas de plantage, il faudra re-appairer`() {
        CoffreJeton(fichier, { cle }).enregistrer("jeton")
        val notes = ArrayList<String>()
        val autreCle = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        assertNull(CoffreJeton(fichier, { autreCle }, notes::add).jeton())
        assertTrue(notes.single().contains("ré-appairée"))
        assertTrue("le fichier n'est pas effacé", fichier.isFile)
        fichier.writeBytes(byteArrayOf(9, 9, 9))
        assertNull(CoffreJeton(fichier, { cle }).jeton())
    }
}
