package fr.partitions.lecteur.commun

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities

/**
 * Ce que l'appli demande à Android sur le réseau en cours : son [identifiant] et s'il est [facture].
 *
 * L'identifiant du réseau sur lequel la tablette est connectée (architecture §6.6), pour le client de
 * l'API du noyau (`ClientApi(reseau = …)`) : sur un autre réseau, la preuve d'identité du NAS est
 * refaite et l'adresse active oubliée, car la même adresse privée (192.168.1.x) peut y désigner un
 * tout autre appareil.
 *
 * C'est le numéro du réseau actif d'Android (`Network.networkHandle`) : il change à chaque nouvelle
 * connexion, même au même Wi-Fi, ce qui ne coûte qu'une preuve de plus. Null sans réseau ou si Android
 * refuse de le dire : c'est alors un « réseau » de plus, jamais une raison de garder l'ancienne preuve.
 */
class ReseauActuel(contexte: Context) {
    private val connectivite = contexte.applicationContext.getSystemService(ConnectivityManager::class.java)

    /**
     * Vrai si le réseau en cours est payé au volume pour Android : données mobiles d'un téléphone, partage
     * de connexion, Wi-Fi déclaré « facturé à l'usage ». Les partitions n'y attendent le Wi-Fi que si la
     * personne a coupé « Télécharger aussi en 4G et 5G » (§12.4). Faux sans réseau (il n'y a alors rien à économiser) ou si Android ne dit rien.
     */
    fun facture(): Boolean = runCatching {
        val c = connectivite ?: return false
        val capacites = c.getNetworkCapabilities(c.activeNetwork ?: return false) ?: return false
        !capacites.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
    }.getOrDefault(false)

    fun identifiant(): String? = runCatching { connectivite?.activeNetwork?.networkHandle?.toString() }.getOrNull()
}
