package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import android.graphics.Matrix
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.pdf.DocumentPdf
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.noyau.geometrie.Taille
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.ExecutorCoroutineDispatcher
import kotlinx.coroutines.Job
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.util.WeakHashMap
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/**
 * Une image à rendre : un rectangle d'une page PDF, en pixels de l'écran. `matrice` = [a, b, c, d, e, f]
 * (points du repère des annotations → pixels de l'image), arrondie au millionième pour servir de clé
 * de cache : deux demandes identiques donnent la même image.
 */
data class Tuile(
    val fichier: File,
    val page: Int,
    private val matriceArrondie: List<Long>,
    val largeur: Int,
    val hauteur: Int,
) {
    val matrice: List<Double> get() = matriceArrondie.map { it / ECHELLE_CLE }

    /** La matrice au format d'Android (`Matrix.setValues([a, c, e, b, d, f, 0, 0, 1])`). */
    fun matriceAndroid(): Matrix {
        val m = matrice
        return Matrix().apply {
            setValues(floatArrayOf(m[0].toFloat(), m[2].toFloat(), m[4].toFloat(), m[1].toFloat(), m[3].toFloat(), m[5].toFloat(), 0f, 0f, 1f))
        }
    }

    val octets: Long get() = largeur.toLong() * hauteur * 4

    companion object {
        private const val ECHELLE_CLE = 1_000_000.0

        fun de(fichier: File, page: Int, matrice: List<Double>, largeur: Int, hauteur: Int) =
            Tuile(fichier, page, matrice.map { (it * ECHELLE_CLE).roundToLong() }, max(1, largeur), max(1, hauteur))
    }
}

/**
 * Le rendu des pages pour tout le lecteur (§12.5), un seul exemplaire pour l'appli (portée de
 * l'application : changer d'écran ne vide pas le cache) :
 * - **un seul fil de rendu** ([fil], un `Executors.newSingleThreadExecutor()` utilisé comme dispatcher)
 *   et une **file à priorités** ([FileRendu]) : visibles > suivantes > précédentes ;
 * - **au plus 2 documents ouverts** : la partie courante et le premier morceau suivant de la setlist
 *   ([garder]) ; un troisième fait fermer d'abord celui qui ne sert plus ;
 * - un **cache LRU** de bitmaps borné à 6 écrans (6 × largeur × hauteur × 4 octets), images
 *   réutilisées, vidé quand Android demande de la mémoire, appli cachée comprise
 *   (`conteneur.siMemoireBasse`) ; le lecteur prépare de nouveau les voisins au retour
 *   (`SessionLecture.preparerVoisins`) ;
 * - le **seuil d'Otsu** de chaque page (contraste élevé), gardé par (fichier, page).
 *
 * Le rendu lui-même est fait par le `MoteurPdf` du conteneur (PdfRenderer sur la tablette,
 * `MoteurPdfImages` dans les tests) : fond blanc, puis la page transformée par la matrice.
 */
