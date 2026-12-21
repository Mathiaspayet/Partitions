package fr.partitions.lecteur.imports

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.platform.LocalContext
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Le scanner de documents de Google (ML Kit Document Scanner, §12.11) : cadrage automatique,
 * redressement, filtre, import depuis la galerie, résultat en PDF. Il n'a pas besoin de la permission
 * CAMERA (c'est Google Play qui prend la photo). Le bouton « Scanner » n'apparaît que si la tablette
 * a les services Google Play ET un appareil photo (pas sur une liseuse Onyx sans Google, par exemple).
 */
object Scanner {
    fun disponible(contexte: Context): Boolean = runCatching {
        contexte.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY) &&
            GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(contexte) == ConnectionResult.SUCCESS
    }.getOrDefault(false)

    /** Nom donné au PDF scanné : « Scan du 21-12-2026 à 18h05.pdf » (heure de la tablette). */
    fun nomDuScan(quand: ZonedDateTime = ZonedDateTime.now(ZoneId.systemDefault())): String =
        "Scan du " + DateTimeFormatter.ofPattern("dd-MM-yyyy 'à' HH'h'mm", Locale.FRANCE).format(quand) + ".pdf"

    internal val options: GmsDocumentScannerOptions
        get() = GmsDocumentScannerOptions.Builder()
            .setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_BASE_WITH_FILTER)
            .setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_PDF)
            .setGalleryImportAllowed(true)
            .build()
}

private fun Context.activite(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activite()
    else -> null
}

/**
 * Prépare le scanner. Renvoie l'action à lancer au toucher de « Scanner » : `surPdf` reçoit l'adresse
 * du PDF scanné (à copier aussitôt), `surEchec` un message si le scanner n'a pas pu s'ouvrir.
 * Annuler le scan ne fait rien.
 */
@Composable
fun rememberScanner(surPdf: (Uri) -> Unit, surEchec: (String) -> Unit): () -> Unit {
    val contexte = LocalContext.current
    val pdf = rememberUpdatedState(surPdf)
    val echec = rememberUpdatedState(surEchec)
    val lanceur = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { resultat ->
        if (resultat.resultCode != Activity.RESULT_OK) return@rememberLauncherForActivityResult
        val uri = runCatching { GmsDocumentScanningResult.fromActivityResultIntent(resultat.data)?.pdf?.uri }.getOrNull()
        if (uri != null) pdf.value(uri) else echec.value("Le scan n'a rien donné. Vous pouvez recommencer.")
    }
    return remember(contexte) {
        {
            val activite = contexte.activite()
            if (activite == null) {
                echec.value("Le scanner n'a pas pu s'ouvrir. Vous pouvez importer une photo avec « Importer des fichiers ».")
            } else {
                runCatching {
                    GmsDocumentScanning.getClient(Scanner.options).getStartScanIntent(activite)
                        .addOnSuccessListener { envoyeur -> lanceur.launch(IntentSenderRequest.Builder(envoyeur).build()) }
                        .addOnFailureListener {
                            echec.value("Le scanner n'a pas pu s'ouvrir (Google Play doit peut-être le télécharger : réessayez avec le Wi-Fi). Vous pouvez aussi importer une photo.")
                        }
                }.onFailure {
                    echec.value("Le scanner n'a pas pu s'ouvrir. Vous pouvez importer une photo avec « Importer des fichiers ».")
                }
            }
        }
    }
}
