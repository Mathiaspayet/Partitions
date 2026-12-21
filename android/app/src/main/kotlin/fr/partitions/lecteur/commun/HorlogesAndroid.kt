package fr.partitions.lecteur.commun

import android.content.ContentResolver
import android.os.SystemClock
import android.provider.Settings
import fr.partitions.noyau.synchro.Horloges
import java.time.Clock
import java.time.Instant

/**
 * Les horloges de la tablette pour dater les changements (§6.4.4) : heure murale, temps écoulé depuis
 * le démarrage et compteur de démarrages (pour que le NAS calcule l'âge exact d'une annotation même
 * si l'heure de la tablette est fausse).
 */
class HorlogesAndroid(private val resolveur: ContentResolver, private val horloge: Clock = Clock.systemUTC()) : Horloges {
    override fun maintenant(): Instant = horloge.instant()

    override fun ecouleMs(): Long = SystemClock.elapsedRealtime()

    override fun boot(): Long? = runCatching { Settings.Global.getInt(resolveur, Settings.Global.BOOT_COUNT).toLong() }.getOrNull()
}
