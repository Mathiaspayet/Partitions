package fr.partitions.lecteur.lecture

import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.Morceau
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * L'agrandissement de la page à l'écran (§12.5) : un point de l'écran « page entière » passe de (x, y) à
 * (x × [facteur] + [tx], y × [facteur] + [ty]). C'est une transformation propre à l'écran, appliquée après la
 * mise en page du noyau, au [Morceau] : images, annotations, liens, coupure et saisie suivent d'un coup.
 * Jamais enregistrée.
 */
data class Zoom(val facteur: Double, val tx: Double, val ty: Double) {
    val entier: Boolean get() = facteur == 1.0

    /** « 150 % », de 5 en 5 : le nombre ne tremble pas sous les doigts. */
    val pourcent: Int get() = (facteur * 20).roundToInt() * 5

    /**
     * Multiplie l'agrandissement par `f`, le point de la page qui était sous (`x` − `dx`, `y` − `dy`) venant
     * sous (`x`, `y`). Revenu à la page entière, il n'y a plus rien à déplacer.
     */
    fun deplacer(f: Double, x: Double, y: Double, dx: Double = 0.0, dy: Double = 0.0): Zoom {
        val nouveau = (facteur * f).coerceIn(1.0, MAX)
        if (nouveau == 1.0) return ENTIER
        val rapport = nouveau / facteur
        return Zoom(nouveau, x - (x - dx - tx) * rapport, y - (y - dy - ty) * rapport)
    }

    /**
     * Ne sort jamais du papier. `contenu` : les pages de l'écran entier ; `fenetre` : ce que les barres
     * laissent voir. Plus grande que la fenêtre, la page la remplit (chacun de ses bords peut venir jusqu'à
     * celui de la fenêtre, donc hors des barres) ; plus petite, elle y reste, autour de sa place habituelle.
     */
    fun borner(contenu: Boite, fenetre: Boite): Zoom {
        if (entier) return ENTIER
        return copy(
            tx = borner(tx, contenu.x0, contenu.x1, fenetre.x0, fenetre.x1),
            ty = borner(ty, contenu.y0, contenu.y1, fenetre.y0, fenetre.y1),
        )
    }

    private fun borner(t: Double, c0: Double, c1: Double, f0: Double, f1: Double): Double {
        val debut = f0 - c0 * facteur
        val fin = f1 - c1 * facteur
        if (fin <= debut) return t.coerceIn(fin, debut)
        // Elle tient dans la fenêtre : elle grandit autour de sa place, sans en sortir.
        val bas = max(debut, c1 - c1 * facteur)
        val haut = min(fin, c0 - c0 * facteur)
        return if (bas <= haut) t.coerceIn(bas, haut) else t.coerceIn(debut, fin)
    }

    /**
     * Après une page tournée : même agrandissement, même place en largeur, en haut de la page (`cible` : ou à
     * cette hauteur de la page entière, pour un lien). Une page qui tient en hauteur ne bouge pas.
     */
    fun enHaut(contenu: Boite, fenetre: Boite, cible: Double? = null): Zoom {
        if (entier) return ENTIER
        val y = cible ?: contenu.y0
        val tient = contenu.hauteur * facteur <= fenetre.hauteur
        return (if (tient) this else copy(ty = fenetre.y0 - y * facteur)).borner(contenu, fenetre)
    }

    /** Les pages ont changé de place ou de taille : le point qui était au milieu de l'écran y reste. */
    fun recadrer(avant: Boite, ecranAvant: Boite, apres: Boite, ecranApres: Boite): Zoom {
        val x = ((ecranAvant.x0 + ecranAvant.x1) / 2 - tx) / facteur
        val y = ((ecranAvant.y0 + ecranAvant.y1) / 2 - ty) / facteur
        val x2 = apres.x0 + (x - avant.x0) / avant.largeur * apres.largeur
        val y2 = apres.y0 + (y - avant.y0) / avant.hauteur * apres.hauteur
        return copy(tx = (ecranApres.x0 + ecranApres.x1) / 2 - x2 * facteur, ty = (ecranApres.y0 + ecranApres.y1) / 2 - y2 * facteur)
    }

    /** Un agrandissement qui ne se voit presque pas est la page entière. */
    fun fini(): Zoom = if (facteur < MIN) ENTIER else this

    /** Le cran suivant (boutons « + » et « − »), ou null au bout. */
    fun cran(plus: Boolean): Double? =
        if (plus) CRANS.firstOrNull { it > facteur + 0.01 } else CRANS.lastOrNull { it < facteur - 0.01 }

    companion object {
        val ENTIER = Zoom(1.0, 0.0, 0.0)

        const val MAX = 4.0

        /** En dessous, on revient exactement à la page entière. */
        const val MIN = 1.05

        val CRANS = listOf(1.0, 1.25, 1.5, 2.0, 2.5, 3.0, MAX)
    }
}

/** Ce que les barres cachent de la zone de lecture, en pixels, quand la page est agrandie. */
data class MargesZoom(
    val haut: Int = 0,
    val bas: Int = 0,
    /** En haut, ce qui reste après une page tournée (la barre du lecteur s'efface, pas celle des annotations). */
    val hautGarde: Int = 0,
)

/** La boîte agrandie, sans rien au-delà de l'écran (vide, et sur son bord, si elle en est sortie). */
internal fun Boite.agrandie(z: Zoom, ecran: Boite): Boite {
    val x0 = (x0 * z.facteur + z.tx).coerceIn(ecran.x0, ecran.x1)
    val y0 = (y0 * z.facteur + z.ty).coerceIn(ecran.y0, ecran.y1)
    return Boite(x0, y0, (x1 * z.facteur + z.tx).coerceIn(x0, ecran.x1), (y1 * z.facteur + z.ty).coerceIn(y0, ecran.y1))
}

/** Le même rectangle de page, agrandi. */
internal fun Morceau.agrandi(z: Zoom, ecran: Boite): Morceau {
    if (z.entier) return this
    val k = z.facteur
    return copy(
        pageX = pageX * k + z.tx,
        pageY = pageY * k + z.ty,
        pageLargeur = pageLargeur * k,
        pageHauteur = pageHauteur * k,
        echelle = echelle * k,
        matrice = matrice.mapIndexed { i, v -> v * k + (if (i == 4) z.tx else if (i == 5) z.ty else 0.0) },
        decoupe = decoupe.agrandie(z, ecran),
    )
}

internal fun LigneCoupure.agrandie(z: Zoom): LigneCoupure =
    if (z.entier) this else copy(y = y * z.facteur + z.ty, pageY = pageY * z.facteur + z.ty, pageHauteur = pageHauteur * z.facteur)

/** Une image, à la place que lui donne un agrandissement (elle a été placée pour la page entière). */
internal fun TuileDessinee.agrandie(z: Zoom): TuileDessinee {
    if (z.entier) return this
    val k = z.facteur.toFloat()
    return copy(gauche = gauche * k + z.tx.toFloat(), haut = haut * k + z.ty.toFloat(), echelle = echelle * k)
}

/** Une image rendue pour l'agrandissement `de`, à la place que lui donne `z` (le même : pixel pour pixel). */
internal fun TuileDessinee.deplacee(de: Zoom, z: Zoom): TuileDessinee {
    if (de == z) return this
    val k = z.facteur / de.facteur
    return copy(
        gauche = ((gauche - de.tx) * k + z.tx).toFloat(),
        haut = ((haut - de.ty) * k + z.ty).toFloat(),
        echelle = (echelle * k).toFloat(),
    )
}
