package fr.partitions.lecteur.commun

import android.content.Intent
import android.net.Uri
import android.os.Build
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Des fichiers partagés vers l'appli (« Partager » d'une autre appli, §12.11). */
data class PartageRecu(val fichiers: List<Uri>, val typeMime: String?)

/** Ce que l'appli accepte de recevoir (le manifeste déclare les mêmes types). */
val TYPES_ACCEPTES = listOf("application/pdf", "image/jpeg", "image/png", "image/heic")

/** Lit un intent ACTION_SEND ou ACTION_SEND_MULTIPLE ; null s'il n'y a rien d'utilisable. */
fun lirePartage(intent: Intent?): PartageRecu? {
    if (intent == null) return null
    val fichiers: List<Uri> = when (intent.action) {
        Intent.ACTION_SEND -> listOfNotNull(uriUnique(intent))
        Intent.ACTION_SEND_MULTIPLE -> urisMultiples(intent)
        else -> return null
    }
    if (fichiers.isEmpty()) return null
    return PartageRecu(fichiers, intent.type)
}

@Suppress("DEPRECATION")
private fun uriUnique(intent: Intent): Uri? =
    if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
    else intent.getParcelableExtra(Intent.EXTRA_STREAM)

@Suppress("DEPRECATION")
private fun urisMultiples(intent: Intent): List<Uri> =
    (if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
    else intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)).orEmpty()

/** Lien d'appairage `partitions://appairer?…` (QR code ou lien envoyé) ; null sinon. */
fun lireLienAppairage(intent: Intent?): String? {
    val donnees = intent?.data ?: return null
    if (intent.action != Intent.ACTION_VIEW) return null
    return if (donnees.scheme == "partitions" && donnees.host == "appairer") donnees.toString() else null
}

/**
 * Les partages reçus en attente de traitement : l'activité les DÉPOSE, le module `imports` les
 * PREND (copie dans `filesDir/envois`, ligne EnvoiImport). Rien ne se perd si l'écran n'est pas prêt.
 */
class Partages {
    private val attente = MutableStateFlow<List<PartageRecu>>(emptyList())

    val enAttente: StateFlow<List<PartageRecu>> = attente.asStateFlow()

    fun deposer(partage: PartageRecu) {
        attente.value = attente.value + partage
    }

    /** Prend tous les partages en attente (ils ne sont rendus qu'une fois). */
    fun prendre(): List<PartageRecu> {
        while (true) {
            val actuels = attente.value
            if (attente.compareAndSet(actuels, emptyList())) return actuels
        }
    }
}
