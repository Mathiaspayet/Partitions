package fr.partitions.noyau.modeles

import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

/**
 * Formats échangés avec l'API v1 des tablettes (architecture §6.1 à §6.6).
 *
 * Les `donnees` d'un objet restent un `JsonObject` : le moteur de synchro compare et fusionne champ par
 * champ (§12.3) sans rien perdre d'un champ qu'il ne connaît pas. Les classes typées de Fiches.kt
 * servent à les lire (`objet.lire<DonneesOeuvre>()`).
 */

/** Le JSON de l'API : champs inconnus ignorés (l'API n'évolue que par ajouts, §6.7). */
val JsonApi: Json = Json {
    ignoreUnknownKeys = true
    explicitNulls = true
    encodeDefaults = false
    coerceInputValues = true
}

/** Types d'objets synchronisés (§6.2) ; un objet d'un autre type est sauté (§6.7). */
object TypesObjet {
    const val UTILISATEUR = "utilisateur"
    const val INSTRUMENT = "instrument"
    const val ENSEMBLE = "ensemble"
    const val PUPITRE = "pupitre"
    const val OEUVRE = "oeuvre"
    const val REPERTOIRE = "repertoire"
    const val PARTIE = "partie"
    const val CHOIX_PARTIE = "choix_partie"
    const val LECTURE = "lecture"
    const val SETLIST = "setlist"
    const val ANNOTATION = "annotation"
    const val FAVORI = "favori"
    const val MORCEAU_ARCHIVE = "morceau_archive"

    val TOUS = setOf(
        UTILISATEUR, INSTRUMENT, ENSEMBLE, PUPITRE, OEUVRE, REPERTOIRE, PARTIE, CHOIX_PARTIE, LECTURE, SETLIST, ANNOTATION, FAVORI, MORCEAU_ARCHIVE,
    )

    /** Ce qu'une tablette peut créer (§6.4.1) : seulement les siens, sauf les setlists (toutes). */
    val CREES_PAR_TABLETTE = setOf(ANNOTATION, FAVORI, CHOIX_PARTIE, LECTURE, SETLIST, MORCEAU_ARCHIVE)

    /**
     * Ce qu'une tablette rend au NAS pour un AUTRE compte après une restauration de la base (§6.4.1,
     * exception de la restitution ; §12.3 règle 8 c) : les objets d'une personne, jamais une setlist.
     */
    val RESTITUABLES = setOf(ANNOTATION, FAVORI, CHOIX_PARTIE, LECTURE, MORCEAU_ARCHIVE)

    /** Ce qu'une tablette peut écrire : les types qu'elle crée, plus trois champs des parties. */
    val ECRITS_PAR_TABLETTE = CREES_PAR_TABLETTE + PARTIE

    /** Champs d'une partie qu'une tablette peut modifier (§6.4.1). */
    val CHAMPS_PARTIE_ECRITS = setOf("pages", "ordre_lecture", "rognage_independant")

    /** Réglages d'une page qu'une tablette peut changer (Partie.pages, §5.3), envoyés page par page (§6.4.2). */
    val CLES_PAGE = listOf("rotation", "rognage", "coupure")
}

/** Un objet tel qu'il circule dans le tirage et dans les réponses d'envoi (§6.2). */
@Serializable
data class ObjetSynchro(
    val type: String,
    val uuid: String,
    val revision: Long = 0,
    val supprime: Boolean = false,
    @SerialName("modifie_le_contenu") val modifieLeContenu: String? = null,
    val donnees: JsonObject = JsonObject(emptyMap()),
) {
    inline fun <reified T> lire(): T = JsonApi.decodeFromJsonElement(kotlinx.serialization.serializer<T>(), donnees)
}

/** Réponse de GET /api/v1/synchro (§6.2). */
@Serializable
data class ReponseTirage(
    val revision: Long,
    @SerialName("revision_serveur") val revisionServeur: Long = 0,
    val seuil: Long = 0,
    val epoque: String? = null,
    val encore: Boolean = false,
    val reinitialiser: Boolean = false,
    val objets: List<ObjetSynchro> = emptyList(),
    /** Compteur de la sauvegarde restaurée en dernier (§6.5) ; absent d'un NAS qui ne le publie pas (compte pour 0). */
    @SerialName("revision_restauration") val revisionRestauration: Long? = null,
    /** Pourquoi une réinitialisation est demandée : [MOTIF_DROITS], ou absent (corbeille vidée, NAS plus ancien…). */
    val motif: String? = null,
) {
    companion object {
        /** Ce que la personne peut voir sur le NAS a changé (formation ouverte ou fermée, rôle, partage ; §6.3). */
        const val MOTIF_DROITS = "droits"
    }
}

/** Un changement envoyé par la tablette (§6.4.2). `base` est absente pour une création. */
@Serializable
data class Changement(
    val type: String,
    val uuid: String,
    @SerialName("id_changement") val idChangement: String,
    val supprime: Boolean,
    @SerialName("base_revision") val baseRevision: Long?,
    @SerialName("modifie_le") val modifieLe: String?,
    @SerialName("age_ms") val ageMs: Long?,
    val donnees: JsonObject,
    val base: JsonObject? = null,
)

