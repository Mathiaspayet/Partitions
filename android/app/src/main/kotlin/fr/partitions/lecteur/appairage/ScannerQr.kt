package fr.partitions.lecteur.appairage

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Le bouton « Scanner le QR code » n'existe que si l'appareil a une caméra (§12.11 ; souvent pas les liseuses). */
fun aUneCamera(contexte: Context): Boolean = contexte.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)

/**
 * L'aperçu de la caméra qui lit le QR code de la page Tablettes du site (CameraX + ML Kit, embarqué :
 * pas besoin des services Google). Le premier lien `partitions://appairer…` lu est rendu par [surLien],
 * une seule fois. La permission CAMERA est demandée par l'écran, au moment où la personne touche le bouton.
 */
@Composable
fun ScannerQr(surLien: (String) -> Unit, modifier: Modifier = Modifier) {
    val contexte = LocalContext.current
    val cycle = LocalLifecycleOwner.current
    val lu = remember { AtomicBoolean(false) }
    val executeur = remember { Executors.newSingleThreadExecutor() }
    val lecteur = remember {
        BarcodeScanning.getClient(BarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build())
    }
    val vue = remember { PreviewView(contexte) }

    DisposableEffect(cycle) {
        val fournisseurFutur = ProcessCameraProvider.getInstance(contexte)
        var fournisseur: ProcessCameraProvider? = null
        fournisseurFutur.addListener({
            val f = runCatching { fournisseurFutur.get() }.getOrNull() ?: return@addListener
            fournisseur = f
            val apercu = Preview.Builder().build().also { it.surfaceProvider = vue.surfaceProvider }
            val analyse = ImageAnalysis.Builder().setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
            analyse.setAnalyzer(executeur) { image -> analyser(image, lecteur, lu, surLien) }
            try {
                f.unbindAll()
                f.bindToLifecycle(cycle, CameraSelector.DEFAULT_BACK_CAMERA, apercu, analyse)
            } catch (e: Exception) {
                // Pas de caméra arrière : on essaie celle de devant (tablettes à une seule caméra).
                try {
                    f.bindToLifecycle(cycle, CameraSelector.DEFAULT_FRONT_CAMERA, apercu, analyse)
                } catch (e2: Exception) {
                    // Aucune caméra utilisable : la saisie à la main reste possible.
                }
            }
        }, ContextCompat.getMainExecutor(contexte))
        onDispose {
            fournisseur?.unbindAll()
            lecteur.close()
            executeur.shutdown()
        }
    }
    AndroidView(factory = { vue }, modifier = modifier)
}

@SuppressLint("UnsafeOptInUsageError")
private fun analyser(
    image: androidx.camera.core.ImageProxy,
    lecteur: com.google.mlkit.vision.barcode.BarcodeScanner,
    lu: AtomicBoolean,
    surLien: (String) -> Unit,
) {
    val media = image.image
    if (media == null || lu.get()) {
        image.close()
        return
    }
    lecteur.process(InputImage.fromMediaImage(media, image.imageInfo.rotationDegrees))
        .addOnSuccessListener { codes ->
            val lien = codes.mapNotNull { it.rawValue }.firstOrNull { it.startsWith("partitions://", ignoreCase = true) }
            if (lien != null && lu.compareAndSet(false, true)) surLien(lien)
        }
        .addOnCompleteListener { image.close() }
}
