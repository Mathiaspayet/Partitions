package fr.partitions.lecteur.commun

import android.content.Context
import android.net.ConnectivityManager

/**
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

    fun identifiant(): String? = runCatching { connectivite?.activeNetwork?.networkHandle?.toString() }.getOrNull()
}
