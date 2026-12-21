package fr.partitions.lecteur.appairage

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.synchro.FauxNas
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.appairage.PolitiqueAdresses
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import java.time.Instant

/**
 * L'appairage (§6.6, §12.11) : lien `partitions://appairer` qui pré-remplit, complétion de l'adresse
 * (« 192.168.1.10:8050 » → « http://192.168.1.10:8050 »), code faux, NAS éteint, adresse refusée,
 * deuxième adresse du lien, et le formulaire lui-même contre le faux NAS.
 */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land")
class ServiceAppairageTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer()
    private val c get() = essai.conteneur
    private val nas = FauxNas(Instant.parse("2026-12-21T18:00:00Z"))
    private val service get() = c.declencheursSynchro.appairage

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    @Test
    fun `l adresse tapee sans http est completee`() {
        assertEquals("http://192.168.1.10:8050", PolitiqueAdresses.normaliser("192.168.1.10:8050"))
        assertEquals("http://192.168.1.10:8050", PolitiqueAdresses.normaliser("  http://192.168.1.10:8050/ "))
        assertEquals("https://partitions.exemple.fr", PolitiqueAdresses.normaliser("https://partitions.exemple.fr"))
    }

    @Test
    fun `un lien d appairage pre-remplit l adresse et le code`() {
        val lien = Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050", "https://partitions.exemple.fr"))
        val pre = service.lireLien(lien)!!
        assertEquals("http://192.168.1.10:8050", pre.adresse)
        assertEquals("ABCD-2345", pre.code)
        assertEquals(listOf("http://192.168.1.10:8050", "https://partitions.exemple.fr"), pre.adresses)
        assertNull(pre.message)
        assertNull(service.lireLien(null))
    }

    @Test
    fun `un lien illisible ou sans adresse utilisable le dit`() {
        assertEquals(ServiceAppairage.TEXTE_LIEN_ILLISIBLE, service.lireLien("partitions://autre-chose")!!.message)
        val public = service.lireLien(Appairage.lienQr("ABCD2345", listOf("http://8.8.8.8:8050")))!!
        assertEquals(ServiceAppairage.TEXTE_LIEN_SANS_ADRESSE, public.message)
        assertEquals("ABCD-2345", public.code)
    }

    @Test
    fun `adresse refusee par la politique reelle, code mal forme`() {
        // Client réel (pas de faux NAS) : une adresse http publique est refusée avant tout envoi.
        val refus = runBlocking { service.appairer("8.8.8.8:8050", "ABCD-2345") }
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_ADRESSE_REFUSEE), refus)
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_CODE_MAL_FORME), runBlocking { service.appairer("192.168.1.10:8050", "AB") })
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_ADRESSE_MAL_FORMEE), runBlocking { service.appairer("", "ABCD-2345") })
        assertNull(c.coffre.jeton())
    }

    @Test
    fun `code faux, le message du catalogue, rien n est enregistre`() {
        nas.brancher(c)
        val r = runBlocking { service.appairer(nas.adresse(), "WXYZ-2345") }
        assertEquals(ServiceAppairage.Resultat.Echec("Ce code n'est pas le bon. Vérifiez le code affiché sur le site, puis saisissez-le de nouveau."), r)
        assertNull(c.coffre.jeton())
        assertNull(c.depot.etat().utilisateur)
    }

    @Test
    fun `NAS eteint, puis deuxieme adresse du lien`() {
        nas.brancher(c)
        val ferme = "127.0.0.1:1"
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_NAS_INJOIGNABLE), runBlocking { service.appairer(ferme, "ABCD-2345") })
        val r = runBlocking { service.appairer(ferme, "abcd 2345", autresAdresses = listOf(nas.adresse())) }
        assertTrue(r is ServiceAppairage.Resultat.Reussi)
        assertEquals(nas.jeton, c.coffre.jeton())
        assertEquals(nas.appareil, runBlocking { c.reglages.actuels().appareilUuid })
        assertEquals("Tablette de Camille", runBlocking { c.reglages.actuels().appareilNom })
    }

    @Test
    fun `le formulaire pre-rempli par le lien relie la tablette`() {
        nas.brancher(c)
        val lien = Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050"))
        var reussi: ServiceAppairage.Resultat.Reussi? = null
        compose.setContent {
            ThemePartitions(c.reglagesActuels.value.profilEcran) {
                CompositionLocalProvider(LocalConteneur provides c) { ContenuAppairage(lien = lien, surReussite = { reussi = it }) }
            }
        }
        compose.onNodeWithTag("appairage:adresse").assert(hasText("http://192.168.1.10:8050"))
        compose.onNodeWithTag("appairage:code").assert(hasText("ABCD-2345"))
        // L'adresse du faux NAS, tapée sans « http:// ».
        compose.onNodeWithTag("appairage:adresse").performTextReplacement(nas.adresse().removePrefix("http://"))
        compose.onNodeWithText("Relier la tablette").performClick()
        compose.waitUntil(5_000) { reussi != null }
        assertEquals("Camille", reussi!!.nomAffiche)
        compose.onNodeWithText("Tablette reliée", substring = true).assertIsDisplayed()
    }
}
