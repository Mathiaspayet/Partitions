package fr.partitions.lecteur.synchro

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.bibliotheque.EcranBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.bibliotheque.NavigateurEnregistreur
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.setlists.EcranSetlists
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.reseau.NasInjoignable
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.time.LocalDate
import java.time.ZoneId

/** Tirer l'écran vers le bas (§12.3) lance une vraie synchronisation, sur tablette comme sur liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class TirerPourSynchroniserTest(private val profil: ProfilsCapture) {
    @get:Rule
    val regle = RegleCapture(profil)

    private val compose get() = regle.compose
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(profil = profil.profil, horloges = horloges)
    private val c get() = essai.conteneur
    private val nas = FauxNas(horloges.maintenant)
    private val montage = MontageEssai()
    private val navigateur = NavigateurEnregistreur()

    @Before
    fun preparer() {
        nas.brancher(c)
        nas.remplir(LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault()))
        runBlocking {
            c.reglages.modifier { it.copy(perimetre = Perimetres.TOUT, premierLancementTermine = true) }
            c.declencheursSynchro.appairage.appairer(nas.adresse(), "abcd-2345")
        }
        nas.requetes.clear()
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        nas.close()
        essai.fermer()
    }

    private fun afficher(ecran: @Composable () -> Unit) {
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides c) {
                    Box(Modifier.fillMaxSize()) {
                        ecran()
                        MessagesPassagers(Modifier.align(Alignment.BottomCenter))
                    }
                }
            }
        }
        compose.waitUntil(10_000) { compose.onAllNodesWithTag("tirer").fetchSemanticsNodes().isNotEmpty() }
    }

    private fun tirer() = compose.onNodeWithTag("tirer").performTouchInput { swipeDown(startY = height * 0.3f, endY = height * 0.9f) }

    private fun repere() = compose.onAllNodesWithTag("tirer:repere", useUnmergedTree = true).fetchSemanticsNodes().size

    @Test
    fun `l accueil tire vers le bas - les partitions arrivent, puis le repere s efface`() {
        afficher { EcranBibliotheque(navigateur) }
        compose.mainClock.autoAdvance = false
        tirer()
        compose.mainClock.advanceTimeBy(300)
        assertEquals("on voit que le geste est compris", 1, repere())
        if (profil == ProfilsCapture.LISEUSE) {
            assertEquals(1, compose.onAllNodesWithText("Synchronisation…").fetchSemanticsNodes().size)
        }
        compose.mainClock.autoAdvance = true
        compose.waitUntil(10_000) { repere() == 0 }
        assertNotNull(c.depot.ligne(FauxNas.partie(1, "clarinette")))
        assertTrue(nas.chemins().any { it.startsWith("/fichiers/") })
        assertTrue("tout va bien : aucun message", compose.onAllNodesWithTag("message-passager").fetchSemanticsNodes().isEmpty())
        if (profil == ProfilsCapture.LISEUSE) {
            // Second geste, accueil déjà rempli : seul le repère s'ajoute à l'écran.
            compose.waitUntil(10_000) { compose.onAllNodesWithTag("accueil").fetchSemanticsNodes().isNotEmpty() }
            compose.mainClock.autoAdvance = false
            tirer()
            compose.mainClock.advanceTimeBy(300)
            assertEquals(1, repere())
            regle.photographier("tirer-synchroniser")
            compose.mainClock.autoAdvance = true
            compose.waitUntil(10_000) { repere() == 0 }
        }
    }

    @Test
    fun `un ecran vide se tire aussi, et un NAS eteint se dit`() {
        afficher { EcranSetlists(navigateur) }
        nas.close()
        tirer()
        compose.mainClock.autoAdvance = false
        compose.mainClock.advanceTimeBy(1_500)
        compose.waitForIdle()
        assertEquals(1, compose.onAllNodesWithText(NasInjoignable.TEXTE).fetchSemanticsNodes().size)
        regle.photographier("message-passager")
        compose.mainClock.autoAdvance = true
        compose.waitUntil(10_000) { compose.onAllNodesWithTag("message-passager").fetchSemanticsNodes().isEmpty() }
    }

    @Test
    fun `en scene, tirer ne fait rien`() {
        runBlocking { c.etatScene.entrer() }
        afficher { EcranBibliotheque(navigateur) }
        tirer()
        compose.waitForIdle()
        assertEquals(0, repere())
        assertEquals(emptyList<String>(), nas.chemins())
    }

    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun profils() = ProfilsCapture.parametres()
    }
}
