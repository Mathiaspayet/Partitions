package fr.partitions.lecteur.scene

import android.app.NotificationManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Duration
import java.time.Instant
import java.time.LocalDate

/** « Ne pas déranger » simulé : on voit chaque changement de filtre. */
internal class FauxNePasDeranger(var acces: Boolean = true, filtre: Int = NotificationManager.INTERRUPTION_FILTER_ALL) : NePasDeranger {
    @Volatile
    var filtre: Int = filtre

    val changements = java.util.concurrent.CopyOnWriteArrayList<Int>()

    override fun accesAccorde() = acces

    override fun filtreActuel() = filtre

    override fun changerFiltre(filtre: Int) {
        check(acces) { "Android refuse : accès non accordé" }
        changements += filtre
        this.filtre = filtre
    }
}

/** Entrée et sortie de scène, « Ne pas déranger », reprise après un arrêt en pleine scène (§12.10). */
@RunWith(AndroidJUnit4::class)
class ControleurSceneTest {
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val conteneur get() = essai.conteneur
    private val faux = FauxNePasDeranger()
    private val scene = ControleurScene(essai.conteneur, faux)

    @After
    fun fermer() = essai.fermer()

    private fun journal(): List<String> = conteneur.base.journal().aEnvoyer(100).map { it.message }

    private fun reglages() = runBlocking { conteneur.reglages.actuels() }

    private fun entree(): String = runBlocking { conteneur.reglages.fluxModule(ControleurScene.CLE_ENTREE, "").first() }

    /** Attend (au plus 5 s) une condition remplie par une tâche de fond. */
    private fun attendre(condition: () -> Boolean) {
        val limite = System.currentTimeMillis() + 5_000
        while (!condition()) {
            check(System.currentTimeMillis() < limite) { "condition jamais remplie" }
            Thread.sleep(10)
        }
    }

