package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import java.time.Instant

/**
 * Ce que le moteur de synchro demande au NAS (architecture §6.1). L'implémentation réelle est
 * [fr.partitions.noyau.reseau.ClientApi] ; les tests en donnent d'autres. Une erreur de l'API lève
 * [fr.partitions.noyau.reseau.ErreurApi], un NAS injoignable [fr.partitions.noyau.reseau.NasInjoignable].
 */
interface ApiSynchro {
    fun moi(): ReponseMoi
    fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage
    fun envoyer(requete: RequeteEnvoi): ReponseEnvoi
    fun modifierMoi(requete: RequeteMoi): ReponseMoi
}

/** Les horloges de la tablette (§6.4.4). */
interface Horloges {
    /** Heure murale de la tablette (peut être fausse : le NAS corrige avec `horloge_envoi`). */
    fun maintenant(): Instant

    /** `SystemClock.elapsedRealtime()` : temps écoulé depuis le démarrage, en ms. */
    fun ecouleMs(): Long

    /** `Settings.Global.BOOT_COUNT`, ou null si l'appareil ne le donne pas (pas d'`age_ms` alors). */
    fun boot(): Long?

    companion object {
        /** Horloges de la JVM (sans Android : pas de compteur de démarrages). */
        val SYSTEME = object : Horloges {
            private val debut = System.nanoTime()
            override fun maintenant(): Instant = Instant.now()
            override fun ecouleMs() = (System.nanoTime() - debut) / 1_000_000
            override fun boot(): Long? = null
        }
    }
}
