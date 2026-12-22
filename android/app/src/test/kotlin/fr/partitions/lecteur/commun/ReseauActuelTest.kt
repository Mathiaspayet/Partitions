package fr.partitions.lecteur.commun

import android.content.Context
import android.net.ConnectivityManager
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.ReseauEssai
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf

/** L'identifiant du réseau actif, que le client de l'API utilise pour refaire la preuve d'identité (§6.6). */
@RunWith(AndroidJUnit4::class)
class ReseauActuelTest {
    private val contexte = ApplicationProvider.getApplicationContext<Context>()
    private val connectivite = contexte.getSystemService(ConnectivityManager::class.java)

    @Test
    fun `l'identifiant est celui du reseau actif d'Android, null sans reseau`() {
        val reseau = ReseauActuel(contexte)
        val actif = connectivite.activeNetwork
        assertNotNull("Robolectric fournit un réseau actif par défaut", actif)
        assertEquals(actif!!.networkHandle.toString(), reseau.identifiant())
        shadowOf(connectivite).setDefaultNetworkActive(false)
        assertNull(reseau.identifiant())
    }

    @Test
    fun `donnees mobiles reconnues, jamais le Wi-Fi ni l'absence de reseau`() {
        val reseau = ReseauActuel(contexte)
        ReseauEssai.donneesMobiles()
        assertTrue("données mobiles ou partage de connexion", reseau.facture())
        ReseauEssai.wifi()
        assertFalse("Wi-Fi", reseau.facture())
        ReseauEssai.donneesMobiles()
        ReseauEssai.aucun()
        assertFalse("sans réseau, rien à économiser", reseau.facture())
    }

    @Test
    fun `le client de l'API du conteneur suit le reseau actif`() {
        val essai = ConteneurEssai.creer()
        try {
            val choix = essai.conteneur.clientApi.choix
            assertEquals(ReseauActuel(contexte).identifiant(), choix.reseau())
            shadowOf(connectivite).setDefaultNetworkActive(false)
            assertNull("sans réseau : l'adresse active et les preuves ne valent plus", choix.reseau())
        } finally {
            essai.fermer()
        }
    }
}
