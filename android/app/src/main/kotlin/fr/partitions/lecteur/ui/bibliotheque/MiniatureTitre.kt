package fr.partitions.lecteur.ui.bibliotheque

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import java.io.File
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Les miniatures déjà lues : rien n'est relu du disque à chaque affichage. Une image de 560 × 728 montrée sur 80 dp
 * est lue deux ou quatre fois plus petite, et sur deux octets par point (une page est noire et blanche) : une longue liste
 * défile sans à-coup, et une tablette garde en mémoire plusieurs écrans de vignettes.
 */
internal object CacheMiniatures {
    private val cache = object : LruCache<String, ImageBitmap>((Runtime.getRuntime().maxMemory() / 8).coerceIn(8L shl 20, 32L shl 20).toInt()) {
        override fun sizeOf(key: String, value: ImageBitmap) = value.asAndroidBitmap().allocationByteCount
    }

    private val REDUCTIONS = listOf(1, 2, 4)

    /** La nouvelle miniature, sinon l'ancienne vignette ; null si aucune n'est encore arrivée. */
    fun charger(dossiers: Dossiers, sha256: String, largeur: Int): ImageBitmap? =
        lire(dossiers.miniatureTitre(sha256), largeur) ?: lire(dossiers.miniature(sha256), largeur)

    /** La même, seulement si elle est déjà en mémoire. */
    fun dejaLue(dossiers: Dossiers, sha256: String, largeur: Int): ImageBitmap? =
        dossiers.miniatureTitre(sha256).takeIf { it.isFile }?.let { enMemoire(cle(it), largeur) }

    private fun cle(fichier: File) = "${fichier.absolutePath}:${fichier.lastModified()}"

    /**
     * La plus petite déjà lue qui suffit : trop grande, elle convient aussi (la liste et la feuille du morceau la partagent),
     * mais réduite d'un coup, les lignes d'une portée y sont inégales.
     */
    private fun enMemoire(cle: String, largeur: Int): ImageBitmap? =
        REDUCTIONS.asReversed().firstNotNullOfOrNull { reduction -> cache.get("$cle:$reduction")?.takeIf { it.width >= largeur || reduction == 1 } }

    private fun lire(fichier: File, largeur: Int): ImageBitmap? {
        if (!fichier.isFile) return null
        val cle = cle(fichier)
        enMemoire(cle, largeur)?.let { return it }
        return runCatching {
            val chemin = fichier.absolutePath
            val mesure = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(chemin, mesure)
            val reduction = REDUCTIONS.lastOrNull { mesure.outWidth / it >= largeur } ?: 1
            val options = BitmapFactory.Options().apply {
                inSampleSize = reduction
                inPreferredConfig = Bitmap.Config.RGB_565
            }
            BitmapFactory.decodeFile(chemin, options)?.asImageBitmap()?.also { cache.put("$cle:$reduction", it) }
        }.getOrNull()
    }
}

/** Au-delà, la page s'affiche avec ce qui est lu : le reste apparaît en douceur. */
private const val PATIENCE_MS = 700L

/** Sur liseuse on patiente davantage : une page qui se complète après coup y est un rafraîchissement de plus. */
private const val PATIENCE_LISEUSE_MS = 3_000L

/**
 * Vrai quand les miniatures de la première page sont en mémoire : à montrer à ce moment-là seulement, pour que la page
 * arrive entière, sans feuilles blanches qui se remplissent ensuite. Décidé une fois pour toutes : une recherche ou une
 * synchro ne vide jamais la page ouverte. `sha256` n'est donc lu qu'à l'ouverture, et sans abonnement : il dépend de l'endroit
 * où en est la liste, et chaque rang qui défile redessinerait tout ce qui est à l'écran.
 */
@Composable
internal fun miniaturesPretes(largeur: Dp, sha256: () -> List<String?>): Boolean {
    val conteneur = LocalConteneur.current
    val points = with(LocalDensity.current) { largeur.roundToPx() }
    val attendues = remember { Snapshot.withoutReadObservation(sha256).filterNotNull().filter { it.isNotEmpty() }.distinct() }
    var pretes by remember { mutableStateOf(attendues.all { CacheMiniatures.dejaLue(conteneur.dossiers, it, points) != null }) }
    if (!pretes) {
        LaunchedEffect(Unit) {
            withTimeoutOrNull(PATIENCE_MS) {
                withContext(conteneur.io) {
                    for (sha in attendues) {
                        ensureActive()
                        CacheMiniatures.charger(conteneur.dossiers, sha, points)
                    }
                }
            }
            pretes = true
        }
    }
    return pretes
}

/**
 * Vrai quand une page qui dépend d'un calcul peut se montrer entière : `miniatures` (null tant que le calcul n'a pas
 * répondu) sont en mémoire, ou la patience est épuisée, comptée à partir de `lue` (la base a répondu au reste). Une fois
 * vrai, il le reste : rien ne vide ensuite la page, et un calcul qui ne vient jamais ne bloque pas l'écran.
 */
