package fr.partitions.noyau.geometrie

import fr.partitions.noyau.modeles.ReglagePage
import kotlin.math.max
import kotlin.math.min

/** Un point normalisé (u, v) : (0, 0) en haut à gauche, (1, 1) en bas à droite (ou des points PDF). */
data class Point(val x: Double, val y: Double)

/** Une boîte [x0, y0, x1, y1]. */
data class Boite(val x0: Double, val y0: Double, val x1: Double, val y1: Double) {
    val largeur: Double get() = x1 - x0
    val hauteur: Double get() = y1 - y0
    fun liste(): List<Double> = listOf(x0, y0, x1, y1)

    companion object {
        val PAGE_ENTIERE = Boite(0.0, 0.0, 1.0, 1.0)
        fun de(valeurs: List<Number>): Boite = Boite(valeurs[0].toDouble(), valeurs[1].toDouble(), valeurs[2].toDouble(), valeurs[3].toDouble())
    }
}

/** Une taille (largeur, hauteur), en points ou en pixels. */
data class Taille(val largeur: Double, val hauteur: Double)

/** Une page d'une partie à placer à l'écran : taille du repère des annotations et réglages (§5.3). */
data class PageAPlacer(
    val taille: Taille,
    val rotation: Int = 0,
    val rognage: List<Double>? = null,
    val rognageAuto: List<Double>? = null,
) {
    companion object {
        fun de(taille: Taille, reglage: ReglagePage?) =
            PageAPlacer(taille, reglage?.rotation ?: 0, reglage?.rognage, reglage?.rognageAuto)
    }
}

/**
 * Où tombe une page dans sa zone d'affichage (§5.3, règles 1 à 4), en pixels relatifs au coin haut
 * gauche de la zone. `matrice` = [a, b, c, d, e, f] au sens de Canvas 2D setTransform (Android :
 * Matrix.setValues([a, c, e, b, d, f, 0, 0, 1])), qui envoie un point de la page en points du repère
 * des annotations sur l'écran.
 */
data class Placement(
    val boite: Boite,
    val boiteLecture: Boite,
    val echelle: Double,
    val x: Double,
    val y: Double,
    val largeur: Double,
    val hauteur: Double,
    val pageX: Double,
    val pageY: Double,
    val pageLargeur: Double,
    val pageHauteur: Double,
    val matrice: List<Double>,
) {
    fun decale(dx: Double, dy: Double): Placement = copy(
        x = x + dx, pageX = pageX + dx, y = y + dy, pageY = pageY + dy,
        matrice = listOf(matrice[0], matrice[1], matrice[2], matrice[3], matrice[4] + dx, matrice[5] + dy),
    )
}

/** Un élément d'un écran de la navigation (contrats/modes_de_page.json). */
data class ElementEcran(val position: Int, val page: Int, val place: String, val y: Double? = null)

/** Un rectangle à dessiner : la page entière placée, vue à travers `decoupe` (pixels de l'écran). */
data class Morceau(
    val position: Int,
    val page: Int,
    val place: String,
    val pageX: Double,
    val pageY: Double,
    val pageLargeur: Double,
    val pageHauteur: Double,
    val echelle: Double,
    val matrice: List<Double>,
    val decoupe: Boite,
)

data class Dessin(val morceaux: List<Morceau>, val separation: Double?)

/**
 * Géométrie des pages (architecture §5.3 et §5.5). Mêmes calculs que `bibliotheque/geometrie.py` ;
 * cas dans contrats/geometrie_page.json et contrats/reperes.json.
 *
 * Trois repères normalisés de 0 à 1, (0, 0) en haut à gauche : le repère PDF (en points, origine en
 * bas à gauche), le repère des annotations (CropBox ∩ MediaBox tournée du /Rotate du PDF, ce que
 * rend PDFium) et le repère de lecture (repère des annotations tourné de la rotation choisie, page
 * entière, avant rognage). Rotations dans le sens des aiguilles d'une montre.
 */
object Geometrie {
    val ROTATIONS = listOf(0, 90, 180, 270)
    const val COUPURE_PAR_DEFAUT = 0.5
    val DISPOSITIONS = listOf("une_page", "deux_pages", "defilement")

    // --- Repère PDF -> repère des annotations (§5.5) ---

    /** /Rotate lu dans le PDF → 0, 90, 180 ou 270 ; une valeur non multiple de 90 vaut 0 (comme pdf.js). */
    fun rotationPdf(valeur: Int?): Int {
        if (valeur == null) return 0
        if (valeur % 90 != 0) return 0
        return Math.floorMod(valeur, 360)
    }

    fun normaliserBoite(b: Boite): Boite = Boite(min(b.x0, b.x1), min(b.y0, b.y1), max(b.x0, b.x1), max(b.y0, b.y1))

