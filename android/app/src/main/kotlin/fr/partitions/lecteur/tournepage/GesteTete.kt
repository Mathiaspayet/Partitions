package fr.partitions.lecteur.tournepage

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.util.Size
import androidx.annotation.OptIn
import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.face.FaceDetection
import com.google.mlkit.vision.face.FaceDetector
import com.google.mlkit.vision.face.FaceDetectorOptions
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.tournepage.DetecteurGesteTete
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * Le geste de la tête (T4, §12.7), côté Android : il reçoit l'angle de la tête mesuré par ML Kit sur
 * chaque image de la caméra frontale et le passe à la machine à états du noyau
 * ([DetecteurGesteTete]). Sans caméra : les tests lui donnent directement des suites d'angles.
 *
 * - au plus 10 images par seconde ([accepter] écarte les autres avant toute analyse) ;
 * - ML Kit mesure `headEulerAngleY`, positif quand le visage tourne vers la droite de l'IMAGE ; la
 *   caméra frontale voit la personne de face, donc sa droite à elle est à gauche de l'image :
 *   angle de la personne = −angle ML Kit ([inverser] corrige un appareil qui ferait autrement) ;
 * - tête tournée à droite = page suivante, à gauche = page précédente.
 */
class AnalyseurGesteTete(
    private val surGeste: (ActionLecture) -> Unit,
    private val inverser: Boolean = false,
    private val detecteur: DetecteurGesteTete = DetecteurGesteTete(),
) {
    companion object {
        /** 10 images par seconde au plus. */
        const val INTERVALLE_MIN_MS = 100L
    }

    private var derniereAcceptee: Long? = null

    /** Faut-il analyser l'image prise à `tMs` ? Non si la précédente date de moins de 100 ms. */
    @Synchronized
    fun accepter(tMs: Long): Boolean {
        val precedente = derniereAcceptee
        if (precedente != null && tMs - precedente < INTERVALLE_MIN_MS && tMs >= precedente) return false
        derniereAcceptee = tMs
        return true
    }

    /** Résultat de l'analyse d'une image : angle Y du visage principal en degrés (null : aucun visage). */
    @Synchronized
    fun resultat(tMs: Long, angleMlKit: Float?) {
        val angle = angleMlKit?.let { if (inverser) it.toDouble() else -it.toDouble() }
        when (detecteur.echantillon(tMs, angle)) {
            DetecteurGesteTete.DROITE -> surGeste(ActionLecture.SUIVANTE)
            DetecteurGesteTete.GAUCHE -> surGeste(ActionLecture.PRECEDENTE)
        }
    }
}

/** Réglage du module : inverser la droite et la gauche du geste de tête. */
const val CLE_TETE_INVERSE = "tournepage.tete_inverse"

/** La tablette a-t-elle une caméra frontale ? (T4 n'est proposé que dans ce cas.) */
fun aCameraFrontale(contexte: Context): Boolean =
    contexte.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_FRONT)

