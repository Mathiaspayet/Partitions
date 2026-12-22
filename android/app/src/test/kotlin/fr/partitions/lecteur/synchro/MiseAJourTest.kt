package fr.partitions.lecteur.synchro

import android.app.Application
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.maj.MiseAJour
import fr.partitions.lecteur.maj.MiseAJour.Installation
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import java.time.LocalDate
import java.time.ZoneId

/**
 * « Installer la mise à jour » (§12.11, cahier S6) : les modifications de la tablette partent au NAS
 * AVANT toute installation ; si l'envoi échoue, rien n'est installé et un message dit pourquoi et quoi
 * faire ; jamais en scène. Une installation ratée peut pousser à désinstaller l'appli, donc à perdre
 * ce qui n'était pas envoyé : c'est ce que ces essais protègent.
 */
@RunWith(AndroidJUnit4::class)
class MiseAJourTest {
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val c get() = essai.conteneur
    private val nas = FauxNas(horloges.maintenant)
    private val appli: Application = ApplicationProvider.getApplicationContext()
    private val maj get() = c.declencheursSynchro.miseAJour
    private val installateur get() = appli.packageManager.packageInstaller

    /** Une annotation écrite sur la tablette, pas encore envoyée au NAS. */
    private lateinit var annotation: String

    @Before
    fun preparer() {
        nas.brancher(c)
        nas.remplir(LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault()))
        runBlocking { c.declencheursSynchro.appairage.appairer(nas.adresse(), "abcd-2345") }
        assertEquals(IssueSynchro.TERMINEE, runBlocking { c.declencheursSynchro.orchestrateur.synchroniser() }.issue)
        nas.proposerApk(2, "1.1")
        runBlocking { maj.verifier() }
        assertNotNull("la version 2 est prête", maj.disponible.value)
        val dessin = buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "Respirer ici"); put("taille", 0.025); put("couleur", "#000000") }
        annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin) }.uuid
        assertTrue(c.depot.ligne(annotation)!!.enAttente)
        assertTrue(installateur.allSessions.isEmpty())
    }

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    private fun installer(): Installation = runBlocking { maj.installer(appli) }

    private fun envoyee(): Boolean = annotation in nas.serveur.objets && !c.depot.ligne(annotation)!!.enAttente

    @Test
    fun `autorisation donnee - la file part au NAS, puis PackageInstaller prend la main`() {
        shadowOf(appli.packageManager).setCanRequestPackageInstalls(true)
        assertEquals(Installation.Lancee, installer())
        assertTrue("l'annotation est sur le NAS", envoyee())
        assertEquals("une session d'installation", 1, installateur.allSessions.size)
        assertEquals(MiseAJour.TEXTE_EN_COURS, maj.message.value)
    }

    @Test
    fun `autorisation a donner - la file part, puis les reglages d'Android s'ouvrent`() {
        assertFalse(appli.packageManager.canRequestPackageInstalls())
        assertEquals(Installation.AutorisationDemandee, installer())
        assertTrue("l'annotation est sur le NAS", envoyee())
        val ouverte = shadowOf(appli).nextStartedActivity
        assertEquals(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, ouverte.action)
        assertEquals("package:${appli.packageName}", ouverte.dataString)
        assertTrue(installateur.allSessions.isEmpty())
        assertEquals(MiseAJour.TEXTE_AUTORISATION, maj.message.value)
    }

    @Test
    fun `NAS eteint - rien n'est installe, et on dit quoi faire`() {
        shadowOf(appli.packageManager).setCanRequestPackageInstalls(true)
        nas.close()
        val r = installer()
        assertEquals(Installation.Refusee("${MiseAJour.TEXTE_FILE} ${MiseAJour.TEXTE_FILE_ACTION}"), r)
        assertTrue("aucune session d'installation ouverte", installateur.allSessions.isEmpty())
        assertTrue("l'annotation attend toujours", c.depot.ligne(annotation)!!.enAttente)
        assertEquals((r as Installation.Refusee).message, maj.message.value)
    }

    @Test
    fun `jeton refuse - rien n'est installe, il faut relier la tablette de nouveau`() {
        shadowOf(appli.packageManager).setCanRequestPackageInstalls(true)
        nas.jetonRefuse = true
        assertEquals(Installation.Refusee("${MiseAJour.TEXTE_FILE} ${MiseAJour.TEXTE_FILE_REAPPAIRER}"), installer())
        assertTrue(installateur.allSessions.isEmpty())
        assertFalse("l'annotation n'est pas sur le NAS", annotation in nas.serveur.objets)
        assertTrue(c.depot.ligne(annotation)!!.enAttente)
    }

    @Test
    fun `en scene - rien n'est envoye ni installe`() {
        shadowOf(appli.packageManager).setCanRequestPackageInstalls(true)
        runBlocking { c.etatScene.entrer() }
        nas.requetes.clear()
        assertEquals(Installation.Refusee(MiseAJour.TEXTE_SCENE), installer())
        assertTrue("aucune requête au NAS", nas.requetes.isEmpty())
        assertTrue(c.depot.ligne(annotation)!!.enAttente)
        assertTrue(installateur.allSessions.isEmpty())
        runBlocking { c.etatScene.sortir() }
    }
}
