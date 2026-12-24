package fr.partitions.lecteur.reglages

import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.tournepage.ReglagesPedale

/** Profil d'écran (§12.9) : EINK coupe toute animation et passe en 4 gris. */
enum class ProfilEcran { CLASSIQUE, EINK }

/** Thème de lecture des partitions (L6), appliqué par ColorMatrix (§12.5). */
enum class ThemeLecture(val libelle: String) {
    ORIGINAL("Original"),
    SEPIA("Sépia"),
    GRIS_CLAIR("Gris clair"),
    ANTHRACITE("Anthracite"),
    NOIR("Noir"),
    CONTRASTE("Contraste élevé"),
}

/** Clair ou sombre, pour l'appli seulement : le lecteur garde ses thèmes de page. Sans effet sur liseuse (§12.9). */
enum class Apparence(val libelle: String) {
    APPAREIL("Comme l'appareil"),
    CLAIRE("Claire"),
    SOMBRE("Sombre"),
}

/** Zones tactiles de tourne-page (T1). */
data class ZonesTactiles(
    val actives: Boolean = true,
    /** Largeur de chaque zone, en % de l'écran (gauche = précédente, droite = suivante). */
    val largeurPourcent: Int = 30,
    /** Un balayage horizontal tourne aussi la page. */
    val balayage: Boolean = true,
)

/**
 * Tous les réglages propres à CETTE tablette (jamais synchronisés, perdus avec elle : §12.4). Ils
 * vivent dans DataStore, sauf le jeton (chiffré, [CoffreJeton]) et l'état de la synchro (Room).
 */
data class ReglagesAppareil(
    /** Profil d'écran ; présélectionné au premier lancement (liseuse reconnue → EINK). */
    val profilEcran: ProfilEcran = ProfilEcran.CLASSIQUE,
    /** La personne a confirmé le profil (« Est-ce une liseuse ? ») : la présélection ne s'applique plus. */
    val profilEcranChoisi: Boolean = false,
    val apparence: Apparence = Apparence.APPAREIL,
    val themeLecture: ThemeLecture = ThemeLecture.ORIGINAL,
    /** Mode de page (une page, deux pages, demi-page, défilement) et avance d'une ou deux pages. */
    val modePage: ModePage = ModePage(),
    /** Touches de pédale apprises (T2), anti-rebond, touches de volume (T3). */
    val pedale: ReglagesPedale = ReglagesPedale(),
    val zones: ZonesTactiles = ZonesTactiles(),
    /** En scène, seule la pédale tourne les pages (zones tactiles coupées). */
    val pedaleSeulementEnScene: Boolean = false,
    /** Geste de tête (T4), désactivé par défaut. */
    val gesteTete: Boolean = false,
    /** Tourne-page minuté (T5) et sa vitesse en % (50 à 200). */
    val tourneMinute: Boolean = false,
    val vitesseMinutePourcent: Int = 100,
    /** Stylet seulement (A2) : le doigt tourne les pages, le stylet écrit. */
    val styletSeulement: Boolean = false,
    /** Nettoyage complet de l'écran e-ink toutes les N pages (0 = jamais, §12.9). */
    val nettoyageEinkPages: Int = 5,
    /** Mode scène en cours (gardé pour restaurer « Ne pas déranger » après un plantage, §12.10). */
    val modeScene: Boolean = false,
    /** Filtre « Ne pas déranger » d'avant l'entrée en scène, à remettre en sortant (null : rien à remettre). */
    val filtreNePasDeranger: Int? = null,
    /** Couper les notifications en scène (si l'accès est accordé). */
    val nePasDerangerEnScene: Boolean = true,
    /** Proposer l'épinglage d'écran en scène. */
    val epinglageEnScene: Boolean = false,
    /** Ce que la tablette garde hors ligne (§7.3). */
    val perimetre: String = Perimetres.MES_PARTIES,
    val inclureAutreCompte: Boolean = true,
    /** Les partitions et les mises à jour de l'appli viennent aussi en 4G ou 5G ; sinon, elles attendent le Wi-Fi (§12.4). */
    val telechargerEnMobile: Boolean = true,
    /** Montrer les annotations de l'autre compte (en lecture seule). */
    val annotationsAutreCompte: Boolean = false,
    /** uuid et nom de la tablette sur le NAS (donnés à l'appairage). */
    val appareilUuid: String? = null,
    val appareilNom: String = "",
    /** Le premier lancement est allé jusqu'au bout. */
    val premierLancementTermine: Boolean = false,
)
