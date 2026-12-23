package fr.partitions.lecteur.donnees

import androidx.room3.ColumnInfo
import androidx.room3.Embedded
import androidx.room3.Entity
import androidx.room3.Index
import androidx.room3.PrimaryKey

/*
 * Tables de la base locale (architecture §12.3, §12.4, §12.11).
 *
 * Une table par type synchronisable (§6.2), toutes avec les mêmes colonnes de synchro
 * ([ColonnesSynchro], règle 3 du §12.3) et le JSON complet de l'objet (`donnees`). Quelques champs
 * sont recopiés dans des colonnes à part pour les recherches et les tris (titre, partie d'une
 * annotation…) : ils sont recalculés à chaque écriture par [DepotRoom], jamais écrits à la main.
 *
 * AUCUNE clé étrangère (§12.3 règle 6) : les références sont des uuid en texte, et l'interface fait
 * des jointures internes (un objet dont le parent n'est pas encore arrivé reste invisible).
 *
 * Ajouter une colonne ou une table = nouvelle version de [BaseLecteur] + une Migration explicite +
 * son test (voir docs/architecture.md, « Structure de l'appli »).
 */

/** Colonnes de synchro communes à toutes les tables synchronisables (§12.3 règle 3). */
data class ColonnesSynchro(
    /** JSON complet de l'objet (les `donnees` du §6.2), tel que la tablette le voit. */
    val donnees: String,
    /** Vrai : supprimé localement (en attente d'envoi). Une ligne acquittée supprimée est retirée. */
    val supprime: Boolean = false,
    /** Dernière révision serveur connue ; null : jamais acquittée (une création). */
    @ColumnInfo(name = "revision_base") val revisionBase: Long? = null,
    /** JSON de la version serveur `revision_base`. */
    @ColumnInfo(name = "donnees_base") val donneesBase: String? = null,
    /** Monte à chaque modification locale. */
    @ColumnInfo(name = "version_locale") val versionLocale: Long = 0,
    /** Dernière version locale acquittée par le NAS ; « en attente » tant qu'elle est en dessous. */
    @ColumnInfo(name = "version_envoyee") val versionEnvoyee: Long = 0,
    /** uuid du profil de l'auteur (un changement ne part qu'avec le jeton de son auteur). */
    val auteur: String? = null,
    /** Heure murale de la dernière modification locale (ISO 8601). */
    @ColumnInfo(name = "modifie_le") val modifieLe: String? = null,
    /** `SystemClock.elapsedRealtime()` au moment de la modification (§6.4.4). */
    @ColumnInfo(name = "ecoule_ms") val ecouleMs: Long? = null,
    /** `Settings.Global.BOOT_COUNT` au moment de la modification (§6.4.4). */
    val boot: Long? = null,
    /** id_changement tiré pour la version `id_version` (gardé pour un renvoi). */
    @ColumnInfo(name = "id_changement") val idChangement: String? = null,
    @ColumnInfo(name = "id_version") val idVersion: Long? = null,
)

// --- Une table par type synchronisable (§6.2) ---

@Entity(tableName = "utilisateur")
data class LigneUtilisateur(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    @ColumnInfo(name = "nom_affiche") val nomAffiche: String,
    val couleur: String,
)

@Entity(tableName = "instrument")
data class LigneInstrument(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val nom: String,
    val ordre: Int,
)

@Entity(tableName = "ensemble")
data class LigneEnsemble(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val nom: String,
    val type: String,
    val couleur: String,
    val archive: Boolean,
)

@Entity(tableName = "pupitre", indices = [Index("utilisateur"), Index("ensemble")])
data class LignePupitre(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val ensemble: String?,
    val utilisateur: String?,
    val instrument: String?,
)

@Entity(tableName = "oeuvre", indices = [Index("titre_tri")])
data class LigneOeuvre(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val titre: String,
    /** Titre normalisé pour le tri et la recherche (noyau, Normalisation.titreTri). */
    @ColumnInfo(name = "titre_tri") val titreTri: String,
    val compositeur: String,
    val arrangeur: String,
)

@Entity(tableName = "repertoire", indices = [Index("ensemble"), Index("oeuvre")])
data class LigneRepertoire(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val ensemble: String?,
    val oeuvre: String?,
    val statut: String,
)

@Entity(tableName = "partie", indices = [Index("oeuvre"), Index("sha256")])
data class LignePartie(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val oeuvre: String?,
    val type: String,
    val instrument: String?,
    val libelle: String,
    val ordre: Int,
    /** Empreinte du PDF (vide : pas encore de fichier). */
    val sha256: String,
    val taille: Long,
    @ColumnInfo(name = "nb_pages") val nbPages: Int,
    @ColumnInfo(name = "remplacee_par") val remplaceePar: String?,
)