class RenduPages(
    private val moteur: MoteurPdf,
    portee: CoroutineScope,
    limiteOctets: Long,
    val fil: CoroutineDispatcher = nouveauFil(portee),
) {
    val cache = CacheLru<Tuile, Bitmap>(limiteOctets, { it.allocationByteCount.toLong() })

    private val file = FileRendu<Tuile, Bitmap>(portee, fil, { cache.lire(it) }, { rendre(it) })

    // Les documents ouverts, du moins récemment utilisé au plus récent. Protégés par [verrou] :
    // jamais deux opérations en même temps sur un PdfRenderer.
    private val verrou = Mutex()
    private val ouverts = LinkedHashMap<File, DocumentPdf>(4, 0.75f, true)

    @Volatile
    private var gardes: List<File> = emptyList()

    private val tailles = ConcurrentHashMap<File, List<Taille>>()
    private val seuils = ConcurrentHashMap<Pair<String, Int>, Int>()

    /** Nombre de rendus de pages faits depuis le début (tests, mesures). */
    val rendusFaits: Int get() = file.rendusFaits

    /** Documents ouverts en ce moment (tests). */
    val documentsOuverts: List<File> get() = synchronized(ouverts) { ouverts.keys.toList() }

    /** Les documents à garder ouverts : la partie affichée, puis le premier morceau suivant. */
    fun garder(fichiers: List<File>) {
        gardes = fichiers.distinct().take(MAX_DOCUMENTS)
    }

    /** Taille de chaque page (repère des annotations, en points). Lève `PdfIllisible`. */
    suspend fun tailles(fichier: File): List<Taille> {
        tailles[fichier]?.let { return it }
        val lues = avecDocument(fichier) { doc -> List(doc.nombrePages) { doc.taille(it) } }
        tailles[fichier] = lues
        return lues
    }

    /** Nouveau plan de rendu ; renvoie l'image à attendre pour chaque tuile (§12.5). */
    fun planifier(plan: List<Pair<Tuile, Priorite>>): Map<Tuile, Deferred<Bitmap>> = file.planifier(plan)

    /** Les images affichées (et celles de l'écran précédent) : jamais retirées du cache ni réutilisées. */
    fun epingler(tuiles: Collection<Tuile>) = cache.epingler(tuiles)

    /** Mémoire basse : on garde seulement ce qui est à l'écran. */
    fun viderCache() = cache.vider()

    /** Seuil d'Otsu déjà connu pour cette page, ou null. */
    fun seuilConnu(fichier: File, page: Int): Int? = seuils[fichier.path to page]

    /**
     * Seuil du contraste élevé d'une page (§12.5) : la page entière est rendue sur une copie de
     * 256 px de large, puis la méthode d'Otsu choisit le seuil sur l'histogramme de luminance.
     */
    suspend fun seuil(fichier: File, page: Int): Int {
        seuilConnu(fichier, page)?.let { return it }
        val taille = tailles(fichier).getOrNull(page) ?: return ThemesLecture.SEUIL_PAR_DEFAUT
        val largeur = ThemesLecture.LARGEUR_ANALYSE
        val hauteur = max(1, (taille.hauteur * largeur / taille.largeur).roundToInt())
        val valeur = avecDocument(fichier) { doc ->
            val image = Bitmap.createBitmap(largeur, hauteur, Bitmap.Config.ARGB_8888)
            val echelle = (largeur / taille.largeur).toFloat()
            doc.rendre(page, image, Matrix().apply { setScale(echelle, echelle) })
            val pixels = IntArray(largeur * hauteur)
            image.getPixels(pixels, 0, largeur, 0, 0, largeur, hauteur)
            image.recycle()
            ThemesLecture.seuilOtsu(ThemesLecture.histogramme(pixels))
        }
        seuils[fichier.path to page] = valeur
        return valeur
    }

    /**
     * Une image rendue à part (éditeur du rognage) : même fil et même verrou que la file, mais hors
     * du cache (l'image appartient à l'appelant, qui peut la garder affichée sans risque).
     */
    suspend fun imageSeule(tuile: Tuile): Bitmap = avecDocument(tuile.fichier) { doc ->
        val image = Bitmap.createBitmap(tuile.largeur, tuile.hauteur, Bitmap.Config.ARGB_8888)
        doc.rendre(tuile.page, image, tuile.matriceAndroid())
        image
    }

    private suspend fun rendre(tuile: Tuile): Bitmap = avecDocument(tuile.fichier) { doc ->
        val image = reutiliser(tuile) ?: Bitmap.createBitmap(tuile.largeur, tuile.hauteur, Bitmap.Config.ARGB_8888)
        doc.rendre(tuile.page, image, tuile.matriceAndroid())
        cache.mettre(tuile, image)
        image
    }

    /** Une image retirée du cache, assez grande pour la tuile, remise à la bonne taille. */
    private fun reutiliser(tuile: Tuile): Bitmap? {
        val image = cache.reprendre { it.isMutable && !it.isRecycled && it.allocationByteCount >= tuile.octets } ?: return null
        return try {
            image.reconfigure(tuile.largeur, tuile.hauteur, Bitmap.Config.ARGB_8888)
            image
        } catch (e: IllegalArgumentException) {
            null
        }
    }

    private suspend fun <T> avecDocument(fichier: File, bloc: suspend (DocumentPdf) -> T): T = withContext(fil) {
        verrou.withLock { bloc(ouvrir(fichier)) }
    }

    /** Le document ouvert pour ce fichier ; au plus [MAX_DOCUMENTS] ouverts (sous [verrou]). */
    private suspend fun ouvrir(fichier: File): DocumentPdf {
        synchronized(ouverts) { ouverts[fichier] }?.let { return it }
        while (synchronized(ouverts) { ouverts.size } >= MAX_DOCUMENTS) {
            val gardesActuels = gardes
            val aFermer = synchronized(ouverts) {
                // D'abord un document qui ne sert plus, sinon le moins prioritaire des documents gardés.
                ouverts.keys.firstOrNull { it !in gardesActuels }
                    ?: gardesActuels.lastOrNull { it in ouverts.keys }
                    ?: ouverts.keys.first()
            }
            synchronized(ouverts) { ouverts.remove(aFermer) }?.close()
        }
        val document = moteur.ouvrir(fichier)
        synchronized(ouverts) { ouverts[fichier] = document }
        return document
    }

    companion object {
        /** Au plus deux PdfRenderer ouverts (§12.5). */
        const val MAX_DOCUMENTS = 2

        /** Cache borné à 6 écrans d'images ARGB (§12.5). */
        fun limite(largeur: Int, hauteur: Int): Long = 6L * max(1, largeur) * max(1, hauteur) * 4

        /** Le fil de rendu : un seul thread, arrêté avec la portée qui le porte. */
        fun nouveauFil(portee: CoroutineScope): ExecutorCoroutineDispatcher {
            val executeur = Executors.newSingleThreadExecutor { r -> Thread(r, "rendu-lecture").apply { isDaemon = true } }
            portee.coroutineContext[Job]?.invokeOnCompletion { executeur.shutdown() }
            return executeur.asCoroutineDispatcher()
        }

        private val parConteneur = WeakHashMap<Conteneur, RenduPages>()

        /** Le rendu de l'appli (un par Conteneur, créé à la première lecture). */
        fun pour(conteneur: Conteneur): RenduPages = synchronized(parConteneur) {
            parConteneur.getOrPut(conteneur) {
                val ecran = conteneur.contexte.resources.displayMetrics
                RenduPages(conteneur.moteurPdf, conteneur.portee, limite(ecran.widthPixels, ecran.heightPixels)).also { rendu ->
                    conteneur.siMemoireBasse { rendu.viderCache() }
                }
            }
        }
    }
}
