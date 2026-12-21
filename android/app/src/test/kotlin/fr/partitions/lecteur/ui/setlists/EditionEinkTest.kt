package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.bibliotheque.NavigateurEnregistreur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** L'éditeur de setlist sur liseuse e-ink : pas de glisser, des boutons ▲ ▼, des onglets. */
@RunWith(AndroidJUnit4::class)
class EditionEinkTest {
    @get:Rule
    val regle = RegleCapture(ProfilsCapture.LISEUSE)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(ProfilsCapture.LISEUSE.profil)
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
    }

    private fun tag(t: String) = compose.onNodeWithTag(t, useUnmergedTree = true)

    private fun attendreTag(t: String) = compose.waitUntil(10_000) { compose.onAllNodesWithTag(t, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }

    @Test
    fun `monter, descendre, enchainer, retirer puis enregistrer`() {
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), navigateur) }
            }
        }
        attendreTag("descendre:e1")
        assertTrue("pas de poignée à glisser en e-ink", compose.onAllNodesWithTag("poignee:e1", useUnmergedTree = true).fetchSemanticsNodes().isEmpty())
        val avant = essai.conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale
        tag("descendre:e1").performClick()
        tag("monter:e4").performClick()
        tag("enchainer:e2").performClick()
        tag("retirer:e5").performClick()
        // Le formulaire est dans l'autre onglet.
        tag("onglet-infos").performClick()
        attendreTag("champ-lieu")
        compose.onNodeWithText("Répétition").performClick()
        tag("enregistrer").performClick()
        compose.waitUntil(10_000) { navigateur.retours == 1 }
        val d = runBlocking { essai.conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!.donnees }
        assertEquals(listOf("e2", "e1", "e4", "e3", "e6", "e7"), d.elements.map { it.cle })
        assertEquals(true, d.elements[0].enchainer)
        assertEquals("repetition", d.type)
        assertEquals(avant + 1, essai.conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale)
    }
}