/**
 * Corps de POST /api/v1/synchro (§6.4). `restitution` (écrit seulement s'il est vrai) : l'envoi rend au NAS,
 * après une restauration de la base, des objets d'un autre compte dont la tablette a la seule copie (§6.5).
 */
@Serializable
data class RequeteEnvoi(
    @SerialName("horloge_envoi") val horlogeEnvoi: String?,
    val changements: List<Changement>,
    val restitution: Boolean = false,
)

/** Statuts d'un changement envoyé (§6.4). */
object Statuts {
    const val APPLIQUE = "applique"
    const val CONFLIT = "conflit"
    const val REFUSE = "refuse"
}

@Serializable
data class ResultatChangement(
    val uuid: String,
    @SerialName("id_changement") val idChangement: String? = null,
    val statut: String,
    val erreur: String? = null,
    val revision: Long? = null,
    val message: String = "",
    val objet: ObjetSynchro? = null,
)

@Serializable
data class ReponseEnvoi(val resultats: List<ResultatChangement> = emptyList())

// --- Appairage, identité, « moi » (§6.1, §6.6) ---

@Serializable
data class RequeteAppairage(
    val code: String,
    val nom: String,
    val modele: String,
    @SerialName("version_app") val versionApp: String,
)

@Serializable
data class AppareilDistant(
    val uuid: String,
    val nom: String = "",
    val perimetre: String = Perimetres.MES_PARTIES,
    @SerialName("inclure_autre_compte") val inclureAutreCompte: Boolean = true,
)

@Serializable
data class UtilisateurDistant(
    val uuid: String,
    @SerialName("nom_affiche") val nomAffiche: String = "",
)

@Serializable
data class ReponseAppairage(
    val jeton: String,
    val appareil: AppareilDistant,
    val utilisateur: UtilisateurDistant,
    val adresses: List<String> = emptyList(),
    val epoque: String? = null,
)

@Serializable
data class RequeteIdentite(val appareil: String, val defi: String)

@Serializable
data class ReponseIdentite(val preuve: String)

@Serializable
data class EtatServeur(
    val version: String = "",
    val revision: Long = 0,
    val seuil: Long = 0,
    val epoque: String? = null,
    @SerialName("version_app_minimale") val versionAppMinimale: Long? = null,
)

@Serializable
data class ReponseMoi(
    val utilisateur: UtilisateurDistant? = null,
    val appareil: AppareilDistant? = null,
    val serveur: EtatServeur = EtatServeur(),
    val adresses: List<String> = emptyList(),
)

/** Périmètres possibles d'une tablette (§7.3). */
object Perimetres {
    const val TOUT = "tout"
    const val MES_ENSEMBLES = "mes_ensembles"
    const val MES_PARTIES = "mes_parties"
    const val AUCUN = "aucun"
}

/**
 * État calculé par la tablette après chaque synchro, envoyé par PATCH /moi (§6.1). Tous ses champs
 * partent toujours, zéros compris (`@EncodeDefault`) : le NAS lit un champ absent comme « inconnu »
 * (page Tablettes : « En attente : inconnu »), pas comme zéro.
 */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
data class EtatTablette(
    @EncodeDefault val setlists: List<EtatSetlist> = emptyList(),
    @EncodeDefault @SerialName("fichiers_manquants") val fichiersManquants: Int = 0,
    @EncodeDefault @SerialName("place_libre") val placeLibre: Long = 0,
    @EncodeDefault @SerialName("en_attente") val enAttente: Int = 0,
    @EncodeDefault val rejets: Int = 0,
)

@Serializable
data class EtatSetlist(val uuid: String, val manquants: Int)

/** Corps de PATCH /api/v1/moi : seuls les champs donnés sont envoyés. */
@Serializable
data class RequeteMoi(
    val nom: String? = null,
    val perimetre: String? = null,
    @SerialName("inclure_autre_compte") val inclureAutreCompte: Boolean? = null,
    @SerialName("version_app") val versionApp: String? = null,
    val etat: EtatTablette? = null,
)

// --- Imports, application, journal ---

@Serializable
data class ImportDistant(
    val uuid: String,
    val etat: String = "",
    val nom: String = "",
    val oeuvres: List<String> = emptyList(),
    val parties: List<String> = emptyList(),
    @SerialName("doublon_parties") val doublonParties: List<String> = emptyList(),
)

@Serializable
data class ReponseImport(@SerialName("import") val import: ImportDistant)

@Serializable
data class ReponseImports(val imports: List<ImportDistant> = emptyList())

/** GET /api/v1/application (§6.1, §12.11). */
@Serializable
data class VersionApplication(
    @SerialName("version_code") val versionCode: Long,
    @SerialName("version_nom") val versionNom: String = "",
    val sha256: String,
    val taille: Long,
)

@Serializable
data class EvenementJournal(
    val quand: String,
    val niveau: String,
    val message: String,
    val details: JsonObject? = null,
)

@Serializable
data class RequeteJournal(val evenements: List<EvenementJournal>)

/** Corps d'une erreur de l'API (§6.1). */
@Serializable
data class CorpsErreur(val erreur: String = "", val message: String = "", val detail: String? = null)
