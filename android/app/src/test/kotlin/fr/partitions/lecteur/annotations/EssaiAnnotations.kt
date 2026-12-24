package fr.partitions.lecteur.annotations

import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.RectF
import android.view.View
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.commun.PointEcran
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.lecteur.essai.PdfEssai
import fr.partitions.lecteur.lecture.ThemesLecture
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.double
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.PageAPlacer
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.synchro.LigneLocale
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.clipRect

/** Outils communs aux tests du module « annotations ». */
object EssaiAnnotations {
    /** Taille du repère d'une page d'un PDF d'essai (contrats/pdf). */
    fun taille(pdf: String, numero: Int): Taille =
        PdfEssai.pages(pdf)[numero]["taille"].arr.let { Taille(it[0].double!!, it[1].double!!) }

    /**
     * La page `numero` d'un PDF d'essai, seule sur un écran de `ecran` pixels, telle que le lecteur la
     * donne au calque (§5.3 : mise en page et dessin du noyau).
     */
    fun page(partie: String, pdf: String, numero: Int, ecran: Taille, rotation: Int = 0): PageAffichee {
        val pages = PdfEssai.pages(pdf).indices.map { PageAPlacer(taille(pdf, it), if (it == numero) rotation else 0) }
        val placements = Geometrie.mettreEnPage(pages, ecran)
        val morceau = Geometrie.dessin(listOf(ElementEcran(numero, numero, "entiere")), placements, ecran).morceaux.single()
        return PageAffichee(partie, numero, numero, taille(pdf, numero), rotation, morceau)
    }

    /** Le rendu de la page (images de référence de contrats/pdf/rendus), à la taille de l'écran. */
    fun rendu(pdf: String, page: PageAffichee, largeur: Int, hauteur: Int): Bitmap = runBlocking {
        val bitmap = Bitmap.createBitmap(largeur, hauteur, Bitmap.Config.ARGB_8888)
        val m = page.morceau.matrice
        val matrice = Matrix().apply { setValues(floatArrayOf(m[0].toFloat(), m[2].toFloat(), m[4].toFloat(), m[1].toFloat(), m[3].toFloat(), m[5].toFloat(), 0f, 0f, 1f)) }
        MoteurPdfImages().ouvrir(File(Contrats.dossier, "pdf/$pdf")).use { it.rendre(page.page, bitmap, matrice) }
        bitmap
    }

    /** Écrit une annotation d'un autre compte (comme reçue du NAS par la synchro). */
    fun annotationRecue(conteneur: Conteneur, cle: String, qui: String, partie: String, page: Int, type: String, dessin: JsonObject): String {
        val uuid = DonneesEssai.uuid("annotation:$cle")
        conteneur.depot.ecrire(
            LigneLocale(
                type = TypesObjet.ANNOTATION, uuid = uuid, revisionBase = 1000,
                donnees = buildJsonObject {
                    put("utilisateur", qui); put("partie", partie); put("page", page); put("type", type); put("donnees", dessin)
                    put("cree_le_client", "2026-12-15T19:00:00Z")
                },
                auteur = qui,
            ),
        )
        return uuid
    }

    /** Un trait d'écran simple (de a à b, `n` points, pression variable). */
    fun trait(x0: Float, y0: Float, x1: Float, y1: Float, n: Int = 12, pression: (Int) -> Float = { 0.5f + 0.4f * it / n }): List<PointEcran> =
        (0..n).map { i -> PointEcran(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, pression(i), i * 10L) }
}

/** Une saisie au stylet factice : elle note ce que le service lui demande, et peut « rendre » un trait. */
class SaisieFactice : SaisieEncre {
    var vue: View? = null
    var rappel: SaisieEncre.Rappel? = null
    var zone: RectF? = null
    var exclusions: List<RectF> = emptyList()
    var outil: OutilEncre? = null
    var activations = 0
    var desactivations = 0
    var detachee = false

    override fun attacher(vue: View, rappel: SaisieEncre.Rappel) {
        this.vue = vue
        this.rappel = rappel
    }

    override fun detacher() {
        detachee = true
        vue = null
    }

    override fun activer(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) {
        this.zone = RectF(zone)
        this.exclusions = exclusions
        this.outil = outil
        activations++
    }

    override fun desactiver() {
        if (zone != null) desactivations++
        zone = null
        outil = null
    }

    override val estActive: Boolean get() = zone != null

    /** Simule un trait fini (pixels de la vue de l'écran). */
    fun tracer(points: List<PointEcran>, outil: OutilEncre = OutilEncre.STYLO) = rappel!!.traitTermine(points, outil)
}

/** Attend (au plus `ms`) qu'une condition soit vraie : les écritures et les Flow Room passent par d'autres fils. */
fun attendre(ms: Long = 5_000, condition: () -> Boolean) {
    val fin = System.currentTimeMillis() + ms
    while (!condition()) {
        check(System.currentTimeMillis() < fin) { "Condition jamais remplie en $ms ms" }
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        Thread.sleep(10)
    }
}

/**
 * Un « lecteur » minimal pour les tests du calque : la page rendue (fond gris autour), le calque
 * d'annotations par-dessus, comme le fera l'écran de lecture. `gestes` : les gestes du lecteur, posés
 * sur la boîte qui contient la page et le calque (contrat de [CalqueAnnotations]). `pages` : ce que le
 * lecteur donne pour tourner la page depuis la barre d'outils.
 */
@Composable
fun LecteurEssai(
    partie: String,
    pdf: String,
    numero: Int,
    rotation: Int = 0,
    verrouille: Boolean = false,
    gestes: Modifier = Modifier,
    pages: TournePages? = null,
    pageVue: (PageAffichee) -> Unit = {},
) {
    BoxWithConstraints(Modifier.fillMaxSize().then(gestes)) {
        val l = constraints.maxWidth
        val h = constraints.maxHeight
        val page = remember(l, h, partie, numero, rotation) {
            EssaiAnnotations.page(partie, pdf, numero, Taille(l.toDouble(), h.toDouble()), rotation).also(pageVue)
        }
        val image = remember(page) { EssaiAnnotations.rendu(pdf, page, l, h).asImageBitmap() }
        Canvas(Modifier.fillMaxSize()) {
            // Autour de la page, comme dans le lecteur.
            drawRect(Color(ThemesLecture.fond(ThemeLecture.ORIGINAL)))
            val r = page.rectangleEcran
            clipRect(r.left, r.top, r.right, r.bottom) { drawImage(image) }
        }
        CalqueAnnotations(page, Modifier.fillMaxSize(), verrouille, pages)
    }
}
