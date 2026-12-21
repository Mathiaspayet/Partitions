package fr.partitions.lecteur.annotations

import fr.partitions.lecteur.commun.OutilEncre

/**
 * Les outils de la barre d'annotations (exigence A1). « AUCUN » = lecture : le calque dessine, mais ne
 * prend aucun toucher (le lecteur tourne les pages).
 */
enum class Outil {
    AUCUN,
    STYLO,
    SURLIGNEUR,
    GOMME,

    /** Lasso : entourer des annotations pour les déplacer ou les supprimer. */
    SELECTION,
    TEXTE,
    SYMBOLE,

    /** Lien de saut : un rectangle sur la page, qui mène à une autre page (« D.S. », « Coda »). */
    LIEN,
    ;

    /** Outil d'encre : tracé au stylet par la saisie basse latence (Onyx ou Jetpack Ink, §12.8). */
    val encre: Boolean get() = this == STYLO || this == SURLIGNEUR

    /** L'outil de la saisie au stylet qui correspond (null : outil géré par le calque lui-même). */
    val outilEncre: OutilEncre?
        get() = when (this) {
            STYLO -> OutilEncre.STYLO
            SURLIGNEUR -> OutilEncre.SURLIGNEUR
            else -> null
        }
}

/** Une couleur proposée : valeur « #RRGGBB » écrite dans l'annotation, et son nom affiché. */
data class Couleur(val valeur: String, val nom: String)

/** Une taille proposée (épaisseur d'un trait, hauteur d'un texte ou d'un symbole), en fraction de la largeur de page. */
data class Mesure(val valeur: Double, val nom: String)

/**
 * Les choix de la barre d'outils. Les valeurs sont celles du §5.5 : épaisseur et tailles en fraction de
 * la largeur de la page (une annotation garde la même taille par rapport à la musique sur tous les écrans).
 * En e-ink, le stylo n'a que le noir et le gris (§12.9) : l'écran n'affiche pas les couleurs.
 */
object Palettes {
    const val NOIR = "#000000"
    const val GRIS = "#555555"

    val STYLO_CLASSIQUE = listOf(
        Couleur(NOIR, "Noir"),
        Couleur("#1F4E79", "Bleu"),
        Couleur("#9B2C2C", "Rouge"),
        Couleur("#2F6B3F", "Vert"),
        Couleur("#7A4FA0", "Violet"),
        Couleur(GRIS, "Gris"),
    )
    val STYLO_EINK = listOf(Couleur(NOIR, "Noir"), Couleur(GRIS, "Gris"))

    val SURLIGNEUR_CLASSIQUE = listOf(
        Couleur("#F2C200", "Jaune"),
        Couleur("#7CC576", "Vert"),
        Couleur("#F49AC1", "Rose"),
        Couleur("#7FB2E5", "Bleu"),
    )
    val SURLIGNEUR_EINK = listOf(Couleur(GRIS, "Gris"))

    val EPAISSEURS_STYLO = listOf(Mesure(0.002, "Fin"), Mesure(0.003, "Moyen"), Mesure(0.005, "Épais"))
    val EPAISSEURS_SURLIGNEUR = listOf(Mesure(0.012, "Fin"), Mesure(0.02, "Moyen"), Mesure(0.03, "Large"))
    val TAILLES_TEXTE = listOf(Mesure(0.02, "Petit"), Mesure(0.025, "Moyen"), Mesure(0.035, "Grand"))
    val TAILLES_SYMBOLE = listOf(Mesure(0.03, "Petit"), Mesure(0.04, "Moyen"), Mesure(0.06, "Grand"))

    /** Opacité d'un surligneur (§5.5). */
    const val OPACITE_SURLIGNEUR = 0.35

    fun couleursStylo(eink: Boolean) = if (eink) STYLO_EINK else STYLO_CLASSIQUE
    fun couleursSurligneur(eink: Boolean) = if (eink) SURLIGNEUR_EINK else SURLIGNEUR_CLASSIQUE

    /** Une couleur choisie sur tablette classique, ramenée au noir ou au gris sur liseuse. */
    fun pourProfil(couleur: String, eink: Boolean, surligneur: Boolean): String {
        val permises = if (surligneur) couleursSurligneur(eink) else couleursStylo(eink)
        return if (permises.any { it.valeur.equals(couleur, ignoreCase = true) }) couleur else permises.first().valeur
    }

    /**
     * Couleur AFFICHÉE sur liseuse d'une annotation venue d'ailleurs (tablette classique, lecteur
     * web) : un surligneur devient gris ; un autre dessin devient noir, ou gris s'il était gris ou
     * clair (luminance d'au moins 0,5). L'annotation elle-même garde sa couleur.
     */
    fun affichageEink(couleur: String?, surligneur: Boolean): String {
        if (surligneur) return GRIS
        val rgb = couleur?.takeIf { Regex("#[0-9a-fA-F]{6}").matches(it) }?.substring(1)?.toInt(16) ?: return NOIR
        if (couleur.equals(GRIS, ignoreCase = true)) return GRIS
        val luminance = (0.299 * (rgb shr 16 and 0xFF) + 0.587 * (rgb shr 8 and 0xFF) + 0.114 * (rgb and 0xFF)) / 255.0
        return if (luminance >= 0.5) GRIS else NOIR
    }
}

/**
 * Ce qui est choisi dans la barre d'outils (partagé par tous les calques de l'écran : en mode deux
 * pages, les deux pages ont le même outil).
 */
data class ChoixOutils(
    val outil: Outil = Outil.AUCUN,
    val couleurStylo: String = "#000000",
    val epaisseurStylo: Double = 0.003,
    val couleurSurligneur: String = "#F2C200",
    val epaisseurSurligneur: Double = 0.02,
    val couleurTexte: String = "#000000",
    val tailleTexte: Double = 0.025,
    val symbole: String = "respiration",
    val tailleSymbole: Double = 0.04,
    val couleurSymbole: String = "#000000",
)