@Composable
internal fun premierAffichagePret(lue: Boolean, miniatures: @Composable () -> List<Pair<String, Dp>>?): Boolean {
    var pret by remember { mutableStateOf(false) }
    if (pret || !lue) return pret
    val conteneur = LocalConteneur.current
    val densite = LocalDensity.current
    val patience = if (estEink) PATIENCE_LISEUSE_MS else PATIENCE_MS
    val attendues = miniatures()
    LaunchedEffect(Unit) {
        withContext(conteneur.io) { delay(patience) }
        pret = true
    }
    if (attendues != null) {
        LaunchedEffect(Unit) {
            withContext(conteneur.io) {
                for ((sha, largeur) in attendues) {
                    ensureActive()
                    CacheMiniatures.charger(conteneur.dossiers, sha, with(densite) { largeur.roundToPx() })
                }
            }
            pret = true
        }
    }
    return false
}

/** L'image, et si elle vient d'arriver (à faire apparaître) ou si elle était déjà là. */
private class ImageLue(val image: ImageBitmap, val arrivee: Boolean)

/**
 * L'image, lue à côté de l'écran pour qu'une longue grille défile sans à-coup. Sur liseuse au contraire, avant de rien
 * montrer : la page arrive entière, en un seul rafraîchissement (§12.9).
 */
@Composable
private fun imageMiniature(sha256: String?, largeur: Dp): ImageLue? {
    if (sha256.isNullOrEmpty()) return null
    val conteneur = LocalConteneur.current
    val dossiers = conteneur.dossiers
    // Une synchro vient d'en poser de nouvelles : elles apparaissent sans quitter l'écran.
    val arrivage by dossiers.miniaturesPosees.collectAsState()
    val points = with(LocalDensity.current) { largeur.roundToPx() }
    if (estEink) return remember(sha256, arrivage, points) { CacheMiniatures.charger(dossiers, sha256, points)?.let { ImageLue(it, arrivee = false) } }
    var lue by remember(sha256, points) { mutableStateOf(CacheMiniatures.dejaLue(dossiers, sha256, points)?.let { ImageLue(it, arrivee = false) }) }
    LaunchedEffect(sha256, arrivage, points) {
        val image = withContext(conteneur.io) { CacheMiniatures.charger(dossiers, sha256, points) }
        if (image !== lue?.image) lue = image?.let { ImageLue(it, arrivee = true) }
    }
    return lue
}

/** L'opacité de la page d'un morceau archivé : présente, mais en retrait. Son titre, lui, garde une encre lisible. */
private const val OPACITE_ARCHIVE = 0.38f

private const val DUREE_APPARITION_MS = 160

/**
 * L'image seule, sans cadre : « couvrir, aligné en haut », la même sert à toutes les proportions. `largeur` : celle de la
 * case. `pale` : un morceau en retrait ; jamais sur liseuse, où un gris pâle ne se lit pas.
 */
@Composable
internal fun ImageTitre(sha256: String?, largeur: Dp, modifier: Modifier = Modifier, pale: Boolean = false) {
    val lue = imageMiniature(sha256, largeur) ?: return
    val opacite = if (pale && !estEink) OPACITE_ARCHIVE else 1f
    val apparition = remember(lue) { Animatable(if (lue.arrivee) 0f else 1f) }
    LaunchedEffect(lue) { apparition.animateTo(1f, tween(DUREE_APPARITION_MS)) }
    Image(
        lue.image, contentDescription = null, contentScale = ContentScale.Crop, alignment = Alignment.TopCenter,
        colorFilter = LocalNuancier.current.filtrePage, modifier = modifier.graphicsLayer { alpha = opacite * apparition.value },
    )
}

/**
 * Le HAUT de la première page (titre et premières portées), téléchargé par la synchro (§12.4), jamais calculé ici. À défaut
 * l'ancienne vignette de la page entière ; sans aucune des deux, une feuille blanche. `absente` : le PDF n'est pas encore
 * sur l'appareil, un nuage est posé sur sa page pâlie.
 */
@Composable
fun MiniatureTitre(sha256: String?, taille: DpSize, modifier: Modifier = Modifier, absente: Boolean = false, pale: Boolean = false) {
    val forme = LocalFormes.current.page
    Box(modifier.size(taille).feuille(forme), contentAlignment = Alignment.Center) {
        ImageTitre(sha256, taille.width, Modifier.matchParentSize(), pale || absente)
        if (absente) NuageSurPage()
    }
}

/** Le nuage sur un rond de papier : la page dessous, elle, n'est pas pâlie sur une liseuse. */
@Composable
internal fun NuageSurPage(taille: Dp = 20.dp) = Box(Modifier.background(LocalNuancier.current.page, LocalFormes.current.puce).padding(taille / 4)) { Nuage(taille) }

/** Pas encore sur l'appareil. Le texte à côté le dit aussi. */
@Composable
internal fun Nuage(taille: Dp) =
    Icon(painterResource(R.drawable.bibliotheque_nuage), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(taille))
