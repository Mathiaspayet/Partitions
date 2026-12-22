package fr.partitions.lecteur.integration

import okhttp3.Interceptor
import okhttp3.Response
import java.net.ConnectException
import java.util.concurrent.atomic.AtomicInteger

/**
 * Le Wi-Fi de la tablette, dans l'essai : on peut le « couper » (la tablette sort de la maison, le NAS
 * est éteint). Toute requête vers le NAS échoue alors comme une connexion impossible. Les compteurs
 * prouvent qu'aucune lecture ni annotation n'a eu besoin du réseau.
 */
class ReseauSimule : Interceptor {
    @Volatile var coupe = false
        private set

    /** Requêtes parties pendant que le réseau était coupé (essais de synchro automatiques), refusées. */
    val refusees = AtomicInteger()

    /** Requêtes qui ont atteint le NAS. */
    val abouties = AtomicInteger()

    fun couper() {
        coupe = true
    }

    fun retablir() {
        coupe = false
    }

    override fun intercept(chain: Interceptor.Chain): Response {
        if (coupe) {
            refusees.incrementAndGet()
            throw ConnectException("Réseau coupé (essai) : ${chain.request().url.encodedPath}")
        }
        abouties.incrementAndGet()
        return chain.proceed(chain.request())
    }
}
