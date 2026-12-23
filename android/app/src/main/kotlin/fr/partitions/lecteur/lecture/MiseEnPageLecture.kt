package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.noyau.geometrie.Dessin
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.Morceau
import fr.partitions.noyau.geometrie.PageAPlacer
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.geometrie.Placement
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.ReglagePage
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import java.io.File
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Une partie prête pour le lecteur : ce qu'il faut pour la placer, la rendre et y poser les
 * annotations. Une partition reçue (pas encore rangée sur le NAS) est aussi une PartieLue, avec
 * `uuid` = l'uuid de sa future partie (celui que portent ses annotations, §12.11) et
 * `modifiable` faux (pas d'objet Partie où enregistrer coupure ou rotation).
 */
data class PartieLue(
    /** uuid de la partie (celui des annotations et de Lecture). */
    val uuid: String,
    val oeuvre: String?,
    /** Titre de l'œuvre (« Marche de Radetzky »). */
    val titre: String,
    /** Libellé de la partie (« Clarinette en Si♭ 1 »). */
    val libelle: String,
    /** Le PDF sur la tablette ; null tant qu'il n'est pas téléchargé et vérifié. */
    val fichier: File?,
    /** Partie.pages (§5.3). */
    val reglages: List<ReglagePage> = emptyList(),
    /** Partie.ordre_lecture (§5.3) ; null : ordre du PDF. */
    val ordreLecture: List<Int>? = null,
    val rognageIndependant: Boolean = false,
    /** Vrai pour une vraie partie (réglages de pages enregistrables) ; faux pour une reçue. */
    val modifiable: Boolean = true,
    /** Nombre de pages connu par la fiche (avant d'ouvrir le PDF). */
    val nbPagesFiche: Int = 0,
) {
    /** L'ordre de lecture utilisable pour un PDF de `nbPages` pages (pages inexistantes ignorées). */
    fun ordreValide(nbPages: Int): List<Int>? = ordreLecture?.filter { it in 0 until nbPages }?.takeIf { it.isNotEmpty() }

    /** Les positions (§5.3) : l'ordre de lecture, ou toutes les pages. */
    fun positions(nbPages: Int): List<Int> = Navigation.positionsDe(nbPages, ordreValide(nbPages))
}

/** Une tuile à dessiner à l'écran : l'image à rendre et son coin haut gauche (pixels de la vue). */
data class TuilePlacee(val tuile: Tuile, val gauche: Int, val haut: Int)

/**
 * La mise en page d'une partie pour une taille de zone de lecture et une disposition (§5.3) : tous
 * les calculs viennent du noyau (`Geometrie.mettreEnPage`, `Geometrie.dessin`) ; cette classe ne fait
 * que les assembler et découper chaque page en images à rendre.
 *
 * Les images sont calculées sur le placement **dans sa zone** (avant le décalage de la page de
 * droite ou du défilement) : la même page garde la même image quand elle passe de droite à gauche, ou
 * quand le défilement avance ; le cache sert à chaque fois.
 *
 * Quand la page ne remplit pas l'écran (téléphone tenu droit), elle est descendue de [decalage] pixels :
 * une translation propre à l'écran de l'appli, ajoutée au dessin du noyau (dont la règle « alignée en
 * haut » ne change pas). Tout ce qui se pose sur la page (images, annotations, liens, coupure) la suit,
 * puisque tout part du même [Morceau].
 */
class MiseEnPage(
    val partie: PartieLue,
    /** Taille du repère des annotations de chaque page du PDF (points). */
    val tailles: List<Taille>,
    /** Zone de lecture, en pixels. */
    val ecran: Taille,
    /** une_page (aussi pour la demi-page), deux_pages ou defilement. */
    val disposition: String,
    /** Hauteur de la barre du lecteur (pixels) : la page se place dessous s'il y a la place. */
    hautReserve: Int = 0,
    /** Hauteur du bandeau « Ensuite » d'une setlist (pixels) : la page s'arrête au-dessus s'il y a la place. */
    basReserve: Int = 0,
) {
    private val fichier: File = requireNotNull(partie.fichier) { "Partie sans fichier" }

    /** Réglage de chaque page (null : rien de particulier). */
    val reglages: List<ReglagePage?> = tailles.indices.map { partie.reglages.getOrNull(it) }

    /** Rotation choisie de chaque page ; une valeur impossible vaut 0 (jamais de plantage). */
    val rotations: List<Int> = reglages.map { r -> r?.rotation?.takeIf { it in Geometrie.ROTATIONS } ?: 0 }

    val placements: List<Placement> = Geometrie.mettreEnPage(
        tailles.mapIndexed { i, t -> PageAPlacer(t, rotations[i], reglages[i]?.rognage, reglages[i]?.rognageAuto) },
        ecran,
        disposition,
        partie.rognageIndependant,
    )

    /** Coupure de chaque page pour la demi-page (repère de lecture, §5.3). */
    val coupures: Map<Int, Double> = tailles.indices.associateWith { Geometrie.coupurePage(reglages[it]) }

    /** Les positions de lecture (§5.3). */
    val positions: List<Int> = partie.positions(tailles.size)

    /**
     * De combien les pages sont descendues, en pixels entiers : au milieu de l'écran, et jamais sous la barre
     * du lecteur tant qu'il y a la place (ni sous le bandeau « Ensuite » d'une setlist, s'il en reste). Calculé sur la plus haute page de la partie : le même pour toutes,
     * et que la barre soit affichée ou non (tourner une page ou toucher l'écran ne la fait jamais sauter).
     * En défilement, seulement si toute la partie tient sur un écran (sinon la musique le remplit).
     */
    val decalage: Int = run {
        val occupee = if (disposition == "defilement") positions.sumOf { placements[it].hauteur } else placements.maxOf { it.hauteur }
        val libre = max(0, floor(ecran.hauteur - occupee).toInt())
        val milieu = if (libre >= hautReserve + basReserve) min(libre / 2, libre - basReserve) else libre / 2
        min(libre, max(milieu, hautReserve))
    }

    /** Hauteurs et bornes des pages pour la navigation en défilement. */
    val pagesDefilement: List<PageDefilement> = Geometrie.pagesDefilement(placements)

    /** Rectangles à dessiner pour un écran de la navigation (avec des coupures provisoires éventuelles). */
    fun dessin(elements: List<ElementEcran>, coupuresProvisoires: Map<Int, Double> = emptyMap()): Dessin =
        Geometrie.dessin(elements, placements, ecran, coupures + coupuresProvisoires).descendu(decalage)

    private fun Dessin.descendu(pixels: Int): Dessin {
        if (pixels == 0) return this
        val dy = pixels.toDouble()
        return Dessin(
            morceaux.map { m ->
                m.copy(
                    pageY = m.pageY + dy,
                    matrice = m.matrice.mapIndexed { i, v -> if (i == 5) v + dy else v },
                    decoupe = m.decoupe.copy(y0 = m.decoupe.y0 + dy, y1 = m.decoupe.y1 + dy),
                )
            },
            separation?.plus(dy),
        )
    }

    /** Le contrat lecteur ↔ calque d'annotations pour un rectangle dessiné. */
    fun pageAffichee(morceau: Morceau) =
        PageAffichee(partie.uuid, morceau.page, morceau.position, tailles[morceau.page], rotations[morceau.page], morceau)

    /**
     * Les images d'un rectangle dessiné. Hors défilement : une seule image, la boîte de la page
     * (jamais plus grande que sa zone). En défilement, la page (plus haute que l'écran) est coupée en
     * tranches de la hauteur de l'écran, et seules celles qui se voient sont demandées.
     */
    fun tuiles(morceau: Morceau): List<TuilePlacee> {
        val p = placements[morceau.page]
        // Décalage de l'écran par rapport à la zone (page de droite, défilement), arrondi au pixel.
        val dx = (morceau.pageX - p.pageX).roundToInt()
        val dy = (morceau.pageY - p.pageY).roundToInt()
        val gauche = floor(p.x).toInt()
        val haut = floor(p.y).toInt()
        val droite = max(gauche + 1, ceil(p.x + p.largeur).toInt())
        val bas = max(haut + 1, ceil(p.y + p.hauteur).toInt())
        val hauteurTranche = if (disposition == "defilement") max(1, ceil(ecran.hauteur).toInt()) else bas - haut
        val resultat = ArrayList<TuilePlacee>()
        var debut = haut
        while (debut < bas) {
            val fin = min(bas, debut + hauteurTranche)
            val visible = debut + dy < morceau.decoupe.y1 && fin + dy > morceau.decoupe.y0
            if (visible) {
                val m = p.matrice
                val matrice = listOf(m[0], m[1], m[2], m[3], m[4] - gauche, m[5] - debut)
                resultat.add(TuilePlacee(Tuile.de(fichier, morceau.page, matrice, droite - gauche, fin - debut), gauche + dx, debut + dy))
            }
            debut = fin
        }
        return resultat
    }

    /**
     * L'image nette d'une page agrandie (§12.5) : seulement ce qui s'en voit, à la résolution de l'écran.
     * Toutes ensemble, elles ne dépassent donc jamais un écran de mémoire, quel que soit l'agrandissement.
     * `agrandi` : le rectangle dessiné, déjà agrandi ; null s'il est sorti de l'écran.
     */
    fun detail(agrandi: Morceau): TuilePlacee? {
        val d = agrandi.decoupe
        if (d.largeur <= 0.0 || d.hauteur <= 0.0) return null
        val gauche = floor(d.x0).toInt()
        val haut = floor(d.y0).toInt()
        val m = agrandi.matrice
        val matrice = listOf(m[0], m[1], m[2], m[3], m[4] - gauche, m[5] - haut)
        return TuilePlacee(Tuile.de(fichier, agrandi.page, matrice, ceil(d.x1).toInt() - gauche, ceil(d.y1).toInt() - haut), gauche, haut)
    }

    companion object {
        /** La disposition de la géométrie pour un mode de page (la demi-page se place comme une page). */
        fun disposition(mode: ModePage): String = when (mode.type) {
            ModePage.DEUX_PAGES -> "deux_pages"
            ModePage.DEFILEMENT -> "defilement"
            else -> "une_page"
        }
    }
}
