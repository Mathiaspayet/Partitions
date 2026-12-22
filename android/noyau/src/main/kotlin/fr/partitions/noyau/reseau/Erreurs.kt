package fr.partitions.noyau.reseau

import fr.partitions.noyau.modeles.CorpsErreur
import fr.partitions.noyau.modeles.JsonApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.IOException

/**
 * Erreurs de l'API (architecture §6.1) : codes de la liste fermée `contrats/erreurs.json`, copiée
 * dans les ressources du noyau à la construction. `message` dit ce qui s'est passé, `action` ce que
 * la personne peut faire.
 */
@Serializable
data class DefinitionErreur(
    val code: String,
    @kotlinx.serialization.SerialName("statut_http") val statutHttp: Int? = null,
    val message: String,
    val action: String = "",
)

@Serializable
private data class ListeErreurs(
    val reponses: List<DefinitionErreur> = emptyList(),
    @kotlinx.serialization.SerialName("par_changement") val parChangement: List<DefinitionErreur> = emptyList(),
)

object CatalogueErreurs {
    /** Les erreurs connues, par code. */
    val erreurs: Map<String, DefinitionErreur> by lazy {
        val texte = CatalogueErreurs::class.java.getResourceAsStream("/contrats/erreurs.json")?.use { it.readBytes().decodeToString() }
            ?: error("contrats/erreurs.json absent des ressources du noyau")
        val liste = Json { ignoreUnknownKeys = true }.decodeFromString(ListeErreurs.serializer(), texte)
        (liste.reponses + liste.parChangement).associateBy { it.code }
    }

    fun definition(code: String?): DefinitionErreur? = code?.let { erreurs[it] }
}

/**
 * Réponse d'erreur du NAS. `code` vient du corps (`{"erreur": …}`) ou, à défaut, du statut HTTP ;
 * `message` et `action` viennent du catalogue (le texte du serveur est gardé dans `detailServeur`).
 *
 * `duNas` : la réponse portait un code d'erreur de Partitions. Faux : rien ne dit que c'est notre NAS qui a
 * répondu (page d'erreur du proxy de DSM, box, autre appareil à la même adresse sur un Wi-Fi étranger), et le
 * code n'est qu'une supposition d'après le statut.
 */
class ErreurApi(
    val statut: Int,
    val code: String,
    val detailServeur: String = "",
    val retryAfterS: Long? = null,
    val duNas: Boolean = true,
) : Exception("Erreur $statut ($code) : $detailServeur") {
    val definition: DefinitionErreur? get() = CatalogueErreurs.definition(code)
    val texte: String get() = definition?.message ?: "Le NAS a refusé la demande."
    val action: String get() = definition?.action ?: ""

    /** Le jeton n'est plus accepté : la tablette est déconnectée (rien n'est effacé, §12.3 règle 9). */
    val jetonRefuse: Boolean get() = statut == 401
    val tropGros: Boolean get() = statut == 413
    val miseAJourRequise: Boolean get() = statut == 426

    companion object {
        /** L'erreur décrite par une réponse non réussie du NAS (corps `{"erreur", "message"}` s'il est lisible). */
        fun depuis(reponse: okhttp3.Response): ErreurApi {
            val texte = runCatching { reponse.body.string() }.getOrDefault("")
            val corps = runCatching { JsonApi.decodeFromString(CorpsErreur.serializer(), texte) }.getOrNull()
            val code = corps?.erreur?.takeIf { it.isNotEmpty() }
            return ErreurApi(
                reponse.code, code ?: codeDuStatut(reponse.code), corps?.message ?: texte.take(200),
                reponse.header("Retry-After")?.toLongOrNull(), duNas = code != null,
            )
        }

        /** Code par défaut d'un statut sans corps lisible (proxy, page d'erreur…). */
        fun codeDuStatut(statut: Int): String = when (statut) {
            401 -> "jeton_invalide"
            404 -> "fichier_introuvable"
            409 -> "fichier_altere"
            413 -> "requete_trop_grosse"
            426 -> "version_trop_ancienne"
            429 -> "trop_d_essais"
            503 -> "serveur_occupe"
            else -> "erreur_serveur"
        }
    }
}

/**
 * Le NAS n'a pas répondu (éteint, hors de portée, coupure) : rien n'est perdu, on réessaiera.
 *
 * `demandePartie` (appairage seulement) : la demande est partie mais la réponse s'est perdue. Le NAS l'a
 * peut-être acceptée, et le code a alors servi.
 */
class NasInjoignable(message: String, cause: Throwable? = null, val demandePartie: Boolean = false) : IOException(message, cause) {
    companion object {
        const val TEXTE = "NAS éteint ou hors de portée : tout est disponible hors ligne."
    }
}
