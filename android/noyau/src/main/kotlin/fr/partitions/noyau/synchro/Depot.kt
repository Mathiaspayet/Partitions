package fr.partitions.noyau.synchro

import kotlinx.serialization.json.JsonObject

/**
 * Une ligne locale synchronisable (architecture §12.3, règle 3). Dans l'appli, c'est une ligne Room
 * (une table par type, mêmes colonnes) ; dans les tests, une ligne de [DepotMemoire].
 *
 * - `revisionBase` : dernière version serveur connue (null : jamais acquittée, donc une création ;
 *   [MoteurSynchro.REVISION_INCONNUE] : numéro plus fiable après une restauration du NAS, §12.3 règle 8 b) ;
 * - `donneesBase` : les données de cette version ;
 * - `versionLocale` monte à chaque modification locale, `versionEnvoyee` à chaque accusé : la ligne
 *   est « en attente » tant que la première dépasse la seconde ;
 * - `auteur` : uuid du profil de l'auteur (un changement n'est envoyé qu'avec le jeton de son auteur) ;
 * - `modifieLe`, `ecouleMs`, `boot` : de quoi dater le changement (§6.4.4). Après une modification locale,
 *   `modifieLe` est l'heure de la tablette ; pour une version reçue ou acquittée, c'est la date que le NAS lui
 *   donne (`modifie_le_contenu`), sans `ecouleMs` ni `boot` ([dateDuNas]) : après une restauration de la
 *   base, elle dit laquelle de deux versions est la plus récente (§12.3 règle 8 b) ;
 * - `idChangement` : l'identifiant tiré pour `idVersion` (un renvoi de la même version garde le même).
 */
data class LigneLocale(
    val type: String,
    val uuid: String,
    val donnees: JsonObject,
    val supprime: Boolean = false,
    val revisionBase: Long? = null,
    val donneesBase: JsonObject? = null,
    val versionLocale: Long = 0,
    val versionEnvoyee: Long = 0,
    val auteur: String? = null,
    val modifieLe: String? = null,
    val ecouleMs: Long? = null,
    val boot: Long? = null,
    val idChangement: String? = null,
    val idVersion: Long? = null,
) {
    val enAttente: Boolean get() = versionLocale > versionEnvoyee

    /** `modifieLe` est une heure du NAS (version reçue ou acquittée), pas une heure de la tablette. */
    val dateDuNas: Boolean get() = modifieLe != null && ecouleMs == null
}

/** Un changement refusé par le NAS : gardé jusqu'à une action humaine (§12.3, règle 4). */
data class Rejet(
    val uuid: String,
    val type: String,
    val idChangement: String?,
    val erreur: String?,
    val message: String,
    val changement: String,
    val quand: String,
)

/** Mode « complet » en cours (§6.3 et §12.3 règle 8), mémorisé pour reprendre après une coupure. */
object ModesComplets {
    const val REINITIALISATION = "reinitialisation"
    const val RECONCILIATION = "reconciliation"

    /**
     * Réinitialisation sans garde-fou des 50 % : demandée par son bouton ([MoteurSynchro.confirmerRetrait]), ou
     * annoncée par le NAS parce que ce que la personne peut voir a changé (« motif: droits », §6.3).
     */
    const val REINITIALISATION_CONFIRMEE = "reinitialisation_confirmee"
}

/**
 * État de la synchro de la tablette (une seule ligne). `utilisateur` : uuid du profil du jeton ;
 * `jetonRefuse` : le NAS a répondu 401, la synchro est suspendue jusqu'au ré-appairage (rien n'est
 * effacé) ; `modeComplet`, `depuisComplet`, `seuilComplet`, `epoqueCible` : tirage complet en cours ;
 * `gardeFou` : le dernier tirage complet n'a rien retiré parce que le NAS a beaucoup moins de parties
 * que la tablette (§6.3 étape 5) ; bandeau hors scène jusqu'à [MoteurSynchro.confirmerRetrait] ou au
 * prochain tirage complet qui retire normalement.
 */
