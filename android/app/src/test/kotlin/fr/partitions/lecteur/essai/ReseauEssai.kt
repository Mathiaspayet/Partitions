package fr.partitions.lecteur.essai

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.test.core.app.ApplicationProvider
import org.robolectric.Shadows.shadowOf
import org.robolectric.shadows.ShadowNetworkCapabilities

/**
 * Le réseau qu'Android annonce pendant un test : un Wi-Fi (posé par [ConteneurEssai.creer]) ou des données
 * mobiles. Sans cela, Robolectric annonce un réseau sans la capacité « pas facturé à l'usage », c'est-à-dire
 * des données mobiles, où aucune partition ne se télécharge sans qu'on l'ait demandé (§12.4).
 */
object ReseauEssai {
    fun wifi() = annoncer(facture = false)

    fun donneesMobiles() = annoncer(facture = true)

    fun aucun() = shadowOf(connectivite()).setDefaultNetworkActive(false)

    private fun connectivite() = ApplicationProvider.getApplicationContext<Context>().getSystemService(ConnectivityManager::class.java)

    private fun annoncer(facture: Boolean) {
        val connectivite = connectivite()
        val capacites = ShadowNetworkCapabilities.newInstance()
        if (!facture) shadowOf(capacites).addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
        shadowOf(connectivite).setNetworkCapabilities(connectivite.activeNetwork, capacites)
    }
}