/** L'accès à la caméra a-t-il été accordé ? (Il n'est demandé que dans les réglages, jamais en scène.) */
fun cameraAutorisee(contexte: Context): Boolean =
    ContextCompat.checkSelfPermission(contexte, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

/**
 * La caméra frontale et ML Kit, branchés sur le cycle de vie du lecteur (§12.7) : CameraX
 * `ImageAnalysis` 640 × 480, `STRATEGY_KEEP_ONLY_LATEST`, ML Kit `face-detection` embarqué en
 * `PERFORMANCE_MODE_FAST`, sans repères ni classification. Aucune image n'est écrite : chaque image
 * est fermée aussitôt analysée.
 */
class CameraGesteTete(
    private val contexte: Context,
    private val analyseur: AnalyseurGesteTete,
    private val journal: (String) -> Unit,
) {
    private val fil: ExecutorService = Executors.newSingleThreadExecutor()
    private val detecteurVisages: FaceDetector = FaceDetection.getClient(
        FaceDetectorOptions.Builder()
            .setPerformanceMode(FaceDetectorOptions.PERFORMANCE_MODE_FAST)
            .setLandmarkMode(FaceDetectorOptions.LANDMARK_MODE_NONE)
            .setClassificationMode(FaceDetectorOptions.CLASSIFICATION_MODE_NONE)
            .setContourMode(FaceDetectorOptions.CONTOUR_MODE_NONE)
            .build(),
    )
    private var fournisseur: ProcessCameraProvider? = null
    private var analyse: ImageAnalysis? = null
    private var arrete = false

    /** Démarre la caméra ; `surDemarree(vrai)` quand elle tourne, `surDemarree(faux)` si elle ne peut pas. */
    fun demarrer(cycle: LifecycleOwner, surDemarree: (Boolean) -> Unit) {
        val futur = ProcessCameraProvider.getInstance(contexte)
        futur.addListener({
            if (arrete) return@addListener
            try {
                val f = futur.get()
                val a = ImageAnalysis.Builder()
                    .setResolutionSelector(
                        ResolutionSelector.Builder()
                            .setResolutionStrategy(ResolutionStrategy(Size(640, 480), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER))
                            .build(),
                    )
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                a.setAnalyzer(fil) { image -> analyser(image) }
                f.unbindAll()
                f.bindToLifecycle(cycle, CameraSelector.DEFAULT_FRONT_CAMERA, a)
                fournisseur = f
                analyse = a
                surDemarree(true)
            } catch (e: Exception) {
                journal("Geste de tête : caméra frontale indisponible (${e.message}).")
                surDemarree(false)
            }
        }, ContextCompat.getMainExecutor(contexte))
    }

    @OptIn(ExperimentalGetImage::class)
    private fun analyser(image: ImageProxy) {
        val tMs = image.imageInfo.timestamp / 1_000_000
        val media = image.image
        if (media == null || !analyseur.accepter(tMs)) {
            image.close()
            return
        }
        val entree = InputImage.fromMediaImage(media, image.imageInfo.rotationDegrees)
        detecteurVisages.process(entree)
            .addOnSuccessListener { visages ->
                // Le visage le plus grand est celui de la personne qui joue.
                val principal = visages.maxByOrNull { it.boundingBox.width() * it.boundingBox.height() }
                analyseur.resultat(tMs, principal?.headEulerAngleY)
            }
            .addOnFailureListener { e -> journal("Geste de tête : analyse impossible (${e.message}).") }
            .addOnCompleteListener { image.close() }
    }

    fun arreter() {
        arrete = true
        analyse?.clearAnalyzer()
        analyse?.let { a -> fournisseur?.unbind(a) }
        detecteurVisages.close()
        fil.shutdown()
    }
}

/**
 * Le geste de tête dans le lecteur : rien si l'option est coupée, sans caméra frontale ou sans
 * autorisation (jamais demandée ici). Sinon la caméra tourne tant que le lecteur est affiché et une
 * pastille « Caméra active » le dit. Les gestes partent sur le bus (source GESTE_TETE).
 */
@Composable
fun GesteTeteLecteur(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    if (!reglages.gesteTete || !aCameraFrontale(contexte) || !cameraAutorisee(contexte)) return
    val inverse by remember(conteneur) { conteneur.reglages.fluxModule(CLE_TETE_INVERSE, "non") }.collectAsStateWithLifecycle("non")
    val cycle = LocalLifecycleOwner.current
    var active by remember { mutableStateOf(false) }
    DisposableEffect(cycle, inverse) {
        val camera = cameraPourLecteur(conteneur, contexte, inverse == "oui")
        camera.demarrer(cycle) { active = it }
        onDispose {
            camera.arreter()
            active = false
        }
    }
    if (active) PastilleCamera(modifier)
}

private fun cameraPourLecteur(conteneur: Conteneur, contexte: Context, inverse: Boolean): CameraGesteTete {
    val analyseur = AnalyseurGesteTete(
        surGeste = { action ->
            // Le résultat de ML Kit arrive sur le fil principal : l'émission ne bloque jamais.
            conteneur.bus.emettre(CommandeLecture(action, SourceCommande.GESTE_TETE))
        },
        inverser = inverse,
    )
    return CameraGesteTete(contexte, analyseur) { conteneur.journal("attention", it) }
}

/** Pastille « Caméra active » : un point rouge et le texte, discrets, tant que la caméra regarde. */
@Composable
fun PastilleCamera(modifier: Modifier = Modifier) {
    val point = if (estEink) Color.Black else Color(0xFFC62828)
    Row(
        modifier
            .testTag("pastille-camera")
            .background(MaterialTheme.colorScheme.surface.copy(alpha = 0.9f), MaterialTheme.shapes.small)
            .padding(horizontal = 8.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(Modifier.size(10.dp).background(point, CircleShape))
        Text(stringResource(R.string.tournepage_camera_active), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurface)
    }
}