data class EtatSynchro(
    val utilisateur: String? = null,
    val curseur: Long = 0,
    val seuil: Long? = null,
    val epoque: String? = null,
    val adresses: List<String> = emptyList(),
    val jetonRefuse: Boolean = false,
    val majRequise: Boolean = false,
    val modeComplet: String? = null,
    val depuisComplet: Long = 0,
    val seuilComplet: Long? = null,
    val epoqueCible: String? = null,
    val derniereSynchro: String? = null,
    val gardeFou: Boolean = false,
)

/**
 * Stockage local du moteur de synchro (Room dans l'appli). Les appels sont bloquants : le moteur
 * tourne hors du fil principal. [transaction] regroupe des écritures (une page tirée et le nouveau
 * curseur, par exemple : §12.3 règle 5) : tout ou rien.
 */
interface Depot {
    fun <T> transaction(bloc: () -> T): T

    fun ligne(uuid: String): LigneLocale?
    fun lignes(): List<LigneLocale>
    fun lignesEnAttente(): List<LigneLocale> = lignes().filter { it.enAttente }
    fun ecrire(ligne: LigneLocale)
    fun retirer(uuid: String)

    fun etat(): EtatSynchro
    fun ecrireEtat(etat: EtatSynchro)

    /** Table `vus` du mode complet (§6.3). */
    fun vus(): Set<String>
    fun ajouterVus(uuids: Collection<String>)
    fun viderVus()

    fun rejets(): List<Rejet>
    fun ajouterRejet(rejet: Rejet)

    /** Journal local (envoyé au NAS par POST /api/v1/journal). */
    fun journal(niveau: String, message: String)
}

/** Dépôt en mémoire : pour les tests et pour essayer le moteur sans Room. */
open class DepotMemoire : Depot {
    private val verrou = Any()
    private val lignes = LinkedHashMap<String, LigneLocale>()
    private var etat = EtatSynchro()
    private val vus = HashSet<String>()
    private val rejets = ArrayList<Rejet>()
    val journal = ArrayList<String>()

    override fun <T> transaction(bloc: () -> T): T = synchronized(verrou) {
        // Tout ou rien : en cas d'erreur, on remet l'état d'avant.
        val avantLignes = LinkedHashMap(lignes)
        val avantEtat = etat
        val avantVus = HashSet(vus)
        val avantRejets = ArrayList(rejets)
        try {
            bloc()
        } catch (e: Throwable) {
            lignes.clear(); lignes.putAll(avantLignes)
            etat = avantEtat
            vus.clear(); vus.addAll(avantVus)
            rejets.clear(); rejets.addAll(avantRejets)
            throw e
        }
    }

    override fun ligne(uuid: String) = synchronized(verrou) { lignes[uuid] }
    override fun lignes() = synchronized(verrou) { lignes.values.toList() }
    override fun ecrire(ligne: LigneLocale) = synchronized(verrou) { lignes[ligne.uuid] = ligne }
    override fun retirer(uuid: String) = synchronized(verrou) { lignes.remove(uuid); Unit }
    override fun etat() = synchronized(verrou) { etat }
    override fun ecrireEtat(etat: EtatSynchro) = synchronized(verrou) { this.etat = etat }
    override fun vus() = synchronized(verrou) { vus.toSet() }
    override fun ajouterVus(uuids: Collection<String>) = synchronized(verrou) { vus.addAll(uuids); Unit }
    override fun viderVus() = synchronized(verrou) { vus.clear() }
    override fun rejets() = synchronized(verrou) { rejets.toList() }
    override fun ajouterRejet(rejet: Rejet) = synchronized(verrou) { rejets.add(rejet); Unit }
    override fun journal(niveau: String, message: String) = synchronized(verrou) { journal.add("$niveau : $message"); Unit }
}