    @Test
    fun `entrer memorise le filtre puis coupe tout, sortir le remet`() = runBlocking {
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_PRIORITY
        scene.entrer()
        assertTrue(conteneur.etatScene.enScene)
        assertTrue("gardé dans DataStore (reprise après plantage)", reglages().modeScene)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_NONE, faux.filtre)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_PRIORITY, reglages().filtreNePasDeranger)
        assertEquals(horloges.maintenant.toEpochMilli().toString(), entree())
        assertTrue(scene.nePasDerangerApplique)
        assertFalse("en scène, rien ne peut interrompre", conteneur.gardien.peutInterrompre())

        scene.sortir()
        assertFalse(conteneur.etatScene.enScene)
        assertFalse(reglages().modeScene)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_PRIORITY, faux.filtre)
        assertNull(reglages().filtreNePasDeranger)
        assertEquals("", entree())
        assertTrue(conteneur.gardien.peutInterrompre())
        assertEquals(listOf(NotificationManager.INTERRUPTION_FILTER_NONE, NotificationManager.INTERRUPTION_FILTER_PRIORITY), faux.changements.distinct())
    }

    @Test
    fun `sans acces accorde, on entre en scene sans rien demander`() = runBlocking {
        faux.acces = false
        scene.entrer()
        assertTrue(conteneur.etatScene.enScene)
        assertTrue(faux.changements.isEmpty())
        assertNull(reglages().filtreNePasDeranger)
        attendre { journal().any { it.contains("sans « Ne pas déranger »") } }
        scene.sortir()
        assertTrue(faux.changements.isEmpty())
        assertFalse(conteneur.etatScene.enScene)
    }

    @Test
    fun `sans acces, le journal le dit une fois par entree en scene, pas a chaque affichage du lecteur`() = runBlocking {
        faux.acces = false
        val sansAcces = { journal().count { it.contains("sans « Ne pas déranger »") } }
        scene.entrer()
        // Le lecteur se réaffiche plusieurs fois pendant le concert (pages, rotation, retour d'une autre appli).
        repeat(3) { scene.assurerNePasDeranger() }
        scene.sortir()
        scene.entrer()
        scene.assurerNePasDeranger()
        attendre { sansAcces() >= 2 }
        Thread.sleep(300) // le journal s'écrit en tâche de fond : laisser arriver une éventuelle ligne de trop
        assertEquals("une ligne par entrée en scène", 2, sansAcces())
        assertTrue(faux.changements.isEmpty())
    }

    @Test
    fun `option coupee ou filtre inconnu, on ne touche a rien`() = runBlocking {
        conteneur.reglages.modifier { it.copy(nePasDerangerEnScene = false) }
        scene.entrer()
        scene.sortir()
        assertTrue(faux.changements.isEmpty())

        conteneur.reglages.modifier { it.copy(nePasDerangerEnScene = true) }
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_UNKNOWN
        scene.entrer()
        assertTrue(faux.changements.isEmpty())
        assertNull(reglages().filtreNePasDeranger)
        attendre { journal().any { it.contains("filtre actuel inconnu") } }
    }

    @Test
    fun `apres un plantage en pleine scene, la scene continue et les notifications restent coupees des le lancement`() = runBlocking {
        // L'appli s'est arrêtée il y a 1 h, en scène, notifications coupées (filtre d'avant : alarmes).
        conteneur.reglages.modifier { it.copy(modeScene = true, filtreNePasDeranger = NotificationManager.INTERRUPTION_FILTER_ALARMS) }
        conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, horloges.maintenant.minus(Duration.ofHours(1)).toEpochMilli().toString())
        // Android a pu remettre les notifications entre-temps (processus arrêté) : on les recoupe aussitôt,
        // sans attendre qu'une partition soit rouverte, et sans aucune fenêtre (accès déjà accordé).
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_ALL
        val changementsAvant = faux.changements.size

        conteneur.etatScene.charger()
        scene.demarrer()
        assertTrue("la scène continue", conteneur.etatScene.enScene)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_NONE, faux.filtre)
        assertTrue(scene.nePasDerangerApplique)
        // Le filtre d'avant la scène reste mémorisé (pas celui trouvé au lancement) : il sera remis à la sortie.
        assertEquals(NotificationManager.INTERRUPTION_FILTER_ALARMS, reglages().filtreNePasDeranger)
        // Aucun passage par « notifications permises » au lancement.
        assertEquals(listOf(NotificationManager.INTERRUPTION_FILTER_NONE), faux.changements.drop(changementsAvant))

        // Le lecteur se réaffiche en scène : rien à refaire.
        scene.assurerNePasDeranger()
        assertEquals(NotificationManager.INTERRUPTION_FILTER_NONE, faux.filtre)
        scene.sortir()
        assertEquals(NotificationManager.INTERRUPTION_FILTER_ALARMS, faux.filtre)
        assertNull(reglages().filtreNePasDeranger)
    }

    @Test
    fun `relancee en pleine scene sans acces - rien n'est demande, la scene continue`() = runBlocking {
        conteneur.reglages.modifier { it.copy(modeScene = true) }
        conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, horloges.maintenant.minus(Duration.ofHours(1)).toEpochMilli().toString())
        faux.acces = false
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_ALL

        conteneur.etatScene.charger()
        scene.demarrer()
        assertTrue(conteneur.etatScene.enScene)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_ALL, faux.filtre)
        assertTrue(faux.changements.isEmpty())
        attendre { journal().any { it.contains("sans « Ne pas déranger »") } }
    }

    @Test
    fun `la place lue en scene est effacee a la sortie, et apres une scene trop ancienne`() = runBlocking {
        val place = PlaceScene(setlist = "s", element = "e4", position = 1, titre = "Concert")
        scene.entrer()
        conteneur.reglages.ecrireModule(ControleurScene.CLE_PLACE, place.encoder())
        scene.sortir()
        assertEquals("", conteneur.reglages.fluxModule(ControleurScene.CLE_PLACE, "").first())

        // Relance 7 h après l'entrée : la scène se termine, la place aussi.
        conteneur.reglages.modifier { it.copy(modeScene = true) }
        conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, horloges.maintenant.minus(Duration.ofHours(7)).toEpochMilli().toString())
        conteneur.reglages.ecrireModule(ControleurScene.CLE_PLACE, place.encoder())
        val autre = ControleurScene(conteneur, faux)
        conteneur.etatScene.charger()
        autre.demarrer()
        assertFalse(conteneur.etatScene.enScene)
        assertEquals("", conteneur.reglages.fluxModule(ControleurScene.CLE_PLACE, "").first())
    }

    @Test
    fun `relancee longtemps apres, la scene se termine pour que la synchro reprenne`() = runBlocking {
        conteneur.reglages.modifier { it.copy(modeScene = true, filtreNePasDeranger = NotificationManager.INTERRUPTION_FILTER_ALL) }
        conteneur.reglages.ecrireModule(ControleurScene.CLE_ENTREE, horloges.maintenant.minus(Duration.ofHours(7)).toEpochMilli().toString())
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_NONE

        conteneur.etatScene.charger()
        scene.demarrer()
        assertFalse(conteneur.etatScene.enScene)
        assertFalse(reglages().modeScene)
        assertEquals(NotificationManager.INTERRUPTION_FILTER_ALL, faux.filtre)
        assertEquals("", entree())
    }

    @Test
    fun `un filtre memorise sans scene est remis au lancement`() = runBlocking {
        conteneur.reglages.modifier { it.copy(filtreNePasDeranger = NotificationManager.INTERRUPTION_FILTER_PRIORITY) }
        faux.filtre = NotificationManager.INTERRUPTION_FILTER_NONE
        conteneur.etatScene.charger()
        scene.demarrer()
        assertEquals(NotificationManager.INTERRUPTION_FILTER_PRIORITY, faux.filtre)
        assertNull(reglages().filtreNePasDeranger)
        assertFalse(conteneur.etatScene.enScene)
    }

    @Test
    fun `une entree en scene faite ailleurs a les memes effets`() {
        runBlocking {
            conteneur.etatScene.charger()
            scene.demarrer()
            conteneur.etatScene.entrer()
        }
        attendre { faux.filtre == NotificationManager.INTERRUPTION_FILTER_NONE }
        attendre { reglages().filtreNePasDeranger == NotificationManager.INTERRUPTION_FILTER_ALL }
        runBlocking { conteneur.etatScene.sortir() }
        attendre { faux.filtre == NotificationManager.INTERRUPTION_FILTER_ALL }
        attendre { reglages().filtreNePasDeranger == null }
    }

    @Test
    fun `une setlist de concert du jour propose la scene`() {
        val aujourdHui = LocalDate.of(2026, 12, 21)
        assertTrue(ControleurScene.proposerPourSetlist("concert", aujourdHui, aujourdHui))
        assertFalse(ControleurScene.proposerPourSetlist("concert", aujourdHui.plusDays(1), aujourdHui))
        assertFalse(ControleurScene.proposerPourSetlist("repetition", aujourdHui, aujourdHui))
        assertFalse(ControleurScene.proposerPourSetlist("concert", null, aujourdHui))
        assertEquals(LocalDate.of(2026, 12, 21), scene.aujourdHui(java.time.ZoneOffset.UTC))
        assertEquals(Instant.parse("2026-12-21T18:00:00Z"), horloges.maintenant)
    }
}
