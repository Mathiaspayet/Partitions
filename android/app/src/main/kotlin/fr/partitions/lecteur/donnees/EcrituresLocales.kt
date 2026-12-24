package fr.partitions.lecteur.donnees

import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.regles.Identifiants
import fr.partitions.noyau.synchro.ApiSynchro
import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import java.util.UUID

/** La tablette n'est pas encore appairée : rien ne peut être écrit au nom de quelqu'un. */
class TabletteNonAppairee : IllegalStateException("La tablette n'est pas encore reliée à un compte du NAS.")

/**
 * L'API d'écriture locale de l'appli : TOUTE modification d'un objet synchronisable passe par ici
 * (annotations, favoris, morceaux archivés, setlists, choix de partie, position de lecture, réglages de pages).
 *
 * Elle s'appuie sur les règles du noyau ([MoteurSynchro.creer], [MoteurSynchro.modifier],
 * [MoteurSynchro.supprimer]) : chaque écriture fait monter `version_locale` dans la même transaction,
 * date le changement (§6.4.4) et le met dans la file d'envoi. Ça marche sans réseau ; la synchro
 * l'enverra plus tard.
 *
 * Les fonctions sont `suspend` et tournent sur [io] : on peut les appeler depuis l'interface.
 */
class EcrituresLocales(
    private val depot: Depot,
    private val horloges: Horloges,
    private val io: CoroutineDispatcher = Dispatchers.IO,
    private val nouvelUuid: () -> String = { UUID.randomUUID().toString() },
) {
    // Le moteur sert ici seulement pour ses règles d'écriture locale : il n'appelle jamais le réseau
    // (ApiHorsLigne) et ne prend pas le verrou de la synchro (une écriture n'attend jamais une synchro).
    private val regles = MoteurSynchro(depot, ApiHorsLigne, horloges, verrou = Mutex())

    /** Encodeur qui écrit tous les champs (une création envoie l'objet complet, §6.4.2). */
    private val jsonComplet = Json(JsonApi) { encodeDefaults = true }

    /** uuid du profil de la tablette (celui du jeton), ou [TabletteNonAppairee]. */
    private fun moi(): String = depot.etat().utilisateur ?: throw TabletteNonAppairee()

    // ------------------------------------------------------------------------------------------
    // Écritures génériques
    // ------------------------------------------------------------------------------------------

    /** Crée un objet (annotation, setlist…). Renvoie la ligne écrite. */
    suspend fun creer(type: String, donnees: JsonObject, uuid: String = nouvelUuid()): LigneLocale =
        withContext(io) { regles.creer(type, uuid, donnees) }

    /**
     * Modifie des champs d'un objet. Pour une partie, `{"pages": {"2": {"rotation": 90}}}` ne change
     * que la page 2 (§6.4.2).
     */
    suspend fun modifier(uuid: String, champs: JsonObject): LigneLocale = withContext(io) { regles.modifier(uuid, champs) }

    /** Supprime un objet (il part au NAS comme suppression ; rien n'est effacé tant qu'il n'est pas acquitté). */
    suspend fun supprimer(uuid: String): LigneLocale = withContext(io) { regles.supprimer(uuid) }

    // ------------------------------------------------------------------------------------------
    // Annotations (§5.5)
    // ------------------------------------------------------------------------------------------

    /**
     * Nouvelle annotation de la personne de la tablette. `dessin` : le JSON du §5.5 (points en repère
     * de page, de 0 à 1). `type` : trait, surligneur, texte, symbole ou lien.
     */
    suspend fun creerAnnotation(
        partie: String,
        page: Int,
        type: String,
        dessin: JsonObject,
        uuid: String = nouvelUuid(),
    ): LigneLocale = withContext(io) {
        val donnees = buildJsonObject {
            put("utilisateur", moi())
            put("partie", partie)
            put("page", page)
            put("type", type)
            put("donnees", dessin)
            put("cree_le_client", OutilsJson.texteDate(horloges.maintenant()))
        }
        regles.creer(TypesObjet.ANNOTATION, uuid, donnees)
    }

    /** Remplace le dessin d'une annotation (déplacement, changement de couleur…). */
    suspend fun modifierAnnotation(uuid: String, dessin: JsonObject): LigneLocale =
        modifier(uuid, buildJsonObject { put("donnees", dessin) })

    // ------------------------------------------------------------------------------------------
    // Objets à uuid déterministe (§6.4.1) : favori, morceau archivé, choix de partie, position de lecture
    // ------------------------------------------------------------------------------------------

    /**
     * Crée l'objet s'il n'existe pas, sinon modifie ses champs (et le « ressuscite » s'il était en
     * attente de suppression). Le tout dans une seule transaction.
     */
    private fun creerOuModifier(type: String, uuid: String, complet: JsonObject, champs: JsonObject): LigneLocale =
        depot.transaction {
            val existante = depot.ligne(uuid)
            when {
                existante == null -> regles.creer(type, uuid, complet)
                existante.supprime -> {
                    depot.ecrire(existante.copy(supprime = false))
                    regles.modifier(uuid, complet)
                }
                else -> regles.modifier(uuid, champs)
            }
        }

    /** Ajoute ou retire une œuvre des favoris de la personne de la tablette. */
    suspend fun definirFavori(oeuvre: String, favori: Boolean): LigneLocale? = withContext(io) {
        val utilisateur = moi()
        val complet = buildJsonObject { put("utilisateur", utilisateur); put("oeuvre", oeuvre) }
        mettreOuRetirer(TypesObjet.FAVORI, Identifiants.favori(utilisateur, oeuvre), complet, favori)
    }

    /**
     * Archive un morceau pour la personne de la tablette, dans une formation (§4.1), ou le remet en cours.
     * Personnel : la liste des autres ne change pas ; aucun PDF ne quitte la tablette.
     */
    suspend fun definirArchive(ensemble: String, oeuvre: String, archive: Boolean): LigneLocale? = withContext(io) {
        val utilisateur = moi()
        val complet = buildJsonObject { put("utilisateur", utilisateur); put("ensemble", ensemble); put("oeuvre", oeuvre) }
        mettreOuRetirer(TypesObjet.MORCEAU_ARCHIVE, Identifiants.morceauArchive(utilisateur, ensemble, oeuvre), complet, archive)
    }

    /** Un objet qui est là ou non (favori, morceau archivé) : créé, ressuscité ou supprimé, en une transaction. */
    private fun mettreOuRetirer(type: String, uuid: String, complet: JsonObject, present: Boolean): LigneLocale? = depot.transaction {
        val existante = depot.ligne(uuid)
        when {
            present && existante?.supprime == false -> existante // déjà fait : rien à renvoyer au NAS
            present -> creerOuModifier(type, uuid, complet, JsonObject(emptyMap()))
            existante == null || existante.supprime -> existante
            else -> regles.supprimer(uuid)
        }
    }

    /**
     * Mémorise la partie que la personne joue pour cette œuvre (§7.2), dans une formation ou partout
     * (`ensemble` null). `partie` null : « je ne joue pas ce morceau » (tacet).
     */
    suspend fun choisirPartie(oeuvre: String, ensemble: String?, partie: String?): LigneLocale = withContext(io) {
        val utilisateur = moi()
        val uuid = Identifiants.choixPartie(utilisateur, oeuvre, ensemble)
        val complet = buildJsonObject {
            put("utilisateur", utilisateur)
            put("oeuvre", oeuvre)
            put("ensemble", ensemble)
            put("partie", partie)
        }
        creerOuModifier(TypesObjet.CHOIX_PARTIE, uuid, complet, buildJsonObject { put("partie", partie) })
    }

    /** Mémorise la dernière position de lecture d'une partie (et, si donné, le minutage du défilement). */
    suspend fun enregistrerLecture(partie: String, position: Int, minutage: Minutage? = null): LigneLocale = withContext(io) {
        val utilisateur = moi()
        val uuid = Identifiants.lecture(utilisateur, partie)
        val champs = buildJsonObject {
            put("derniere_position", position)
            if (minutage != null) put("minutage", jsonComplet.encodeToJsonElement(Minutage.serializer(), minutage))
        }
        val complet = buildJsonObject {
            put("utilisateur", utilisateur)
            put("partie", partie)
            champs.forEach { (cle, valeur) -> put(cle, valeur) }
        }
        creerOuModifier(TypesObjet.LECTURE, uuid, complet, champs)
    }

    // ------------------------------------------------------------------------------------------
    // Setlists (§5.4) : toutes modifiables depuis la tablette
    // ------------------------------------------------------------------------------------------

    /**
     * Une setlist en JSON pour le NAS. Dans les éléments (§5.4), un champ absent n'est PAS écrit :
     * le NAS refuse `"note": null` ou un champ d'un autre type (`"texte"` dans un élément « oeuvre »).
     */
    private fun jsonSetlist(setlist: DonneesSetlist): JsonObject {
        val brut = jsonComplet.encodeToJsonElement(DonneesSetlist.serializer(), setlist).jsonObject
        val elements = (brut["elements"] as? JsonArray)?.map { e -> JsonObject(e.jsonObject.filterValues { it !is JsonNull }) }
        return if (elements == null) brut else JsonObject(brut + ("elements" to JsonArray(elements)))
    }

    /** Crée une setlist complète. Renvoie la ligne écrite (son uuid est `ligne.uuid`). */
    suspend fun creerSetlist(setlist: DonneesSetlist, uuid: String = nouvelUuid()): LigneLocale = withContext(io) {
        regles.creer(TypesObjet.SETLIST, uuid, jsonSetlist(setlist))
    }

    /**
     * Change une setlist d'après sa version du moment, lue et réécrite dans la MÊME transaction : ce qu'une synchro
     * vient de poser n'est jamais écrasé. `changement` rend null (ou la même setlist) s'il n'y a rien à écrire ; seuls
     * les champs qui ont changé partent au NAS. Faux si la setlist n'est plus sur la tablette.
     */
    suspend fun changerSetlist(uuid: String, changement: (DonneesSetlist) -> DonneesSetlist?): Boolean = withContext(io) {
        depot.transaction {
            val actuelle = depot.ligne(uuid)?.takeUnless { it.supprime }?.let { ligne ->
                runCatching { JsonApi.decodeFromJsonElement(DonneesSetlist.serializer(), ligne.donnees) }.getOrNull()
            }
            val changee = actuelle?.let(changement)
            if (changee != null && changee != actuelle) regles.modifier(uuid, jsonSetlist(changee))
            actuelle != null
        }
    }

    // ------------------------------------------------------------------------------------------
    // Parties : seulement les réglages de pages, l'ordre de lecture et le rognage indépendant (§6.4.1)
    // ------------------------------------------------------------------------------------------

    /**
     * Change des réglages de pages : `reglages[2] = {"rotation": 90}` ne touche que la rotation de la
     * page 2 (clés permises : rotation, rognage, coupure ; une valeur JsonNull revient à l'automatique).
     */
    suspend fun modifierPages(partie: String, reglages: Map<Int, JsonObject>): LigneLocale = modifier(
        partie,
        buildJsonObject { put("pages", JsonObject(reglages.mapKeys { (page, _) -> page.toString() })) },
    )

    /** Ordre de lecture (positions de pages, reprises comprises) ; null : l'ordre du PDF. */
    suspend fun modifierOrdreLecture(partie: String, ordre: List<Int>?): LigneLocale = modifier(
        partie,
        buildJsonObject {
            put("ordre_lecture", ordre?.let { liste -> JsonArray(liste.map { JsonPrimitive(it) }) } ?: JsonNull)
        },
    )

    suspend fun modifierRognageIndependant(partie: String, independant: Boolean): LigneLocale =
        modifier(partie, buildJsonObject { put("rognage_independant", independant) })
}

/** Le moteur des écritures locales ne parle jamais au NAS : tout appel serait une erreur de programmation. */
private object ApiHorsLigne : ApiSynchro {
    private fun interdit(): Nothing = throw IllegalStateException("Les écritures locales ne passent jamais par le réseau.")
    override fun moi(): ReponseMoi = interdit()
    override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage = interdit()
    override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi = interdit()
    override fun modifierMoi(requete: RequeteMoi): ReponseMoi = interdit()
}
