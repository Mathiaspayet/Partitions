package fr.partitions.noyau.modeles

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

/**
 * Les `donnees` de chaque type d'objet (architecture §6.2), pour la lecture typée. Les références
 * sont des uuid en texte ; une personne est désignée par l'uuid de son Profil.
 */

@Serializable
data class DonneesUtilisateur(
    @SerialName("nom_affiche") val nomAffiche: String = "",
    val couleur: String = "",
)

@Serializable
data class DonneesInstrument(
    val nom: String = "",
    val famille: String = "",
    /** Famille de pupitres montrée ensemble (§7.4) ; vide aussi avec un NAS qui ne la connaît pas encore. */
    val groupe: String = "",
    @SerialName("transposition_defaut") val transpositionDefaut: String = "",
    @SerialName("cle_defaut") val cleDefaut: String = "",
    val synonymes: List<String> = emptyList(),
    val ordre: Int = 0,
    val actif: Boolean = true,
)

@Serializable
data class DonneesEnsemble(
    val nom: String = "",
    val type: String = "",
    val couleur: String = "",
    val description: String = "",
    val archive: Boolean = false,
)

@Serializable
data class DonneesPupitre(
    val ensemble: String? = null,
    val utilisateur: String? = null,
    val instrument: String? = null,
    val transposition: String = "",
    val cle: String = "",
    val pupitre: String = "",
    val principal: Boolean = false,
)

@Serializable
data class DonneesOeuvre(
    val titre: String = "",
    @SerialName("sous_titre") val sousTitre: String = "",
    val compositeur: String = "",
    val arrangeur: String = "",
    val parolier: String = "",
    val genre: String = "",
    val tonalite: String = "",
    val tempo: String = "",
    @SerialName("duree_secondes") val dureeSecondes: Int? = null,
    val annee: Int? = null,
    val editeur: String = "",
    val reference: String = "",
    val niveau: String = "",
    val etiquettes: List<String> = emptyList(),
    val notes: String = "",
)

@Serializable
data class DonneesRepertoire(
    val ensemble: String? = null,
    val oeuvre: String? = null,
    val statut: String = "actuel",
)

/** Réglages d'affichage d'une page (Partie.pages, §5.3), dans le repère du §5.5. */
@Serializable
data class ReglagePage(
    val rotation: Int = 0,
    val rognage: List<Double>? = null,
    @SerialName("rognage_auto") val rognageAuto: List<Double>? = null,
    val coupure: Double? = null,
    @SerialName("coupure_auto") val coupureAuto: Double? = null,
    /** Page tirée d'une feuille double par le NAS ; null : page ordinaire. Lue, jamais écrite par la tablette. */
    val decoupe: Decoupe? = null,
)

/**
 * D'où vient une page d'une partie coupée par le NAS (§5.3) : la feuille d'origine (index dans la version
 * précédente) et la région qu'elle en montre [x0, y0, x1, y1], dans le repère de cette feuille (§5.5).
 */
@Serializable
data class Decoupe(val page: Int = 0, val boite: List<Double> = emptyList())

@Serializable
data class FichierPartie(
    val sha256: String = "",
    val taille: Long = 0,
    @SerialName("nb_pages") val nbPages: Int = 0,
)

@Serializable
data class DonneesPartie(
    val oeuvre: String? = null,
    val type: String = "partie",
    val instrument: String? = null,
    val transposition: String = "",
    val cle: String = "",
    val pupitre: String = "",
    val tonalite: String = "",
    val libelle: String = "",
    val ordre: Int = 0,
    val pages: List<ReglagePage> = emptyList(),
    @SerialName("ordre_lecture") val ordreLecture: List<Int>? = null,
    @SerialName("rognage_independant") val rognageIndependant: Boolean = false,
    @SerialName("remplacee_par") val remplaceePar: String? = null,
    val notes: String = "",
    val fichier: FichierPartie = FichierPartie(),
)

@Serializable
data class DonneesChoixPartie(
    val utilisateur: String? = null,
    val oeuvre: String? = null,
    val ensemble: String? = null,
    val partie: String? = null,
)

/** T5 : durées apprises pendant un filage (§12.7). */
@Serializable
data class Minutage(
    val positions: List<Int> = emptyList(),
    @SerialName("durees_ms") val dureesMs: List<Long> = emptyList(),
)

@Serializable
data class DonneesLecture(
    val utilisateur: String? = null,
    val partie: String? = null,
    @SerialName("derniere_position") val dernierePosition: Int = 0,
    val minutage: Minutage? = null,
)

/** Un élément de setlist (§5.4) : oeuvre, pause, texte ou fichier. */
@Serializable
data class ElementSetlist(
    val cle: String,
    val type: String,
    val oeuvre: String? = null,
    val note: String? = null,
    val enchainer: Boolean? = null,
    val texte: String? = null,
    @SerialName("import") val import: String? = null,
    val titre: String? = null,
)

@Serializable
data class DonneesSetlist(
    val titre: String = "",
    val ensemble: String? = null,
    val type: String = "autre",
    val date: String? = null,
    val heure: String? = null,
    val lieu: String = "",
    val notes: String = "",
    val elements: List<ElementSetlist> = emptyList(),
    val proprietaire: String? = null,
)

@Serializable
data class DonneesAnnotation(
    val utilisateur: String? = null,
    val partie: String? = null,
    val page: Int = 0,
    val type: String = "trait",
    val donnees: JsonObject = JsonObject(emptyMap()),
    @SerialName("cree_le_client") val creeLeClient: String? = null,
)

@Serializable
data class DonneesFavori(
    val utilisateur: String? = null,
    val oeuvre: String? = null,
)

/** Un morceau archivé pour une personne dans une formation (§4.1) ; ligne supprimée : remis en cours. */
@Serializable
data class DonneesMorceauArchive(
    val utilisateur: String? = null,
    val ensemble: String? = null,
    val oeuvre: String? = null,
)

// --- Contenu d'une annotation (Annotation.donnees, §5.5) ---

/** trait et surligneur : points [x, y, pression], pression de 0 à 1. */
@Serializable
data class DessinTrait(
    val points: List<List<Double>> = emptyList(),
    val couleur: String = "#000000",
    val epaisseur: Double = 0.003,
    val opacite: Double = 1.0,
)

@Serializable
data class DessinTexte(
    val x: Double,
    val y: Double,
    val texte: String,
    val taille: Double = 0.025,
    val couleur: String = "#000000",
)

@Serializable
data class DessinSymbole(
    val x: Double,
    val y: Double,
    val symbole: String,
    val taille: Double = 0.04,
    val couleur: String = "#000000",
)

@Serializable
data class DessinLien(
    val x: Double,
    val y: Double,
    val largeur: Double,
    val hauteur: Double,
    @SerialName("cible_page") val ciblePage: Int,
    @SerialName("cible_y") val cibleY: Double? = null,
    val libelle: String = "",
)
