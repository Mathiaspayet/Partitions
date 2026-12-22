package fr.partitions.lecteur.lecture

import android.content.ComponentCallbacks2
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.printToString
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * L2 : tourner la page est immédiat, même juste après un passage dans une autre appli ou une mise en
 * veille. Quand l'appli n'est plus visible, Android lui demande de rendre de la mémoire
 * (`onTrimMemory(TRIM_MEMORY_UI_HIDDEN)`) : le cache des images est vidé, sauf l'écran affiché (§12.5).
 * Au retour au premier plan, le lecteur prépare de nouveau les écrans voisins, sans rien republier.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class RetourPremierPlanTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur

    /** Témoin du nettoyage e-ink : combien de pages tournées. */
    private class Temoin : Rafraichisseur {
        var pages = 0
        override fun pageTournee(vue: View) {
            pages++
        }
        override fun menuFerme(vue: View) = Unit
        override fun nettoyer(vue: View) = Unit
    }

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(conteneur)
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun attendre(condition: SemanticsMatcher) {
        try {
            compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }
        } catch (e: Throwable) {
            println("Arbre de l'écran au moment de l'échec : " + compose.onRoot(useUnmergedTree = true).printToString())
            throw e
        }
    }

    /** Attend que [valeur] ne bouge plus pendant 300 ms (les rendus en cours sont finis), et la renvoie. */
    private fun stable(valeur: () -> Int): Int {
        var derniere = -1
        var depuis = System.currentTimeMillis()
        val limite = depuis + 20_000
        while (System.currentTimeMillis() < limite) {
            compose.waitForIdle()
            val v = valeur()
            if (v != derniere) {
                derniere = v
                depuis = System.currentTimeMillis()
            } else if (System.currentTimeMillis() - depuis > 300) {
                return v
            }
            Thread.sleep(20)
        }
        return derniere
    }

    @Test
    fun `apres un passage en arriere-plan, la page suivante est de nouveau prete au retour`() {
        val temoin = Temoin()
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(RouteLecture(partie = RADETZKY_CLARINETTE), NavigateurInerte, temoin) }
            }
        }
        attendre(hasTestTag("repere") and hasText("p. 2/3"))
        val rendu = RenduPages.pour(conteneur)
        // Écran affiché, suivant et précédent : tous prêts.
        val pret = stable { rendu.cache.nombre }
        assertTrue("au moins l'écran affiché et un voisin en cache ($pret)", pret >= 2)

        // L'appli passe derrière (accordeur, bouton marche) : Android demande de rendre la mémoire.
        compose.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
        @Suppress("DEPRECATION")
        ApplicationProvider.getApplicationContext<AppliPartitions>().onTrimMemory(ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN)
        val apresVidage = rendu.cache.nombre
        assertTrue("le cache a été vidé, sauf l'écran affiché ($apresVidage sur $pret)", apresVidage < pret)

        // Retour au premier plan : les voisins sont préparés de nouveau, sans page tournée ni nettoyage e-ink.
        compose.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
        compose.waitUntil(10_000) { rendu.cache.nombre >= pret }
        assertEquals("le retour au premier plan ne compte pas un nettoyage e-ink", 0, temoin.pages)
        attendre(hasTestTag("repere") and hasText("p. 2/3"))

        // La pédale : la page suivante était prête, aucun rendu n'est fait pour la tourner.
        val rendusAvant = stable { rendu.rendusFaits }
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)))
        attendre(hasTestTag("repere") and hasText("p. 3/3"))
        assertEquals("la page suivante était déjà rendue (L2)", rendusAvant, rendu.rendusFaits)
        assertEquals(1, temoin.pages)
    }
}