@Entity(tableName = "choix_partie", indices = [Index("utilisateur", "oeuvre")])
data class LigneChoixPartie(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val utilisateur: String?,
    val oeuvre: String?,
    val ensemble: String?,
    /** null : « je ne joue pas ce morceau » (tacet). */
    val partie: String?,
)

@Entity(tableName = "lecture", indices = [Index("partie")])
data class LigneLecture(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val utilisateur: String?,
    val partie: String?,
    @ColumnInfo(name = "derniere_position") val dernierePosition: Int,
)

@Entity(tableName = "setlist", indices = [Index("date")])
data class LigneSetlist(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val titre: String,
    val ensemble: String?,
    val type: String,
    /** AAAA-MM-JJ, ou null (sans date). */
    val date: String?,
    val heure: String?,
    val proprietaire: String?,
)

@Entity(tableName = "annotation", indices = [Index("partie", "page")])
data class LigneAnnotation(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val utilisateur: String?,
    val partie: String?,
    val page: Int,
    val type: String,
)

@Entity(tableName = "favori", indices = [Index("utilisateur")])
data class LigneFavori(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val utilisateur: String?,
    val oeuvre: String?,
)

/** Un morceau archivé pour une personne dans une formation (§4.1) ; remis en cours : ligne supprimée. */
@Entity(tableName = "morceau_archive", indices = [Index("utilisateur")])
data class LigneMorceauArchive(
    @PrimaryKey val uuid: String,
    @Embedded val sync: ColonnesSynchro,
    val utilisateur: String?,
    val ensemble: String?,
    val oeuvre: String?,
)

// --- Tables propres à la tablette (jamais synchronisées) ---

/** Type de chaque objet synchronisable présent, pour retrouver sa table à partir de son seul uuid. */
@Entity(tableName = "objet_local", indices = [Index("type")])
data class ObjetLocal(
    @PrimaryKey val uuid: String,
    val type: String,
)

/** État de la synchro (une seule ligne, id = 1) : EtatSynchro du noyau. */
@Entity(tableName = "etat_synchro")
data class LigneEtatSynchro(
    @PrimaryKey val id: Int = 1,
    val utilisateur: String? = null,
    val curseur: Long = 0,
    val seuil: Long? = null,
    val epoque: String? = null,
    /** Adresses du NAS, liste JSON (dans l'ordre donné par le NAS). */
    val adresses: String = "[]",
    @ColumnInfo(name = "jeton_refuse") val jetonRefuse: Boolean = false,
    @ColumnInfo(name = "maj_requise") val majRequise: Boolean = false,
    @ColumnInfo(name = "mode_complet") val modeComplet: String? = null,
    @ColumnInfo(name = "depuis_complet") val depuisComplet: Long = 0,
    @ColumnInfo(name = "seuil_complet") val seuilComplet: Long? = null,
    @ColumnInfo(name = "epoque_cible") val epoqueCible: String? = null,
    @ColumnInfo(name = "derniere_synchro") val derniereSynchro: String? = null,
    @ColumnInfo(name = "garde_fou") val gardeFou: Boolean = false,
)

/** Table `vus` du mode complet (§6.3). */
@Entity(tableName = "vu")
data class Vu(@PrimaryKey val uuid: String)

/**
 * Changement refusé par le NAS (§12.3 règle 4) : gardé jusqu'à une action humaine. `ecarte_le` est
 * rempli quand la personne a pris connaissance du rejet ; la ligne reste quand même.
 */
@Entity(tableName = "rejet", indices = [Index("uuid")])
data class LigneRejet(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val uuid: String,
    val type: String,
    @ColumnInfo(name = "id_changement") val idChangement: String?,
    val erreur: String?,
    val message: String,
    /** Le changement complet, en JSON. */
    val changement: String,
    val quand: String,
    @ColumnInfo(name = "ecarte_le") val ecarteLe: String? = null,
)

/**
 * Partition reçue sur la tablette (§12.11) : fichier copié dans `filesDir/envois/<uuid>.<ext>`, envoyé
 * au NAS par la synchro (`POST /api/v1/imports`), suivi jusqu'à son rangement. Voir [EtatsEnvoi].
 */