    /** CropBox ∩ MediaBox ; sans CropBox, ou intersection vide, la MediaBox. */
    fun boiteVisible(mediabox: Boite, cropbox: Boite?): Boite {
        val media = normaliserBoite(mediabox)
        if (cropbox == null) return media
        val crop = normaliserBoite(cropbox)
        val inter = Boite(max(media.x0, crop.x0), max(media.y0, crop.y0), min(media.x1, crop.x1), min(media.y1, crop.y1))
        if (inter.x1 <= inter.x0 || inter.y1 <= inter.y0) return media
        return inter
    }

    /** Taille de la page dans le repère des annotations : /Rotate 90 ou 270 échange largeur et hauteur. */
    fun tailleRepere(boite: Boite, rotate: Int?): Taille {
        val b = normaliserBoite(boite)
        return if (rotationPdf(rotate) == 90 || rotationPdf(rotate) == 270) Taille(b.hauteur, b.largeur) else Taille(b.largeur, b.hauteur)
    }

    private fun tourner(u: Double, v: Double, rotation: Int): Point = when (rotation) {
        90 -> Point(1.0 - v, u)
        180 -> Point(1.0 - u, 1.0 - v)
        270 -> Point(v, 1.0 - u)
        else -> Point(u, v)
    }

    private fun detourner(u: Double, v: Double, rotation: Int): Point = tourner(u, v, (360 - rotation) % 360)

    fun pdfVersRepere(point: Point, boite: Boite, rotate: Int?): Point {
        val b = normaliserBoite(boite)
        val s = (point.x - b.x0) / (b.x1 - b.x0)
        val t = (b.y1 - point.y) / (b.y1 - b.y0)
        return tourner(s, t, rotationPdf(rotate))
    }

    fun repereVersPdf(point: Point, boite: Boite, rotate: Int?): Point {
        val b = normaliserBoite(boite)
        val p = detourner(point.x, point.y, rotationPdf(rotate))
        return Point(b.x0 + p.x * (b.x1 - b.x0), b.y1 - p.y * (b.y1 - b.y0))
    }

    // --- Repère des annotations <-> repère de lecture ---

    fun verifierRotation(rotation: Int?): Int {
        val r = rotation ?: 0
        require(r in ROTATIONS) { "Rotation $r impossible : 0, 90, 180 ou 270 degrés." }
        return r
    }

    fun versLecture(point: Point, rotation: Int): Point = tourner(point.x, point.y, verifierRotation(rotation))

    fun depuisLecture(point: Point, rotation: Int): Point = detourner(point.x, point.y, verifierRotation(rotation))

