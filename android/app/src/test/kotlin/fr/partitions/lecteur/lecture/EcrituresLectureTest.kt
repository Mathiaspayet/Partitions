package fr.partitions.lecteur.lecture

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.ui.navigation.RouteLecture
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.filterIsInstance
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Les écritures du lecteur passent toutes par les écritures locales du socle (révision et
 * version_locale du noyau) : position de lecture (L11), ouverture, coupure, rotation, rognage, ordre.
 */
@RunWith(AndroidJUnit4::class)
class EcrituresLectureTest {
    private var essai: ConteneurEssai? = null

    @After
    fun fermer() {
        essai?.fermer()
    }

    private fun preparer(remplir: Boolean = true): ConteneurEssai =
        ConteneurEssai.creer().also {
            essai = it
            if (remplir) DonneesEssai.remplir(it.conteneur)
        }

    private suspend fun ChargementLecture.partieLue(): PartieLue =
        contenu(RouteLecture(partie = RADETZKY_CLARINETTE)).filterIsInstance<ContenuLecture.Partie>().first().partie

    @Test
    fun `la position est ecrite une seule fois apres le dernier changement, ou tout de suite en quittant`() = runBlocking {
        val e = preparer()
        val chargement = ChargementLecture(e.conteneur)
        val ecritures = EcrituresLecture(e.conteneur, delaiPositionMs = 300)
        assertEquals(1, chargement.dernierePosition(RADETZKY_CLARINETTE))
        ecritures.position(RADETZKY_CLARINETTE, 2)
        ecritures.position(RADETZKY_CLARINETTE, 0)
        assertEquals("rien d'écrit tant qu'on tourne les pages", 1, chargement.dernierePosition(RADETZKY_CLARINETTE))
        withTimeout(5_000) { while (chargement.dernierePosition(RADETZKY_CLARINETTE) != 0) delay(20) }

        ecritures.position(RADETZKY_CLARINETTE, 2)
        ecritures.enregistrerPosition()
        withTimeout(5_000) { while (chargement.dernierePosition(RADETZKY_CLARINETTE) != 2) delay(20) }
        // Rien en attente : une deuxième fermeture n'écrit rien de plus.
        ecritures.enregistrerPosition()
        assertEquals(2, chargement.dernierePosition(RADETZKY_CLARINETTE))
    }

    @Test
    fun `l'ouverture est notee pour les parties recentes`() = runBlocking {
        val e = preparer()
        EcrituresLecture(e.conteneur).ouverture(RADETZKY_CLARINETTE)
        val ouverture = withTimeout(5_000) {
            var trouvee = e.conteneur.base.ouvertures().toutes().firstOrNull { it.partie == RADETZKY_CLARINETTE }
            while (trouvee == null) {
                delay(20)
                trouvee = e.conteneur.base.ouvertures().toutes().firstOrNull { it.partie == RADETZKY_CLARINETTE }
            }
            trouvee
        }
        assertEquals("2026-12-21T18:00:00Z", ouverture.derniere)
    }

    @Test
    fun `coupure, rotation, rognage et ordre de lecture sont enregistres dans la Partie`() = runBlocking {
        val e = preparer()
        val chargement = ChargementLecture(e.conteneur)
        val ecritures = EcrituresLecture(e.conteneur)
        ecritures.coupure(RADETZKY_CLARINETTE, 0, 0.6123)
        ecritures.rotation(RADETZKY_CLARINETTE, 1, 90)
        ecritures.rognage(RADETZKY_CLARINETTE, 2, listOf(0.1, 0.123456, 0.9, 0.95))
        ecritures.ordreLecture(RADETZKY_CLARINETTE, listOf(0, 1, 0, 2))
        val p = withTimeout(5_000) {
            chargement.contenu(RouteLecture(partie = RADETZKY_CLARINETTE))
                .filterIsInstance<ContenuLecture.Partie>()
                .map { it.partie }
                .first { it.ordreLecture != null && it.reglages.getOrNull(2)?.rognage != null }
        }
        assertEquals(0.6123, p.reglages[0].coupure!!, 0.0)
        assertEquals(90, p.reglages[1].rotation)
        assertEquals("arrondi à 4 décimales", listOf(0.1, 0.1235, 0.9, 0.95), p.reglages[2].rognage)
        assertEquals(listOf(0, 1, 0, 2), p.ordreLecture)
        // Les autres réglages des pages ne bougent pas (rognage automatique gardé).
        assertEquals(p.reglages.size, chargement.partieLue().reglages.size)

        // « Rognage automatique » : le rognage manuel est effacé, l'automatique reprend.
        ecritures.rognage(RADETZKY_CLARINETTE, 2, null)
        ecritures.ordreLecture(RADETZKY_CLARINETTE, null)
        val q = withTimeout(5_000) {
            chargement.contenu(RouteLecture(partie = RADETZKY_CLARINETTE))
                .filterIsInstance<ContenuLecture.Partie>()
                .map { it.partie }
                .first { it.ordreLecture == null && it.reglages[2].rognage == null }
        }
        assertNull(q.reglages[2].rognage)
        assertEquals(0.6123, q.reglages[0].coupure!!, 0.0)
    }

    @Test
    fun `une ecriture impossible est signalee sans arreter la lecture`() = runBlocking {
        // Tablette pas encore appairée : les écritures locales refusent, le lecteur le dit simplement.
        val e = preparer(remplir = false)
        val signale = async(Dispatchers.Unconfined, start = CoroutineStart.UNDISPATCHED) {
            withTimeout(5_000) { e.conteneur.gardien.signalements.first() }
        }
        EcrituresLecture(e.conteneur).coupure(RADETZKY_CLARINETTE, 0, 0.5)
        val s = signale.await()
        assertTrue(s.texte, s.texte.startsWith("Le réglage n'a pas pu être enregistré sur la tablette."))
    }
}