@Entity(tableName = "envoi_import", indices = [Index("uuid_partie")])
data class EnvoiImport(
    /** uuid de l'Import, tiré par la tablette. */
    @PrimaryKey val uuid: String,
    /** uuid de la future partie : les annotations faites sur la reçue portent cette partie. */
    @ColumnInfo(name = "uuid_partie") val uuidPartie: String,
    /** Nom d'origine du fichier (affiché). */
    val nom: String,
    /** Type MIME : application/pdf, image/jpeg, image/png, image/heic. */
    @ColumnInfo(name = "type_mime") val typeMime: String,
    val taille: Long,
    val sha256: String,
    /** Chemin de la copie, relatif à filesDir (ex. « envois/<uuid>.pdf »). L'original n'est jamais modifié. */
    val chemin: String,
    /** PDF fabriqué pour l'affichage seulement (image reçue), relatif à filesDir ; null pour un PDF. */
    @ColumnInfo(name = "chemin_affichage") val cheminAffichage: String? = null,
    @ColumnInfo(name = "nb_pages") val nbPages: Int = 0,
    /** État sur la tablette : [EtatsEnvoi]. */
    val etat: String = EtatsEnvoi.A_ENVOYER,
    /** État de l'import sur le NAS (recu, analyse, a_verifier, valide, ecarte, erreur), ou null. */
    @ColumnInfo(name = "etat_nas") val etatNas: String? = null,
    /** Message affiché (« rangée en plusieurs parties », « écartée sur le NAS »…). */
    val message: String? = null,
    /** Réponse de GET /api/v1/imports : listes JSON d'uuid. */
    val oeuvres: String = "[]",
    val parties: String = "[]",
    @ColumnInfo(name = "doublon_parties") val doublonParties: String = "[]",
    val essais: Int = 0,
    @ColumnInfo(name = "derniere_erreur") val derniereErreur: String? = null,
    @ColumnInfo(name = "cree_le") val creeLe: String,
    @ColumnInfo(name = "envoye_le") val envoyeLe: String? = null,
)

/** États d'une partition reçue sur la tablette (colonne `etat` de [EnvoiImport]). */
object EtatsEnvoi {
    /** Copiée sur la tablette, pas encore envoyée au NAS. */
    const val A_ENVOYER = "a_envoyer"
    /** Envoyée ; on suit son import à chaque synchro. */
    const val ENVOYEE = "envoyee"
    /** Validée en une partie `uuid_partie` et son PDF rangé téléchargé : elle disparaît des reçues. */
    const val RANGEE = "rangee"
    /** Validée autrement, écartée ou doublon : elle reste, avec un message. */
    const val A_REVOIR = "a_revoir"
    /** Supprimée par la personne (après confirmation) ; la copie peut être effacée. */
    const val SUPPRIMEE = "supprimee"
}

/** Un PDF de la bibliothèque sur la tablette (§12.4) : `filesDir/fichiers/<sha256>.pdf`. */
@Entity(tableName = "fichier_local")
data class FichierLocal(
    @PrimaryKey val sha256: String,
    val taille: Long,
    /** [EtatsFichier]. */
    val etat: String = EtatsFichier.A_TELECHARGER,
    val essais: Int = 0,
    /** Date (ISO 8601) de sortie du périmètre ; null : dans le périmètre. */
    @ColumnInfo(name = "hors_perimetre_depuis") val horsPerimetreDepuis: String? = null,
    @ColumnInfo(name = "verifie_le") val verifieLe: String? = null,
    val erreur: String? = null,
)

/** États d'un PDF local (colonne `etat` de [FichierLocal]). */
object EtatsFichier {
    const val A_TELECHARGER = "a_telecharger"
    /** Présent, empreinte vérifiée : le seul état où le lecteur l'ouvre. */
    const val PRESENT = "present"
    /** Empreinte fausse trois fois : « fichier abîmé sur le NAS ». */
    const val ABIME = "abime"
    /** 409 fichier_altere : pas de nouvel essai avant la synchro suivante. */
    const val ALTERE = "altere"
    /** Retiré de la tablette (sorti du périmètre depuis plus de 7 jours, §12.4). */
    const val RETIRE = "retire"
}

/** Dernière ouverture d'une partie sur cette tablette (récents, protection du retrait §12.4). */
@Entity(tableName = "ouverture_partie", indices = [Index("derniere")])
data class OuverturePartie(
    @PrimaryKey val partie: String,
    /** ISO 8601. */
    val derniere: String,
)

/** Journal local, borné (envoyé au NAS par POST /api/v1/journal). Niveaux : [NiveauxJournal]. */
@Entity(tableName = "journal", indices = [Index("envoye")])
data class LigneJournal(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val quand: String,
    val niveau: String,
    val message: String,
    /** JSON (objet) ou null. */
    val details: String? = null,
    val envoye: Boolean = false,
)

/** Niveaux du journal, ceux de l'API (§6.1 POST /api/v1/journal). */
object NiveauxJournal {
    const val DEBUG = "debug"
    const val INFO = "info"
    const val ATTENTION = "attention"
    const val ERREUR = "erreur"

    /** Ramène un niveau quelconque (« avertissement » du noyau…) à ceux de l'API. */
    fun normaliser(niveau: String): String = when (niveau.lowercase()) {
        DEBUG -> DEBUG
        ERREUR, "error" -> ERREUR
        ATTENTION, "avertissement", "warning", "attention" -> ATTENTION
        else -> INFO
    }
}