    fun boiteVersLecture(boite: Boite, rotation: Int): Boite {
        val a = versLecture(Point(boite.x0, boite.y0), rotation)
        val b = versLecture(Point(boite.x1, boite.y1), rotation)
        return Boite(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
    }

    fun boiteDepuisLecture(boite: Boite, rotation: Int): Boite {
        val a = depuisLecture(Point(boite.x0, boite.y0), rotation)
        val b = depuisLecture(Point(boite.x1, boite.y1), rotation)
        return Boite(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
    }

    fun tailleLecture(taille: Taille, rotation: Int): Taille {
        val r = verifierRotation(rotation)
        return if (r == 90 || r == 270) Taille(taille.hauteur, taille.largeur) else taille
    }

    // --- Réglages d'une page (Partie.pages, §5.3) ---

    /** Une boîte de rognage utilisable (coordonnées ramenées dans [0, 1]), ou null. */
    fun boiteValide(boite: List<Double>?): Boite? {
        if (boite == null || boite.size != 4) return null
        val v = boite.map { min(1.0, max(0.0, it)) }
        if (v[2] <= v[0] || v[3] <= v[1]) return null
        return Boite(v[0], v[1], v[2], v[3])
    }

    /** « rognage » sinon « rognage_auto » sinon la page entière (repère des annotations). */
    fun boitePage(rognage: List<Double>?, rognageAuto: List<Double>?): Boite =
        boiteValide(rognage) ?: boiteValide(rognageAuto) ?: Boite.PAGE_ENTIERE

    /** Coupure de la demi-page (repère de lecture) : « coupure » sinon « coupure_auto » sinon 0,5. */
    fun coupurePage(coupure: Double?, coupureAuto: Double?): Double {
        for (valeur in listOf(coupure, coupureAuto)) {
            if (valeur != null && valeur in 0.0..1.0) return valeur
        }
        return COUPURE_PAR_DEFAUT
    }

    fun coupurePage(reglage: ReglagePage?): Double = coupurePage(reglage?.coupure, reglage?.coupureAuto)

    // --- Mise en page (§5.3, règles 1 à 4) ---

    private fun matrice(rotation: Int, taille: Taille, s: Double, pageX: Double, pageY: Double): List<Double> = when (rotation) {
        90 -> listOf(0.0, s, -s, 0.0, pageX + s * taille.hauteur, pageY)
        180 -> listOf(-s, 0.0, 0.0, -s, pageX + s * taille.largeur, pageY + s * taille.hauteur)
        270 -> listOf(0.0, -s, s, 0.0, pageX, pageY + s * taille.largeur)
        else -> listOf(s, 0.0, 0.0, s, pageX, pageY)
    }

    /**
     * Place chaque page d'une partie dans une zone d'affichage (l'écran, ou sa moitié en mode deux
     * pages). En défilement, l'échelle remplit la largeur.
     */
    fun miseEnPage(
        pages: List<PageAPlacer>,
        largeurZone: Double,
        hauteurZone: Double,
        rognageIndependant: Boolean = false,
        defilement: Boolean = false,
    ): List<Placement> {
        if (pages.isEmpty()) return emptyList()
        val rotations = pages.map { verifierRotation(it.rotation) }
        val tailles = pages.mapIndexed { i, p -> tailleLecture(p.taille, rotations[i]) }
        val manuelles = pages.map { boiteValide(it.rognage) != null }
        var boites = pages.mapIndexed { i, p -> boiteVersLecture(boitePage(p.rognage, p.rognageAuto), rotations[i]) }

        // Règle 2 : les pages sans rognage manuel prennent les mêmes bords gauche et droit.
        if (!rognageIndependant) {
            val automatiques = pages.indices.mapNotNull { i ->
                if (manuelles[i]) null else boiteValide(pages[i].rognageAuto)?.let { boiteVersLecture(it, rotations[i]) }
            }
            if (automatiques.isNotEmpty()) {
                val gauche = automatiques.minOf { it.x0 }
                val droite = automatiques.maxOf { it.x1 }
                boites = boites.mapIndexed { i, b -> if (manuelles[i]) b else Boite(gauche, b.y0, droite, b.y1) }
            }
        }

        // Règle 3 : une échelle commune, calculée sur les dimensions des boîtes en points.
        val dimensions = boites.mapIndexed { i, b -> Taille(b.largeur * tailles[i].largeur, b.hauteur * tailles[i].hauteur) }
        fun echellePour(largeur: Double, hauteur: Double): Double =
            if (defilement) largeurZone / largeur else min(largeurZone / largeur, hauteurZone / hauteur)
        val echelles = if (rognageIndependant) {
            dimensions.map { echellePour(it.largeur, it.hauteur) }
        } else {
            val commune = echellePour(dimensions.maxOf { it.largeur }, dimensions.maxOf { it.hauteur })
            List(pages.size) { commune }
        }

        // Règle 4 : chaque page cadrée sur sa boîte, alignée en haut, centrée horizontalement.
        return pages.indices.map { i ->
            val echelle = echelles[i]
            val boite = boites[i]
            val taille = tailles[i]
            val largeurPx = dimensions[i].largeur * echelle
            val hauteurPx = dimensions[i].hauteur * echelle
            val x = (largeurZone - largeurPx) / 2
            val y = 0.0
            val pageX = x - boite.x0 * taille.largeur * echelle
            val pageY = y - boite.y0 * taille.hauteur * echelle
            Placement(
                boite = boiteDepuisLecture(boite, rotations[i]),
                boiteLecture = boite,
                echelle = echelle,
                x = x, y = y, largeur = largeurPx, hauteur = hauteurPx,
                pageX = pageX, pageY = pageY,
                pageLargeur = taille.largeur * echelle, pageHauteur = taille.hauteur * echelle,
                matrice = matrice(rotations[i], pages[i].taille, echelle, pageX, pageY),
            )
        }
    }

    /** Taille de la zone d'une page : l'écran, ou sa moitié en mode deux pages. */
    fun zoneAffichage(disposition: String, ecran: Taille): Taille {
        if (disposition == "deux_pages") return Taille(ecran.largeur / 2, ecran.hauteur)
        require(disposition in DISPOSITIONS) { "Disposition inconnue : $disposition" }
        return ecran
    }

    /** miseEnPage() avec la zone qui correspond à la disposition (la demi-page utilise « une_page »). */
    fun mettreEnPage(pages: List<PageAPlacer>, ecran: Taille, disposition: String = "une_page", rognageIndependant: Boolean = false): List<Placement> {
        val zone = zoneAffichage(disposition, ecran)
        return miseEnPage(pages, zone.largeur, zone.hauteur, rognageIndependant, disposition == "defilement")
    }

    /** Hauteur affichée et bornes de lecture de chaque page, pour la navigation en défilement. */
    fun pagesDefilement(placements: List<Placement>): List<PageDefilement> =
        placements.map { PageDefilement(it.hauteur, it.boiteLecture.y0, it.boiteLecture.y1) }

    // --- Ce qu'on dessine à l'écran ---

    private fun morceau(element: ElementEcran, p: Placement, decoupe: Boite) =
        Morceau(element.position, element.page, element.place, p.pageX, p.pageY, p.pageLargeur, p.pageHauteur, p.echelle, p.matrice, decoupe)

    /**
     * Traduit un écran de la navigation en rectangles à dessiner. `coupures` : coupure de chaque page
     * (repère de lecture) pour la demi-page.
     */
    fun dessin(ecranNavigation: List<ElementEcran>, placements: List<Placement>, ecran: Taille, coupures: Map<Int, Double> = emptyMap()): Dessin {
        val places = ecranNavigation.associateBy { it.place }
        val haut = places["haut"]
        val bas = places["bas"]
        if (haut != null && bas != null) {
            val pBas = placements[bas.page]
            val pHaut = placements[haut.page]
            fun ligneDe(p: Placement, page: Int): Double {
                val y0 = p.boiteLecture.y0
                val y1 = p.boiteLecture.y1
                val coupure = min(max(coupures[page] ?: COUPURE_PAR_DEFAUT, y0), y1)
                return p.y + (coupure - y0) * p.pageHauteur
            }
            val separation = ligneDe(pBas, bas.page)
            val basHaut = min(ligneDe(pHaut, haut.page), separation)
            return Dessin(
                listOf(
                    morceau(haut, pHaut, Boite(pHaut.x, pHaut.y, pHaut.x + pHaut.largeur, basHaut)),
                    morceau(bas, pBas, Boite(pBas.x, separation, pBas.x + pBas.largeur, pBas.y + pBas.hauteur)),
                ),
                separation,
            )
        }
        val morceaux = ecranNavigation.map { element ->
            var p = placements[element.page]
            if (element.place == "droite") p = p.decale(ecran.largeur / 2, 0.0)
            else if (element.place == "defilement") p = p.decale(0.0, element.y ?: 0.0)
            morceau(element, p, Boite(p.x, max(p.y, 0.0), p.x + p.largeur, min(p.y + p.hauteur, ecran.hauteur)))
        }
        return Dessin(morceaux, null)
    }

    // --- Point touché et tailles des annotations (§5.5) ---

    /** Point de l'écran (pixels) → point du repère des annotations (peut sortir de [0, 1]). */
    fun ecranVersRepere(point: Point, pageX: Double, pageY: Double, pageLargeur: Double, pageHauteur: Double, rotation: Int): Point =
        depuisLecture(Point((point.x - pageX) / pageLargeur, (point.y - pageY) / pageHauteur), rotation)

    fun ecranVersRepere(point: Point, p: Placement, rotation: Int): Point = ecranVersRepere(point, p.pageX, p.pageY, p.pageLargeur, p.pageHauteur, rotation)

    fun ecranVersRepere(point: Point, m: Morceau, rotation: Int): Point = ecranVersRepere(point, m.pageX, m.pageY, m.pageLargeur, m.pageHauteur, rotation)

    fun dansBoite(point: Point, boite: Boite): Boolean = point.x in boite.x0..boite.x1 && point.y in boite.y0..boite.y1

    fun repereVersEcran(point: Point, p: Placement, rotation: Int): Point {
        val l = versLecture(point, rotation)
        return Point(p.pageX + l.x * p.pageLargeur, p.pageY + l.y * p.pageHauteur)
    }

    /** Largeur dessinée d'un trait : épaisseur × (0,5 + 0,5 × pression) × largeur de la page × échelle. */
    fun largeurTrait(epaisseur: Double, pression: Double?, largeurPage: Double, echelle: Double = 1.0): Double {
        val p = if (pression == null) 1.0 else min(1.0, max(0.0, pression))
        return epaisseur * (0.5 + 0.5 * p) * largeurPage * echelle
    }

    /** Hauteur d'un texte ou d'un symbole : « taille » est une fraction de la largeur de la page. */
    fun tailleAnnotation(taille: Double, largeurPage: Double, echelle: Double = 1.0): Double = taille * largeurPage * echelle

    /** Rectangle d'un lien (x, y, largeur, hauteur) en points (ou pixels avec « echelle »). */
    fun rectangleLien(x: Double, y: Double, largeur: Double, hauteur: Double, taillePage: Taille, echelle: Double = 1.0): List<Double> =
        listOf(x * taillePage.largeur * echelle, y * taillePage.hauteur * echelle, largeur * taillePage.largeur * echelle, hauteur * taillePage.hauteur * echelle)
}

/** Ce que la navigation en défilement doit savoir d'une page (pixels et bornes de lecture). */
data class PageDefilement(val hauteur: Double, val y0: Double, val y1: Double)
