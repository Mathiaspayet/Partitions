package fr.partitions.lecteur.donnees

import androidx.room3.Dao
import androidx.room3.Insert
import androidx.room3.OnConflictStrategy
import androidx.room3.Query
import androidx.room3.Transaction
import androidx.room3.Upsert
import kotlinx.coroutines.flow.Flow

/*
 * DAO de la base locale. Les fonctions sans `Flow` sont bloquantes : elles servent au moteur de
 * synchro (qui tourne hors du fil principal, par [DepotRoom]) ; l'interface lit par des `Flow`, de
 * préférence à travers [LectureBibliotheque], et écrit par [EcrituresLocales].
 *
 * RÈGLE : aucune écriture directe dans une table synchronisable en dehors de [DepotRoom] (sinon
 * `version_locale` ne monte pas et le changement ne part jamais au NAS).
 */

/** Ce que toutes les tables synchronisables savent faire (utilisé par [DepotRoom]). */
interface DaoSynchro<E> {
    @Upsert
    fun ecrire(ligne: E)

    fun parUuid(uuid: String): E?

    fun toutes(): List<E>

    /** Lignes « en attente » : version_locale > version_envoyee (§12.3 règle 3). */
    fun enAttente(): List<E>

    fun retirer(uuid: String): Int

    fun compter(): Int
}

/** (utilisateur, partie) d'une annotation. */
data class CoupleAnnotation(val utilisateur: String, val partie: String)

/** Table `utilisateur`. */
@Dao
interface DaoUtilisateur : DaoSynchro<LigneUtilisateur> {
    @Query("SELECT * FROM utilisateur WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneUtilisateur?

    @Query("SELECT * FROM utilisateur")
    override fun toutes(): List<LigneUtilisateur>

    @Query("SELECT * FROM utilisateur WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneUtilisateur>

    @Query("DELETE FROM utilisateur WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM utilisateur")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM utilisateur ORDER BY nom_affiche, uuid")
    fun fluxToutes(): Flow<List<LigneUtilisateur>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM utilisateur WHERE supprime = 0 ORDER BY nom_affiche, uuid")
    fun fluxActives(): Flow<List<LigneUtilisateur>>

    @Query("SELECT * FROM utilisateur WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneUtilisateur?>
}

/** Table `instrument`. */
@Dao
interface DaoInstrument : DaoSynchro<LigneInstrument> {
    @Query("SELECT * FROM instrument WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneInstrument?

    @Query("SELECT * FROM instrument")
    override fun toutes(): List<LigneInstrument>

    @Query("SELECT * FROM instrument WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneInstrument>

    @Query("DELETE FROM instrument WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM instrument")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM instrument ORDER BY ordre, nom, uuid")
    fun fluxToutes(): Flow<List<LigneInstrument>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM instrument WHERE supprime = 0 ORDER BY ordre, nom, uuid")
    fun fluxActives(): Flow<List<LigneInstrument>>

    @Query("SELECT * FROM instrument WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneInstrument?>
}

/** Table `ensemble`. */
@Dao
interface DaoEnsemble : DaoSynchro<LigneEnsemble> {
    @Query("SELECT * FROM ensemble WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneEnsemble?

    @Query("SELECT * FROM ensemble")
    override fun toutes(): List<LigneEnsemble>

    @Query("SELECT * FROM ensemble WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneEnsemble>

    @Query("DELETE FROM ensemble WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM ensemble")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM ensemble ORDER BY nom, uuid")
    fun fluxToutes(): Flow<List<LigneEnsemble>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM ensemble WHERE supprime = 0 ORDER BY nom, uuid")
    fun fluxActives(): Flow<List<LigneEnsemble>>

    @Query("SELECT * FROM ensemble WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneEnsemble?>
}

/** Table `pupitre`. */
@Dao
interface DaoPupitre : DaoSynchro<LignePupitre> {
    @Query("SELECT * FROM pupitre WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LignePupitre?

    @Query("SELECT * FROM pupitre")
    override fun toutes(): List<LignePupitre>

    @Query("SELECT * FROM pupitre WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LignePupitre>

    @Query("DELETE FROM pupitre WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM pupitre")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM pupitre ORDER BY uuid")
    fun fluxToutes(): Flow<List<LignePupitre>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM pupitre WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LignePupitre>>

    @Query("SELECT * FROM pupitre WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LignePupitre?>
}

/** Table `oeuvre`. */
@Dao
interface DaoOeuvre : DaoSynchro<LigneOeuvre> {
    @Query("SELECT * FROM oeuvre WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneOeuvre?

    @Query("SELECT * FROM oeuvre")
    override fun toutes(): List<LigneOeuvre>

    @Query("SELECT * FROM oeuvre WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneOeuvre>

    @Query("DELETE FROM oeuvre WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM oeuvre")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM oeuvre ORDER BY titre_tri, uuid")
    fun fluxToutes(): Flow<List<LigneOeuvre>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM oeuvre WHERE supprime = 0 ORDER BY titre_tri, uuid")
    fun fluxActives(): Flow<List<LigneOeuvre>>

    @Query("SELECT * FROM oeuvre WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneOeuvre?>
}

/** Table `repertoire`. */
@Dao
interface DaoRepertoire : DaoSynchro<LigneRepertoire> {
    @Query("SELECT * FROM repertoire WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneRepertoire?

    @Query("SELECT * FROM repertoire")
    override fun toutes(): List<LigneRepertoire>

    @Query("SELECT * FROM repertoire WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneRepertoire>

    @Query("DELETE FROM repertoire WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM repertoire")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM repertoire ORDER BY uuid")
    fun fluxToutes(): Flow<List<LigneRepertoire>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM repertoire WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LigneRepertoire>>

    @Query("SELECT * FROM repertoire WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneRepertoire?>
}

/** Table `partie`. */
@Dao
interface DaoPartie : DaoSynchro<LignePartie> {
    @Query("SELECT * FROM partie WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LignePartie?

    @Query("SELECT * FROM partie")
    override fun toutes(): List<LignePartie>

    @Query("SELECT * FROM partie WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LignePartie>

    @Query("DELETE FROM partie WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM partie")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM partie ORDER BY ordre, uuid")
    fun fluxToutes(): Flow<List<LignePartie>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM partie WHERE supprime = 0 ORDER BY ordre, uuid")
    fun fluxActives(): Flow<List<LignePartie>>

    @Query("SELECT * FROM partie WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LignePartie?>
    @Query("SELECT * FROM partie WHERE oeuvre = :oeuvre AND supprime = 0 ORDER BY ordre, uuid")
    fun fluxDeLOeuvre(oeuvre: String): Flow<List<LignePartie>>
}

/** Table `choix_partie`. */
@Dao
interface DaoChoixPartie : DaoSynchro<LigneChoixPartie> {
    @Query("SELECT * FROM choix_partie WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneChoixPartie?

    @Query("SELECT * FROM choix_partie")
    override fun toutes(): List<LigneChoixPartie>

    @Query("SELECT * FROM choix_partie WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneChoixPartie>

    @Query("DELETE FROM choix_partie WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM choix_partie")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM choix_partie ORDER BY uuid")
    fun fluxToutes(): Flow<List<LigneChoixPartie>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM choix_partie WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LigneChoixPartie>>

    @Query("SELECT * FROM choix_partie WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneChoixPartie?>
}

/** Table `lecture`. */
@Dao
interface DaoLecture : DaoSynchro<LigneLecture> {
    @Query("SELECT * FROM lecture WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneLecture?

    @Query("SELECT * FROM lecture")
    override fun toutes(): List<LigneLecture>

    @Query("SELECT * FROM lecture WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneLecture>

    @Query("DELETE FROM lecture WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM lecture")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM lecture ORDER BY uuid")
    fun fluxToutes(): Flow<List<LigneLecture>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM lecture WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LigneLecture>>

    @Query("SELECT * FROM lecture WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneLecture?>
}

/** Table `setlist`. */
@Dao
interface DaoSetlist : DaoSynchro<LigneSetlist> {
    @Query("SELECT * FROM setlist WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneSetlist?

    @Query("SELECT * FROM setlist")
    override fun toutes(): List<LigneSetlist>

    @Query("SELECT * FROM setlist WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneSetlist>

    @Query("DELETE FROM setlist WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM setlist")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM setlist ORDER BY date, heure, titre, uuid")
    fun fluxToutes(): Flow<List<LigneSetlist>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM setlist WHERE supprime = 0 ORDER BY date, heure, titre, uuid")
    fun fluxActives(): Flow<List<LigneSetlist>>

    @Query("SELECT * FROM setlist WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneSetlist?>
}

/** Table `annotation`. */
@Dao
interface DaoAnnotation : DaoSynchro<LigneAnnotation> {
    @Query("SELECT * FROM annotation WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneAnnotation?

    @Query("SELECT * FROM annotation")
    override fun toutes(): List<LigneAnnotation>

    @Query("SELECT * FROM annotation WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneAnnotation>

    @Query("DELETE FROM annotation WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM annotation")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM annotation ORDER BY page, uuid")
    fun fluxToutes(): Flow<List<LigneAnnotation>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM annotation WHERE supprime = 0 ORDER BY page, uuid")
    fun fluxActives(): Flow<List<LigneAnnotation>>

    @Query("SELECT * FROM annotation WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneAnnotation?>
    /** Annotations visibles d'une partie (les deux comptes), dans l'ordre des pages. */
    @Query("SELECT * FROM annotation WHERE partie = :partie AND supprime = 0 ORDER BY page, uuid")
    fun fluxDeLaPartie(partie: String): Flow<List<LigneAnnotation>>

    @Query("SELECT * FROM annotation WHERE partie = :partie AND supprime = 0 ORDER BY page, uuid")
    fun deLaPartie(partie: String): List<LigneAnnotation>

    /** Couples (utilisateur, partie) qui ont au moins une annotation visible (périmètre, §7.3). */
    @Query("SELECT DISTINCT utilisateur, partie FROM annotation WHERE supprime = 0 AND utilisateur IS NOT NULL AND partie IS NOT NULL")
    fun couples(): List<CoupleAnnotation>

    /** Annotations en attente d'envoi depuis avant une date (bandeau « pas encore envoyées », §12.3 règle 10). */
    @Query("SELECT COUNT(*) FROM annotation WHERE version_locale > version_envoyee AND modifie_le < :avant")
    fun fluxEnAttenteDepuis(avant: String): Flow<Int>
}

/** Table `favori`. */
@Dao
interface DaoFavori : DaoSynchro<LigneFavori> {
    @Query("SELECT * FROM favori WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneFavori?

    @Query("SELECT * FROM favori")
    override fun toutes(): List<LigneFavori>

    @Query("SELECT * FROM favori WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneFavori>

    @Query("DELETE FROM favori WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM favori")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM favori ORDER BY uuid")
    fun fluxToutes(): Flow<List<LigneFavori>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM favori WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LigneFavori>>

    @Query("SELECT * FROM favori WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneFavori?>
}

/** Table `morceau_archive`. */
@Dao
interface DaoMorceauArchive : DaoSynchro<LigneMorceauArchive> {
    @Query("SELECT * FROM morceau_archive WHERE uuid = :uuid")
    override fun parUuid(uuid: String): LigneMorceauArchive?

    @Query("SELECT * FROM morceau_archive")
    override fun toutes(): List<LigneMorceauArchive>

    @Query("SELECT * FROM morceau_archive WHERE version_locale > version_envoyee")
    override fun enAttente(): List<LigneMorceauArchive>

    @Query("DELETE FROM morceau_archive WHERE uuid = :uuid")
    override fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM morceau_archive")
    override fun compter(): Int

    /** Toutes les lignes, supprimées comprises (pour les règles du noyau qui en tiennent compte). */
    @Query("SELECT * FROM morceau_archive ORDER BY uuid")
    fun fluxToutes(): Flow<List<LigneMorceauArchive>>

    /** Les lignes visibles (non supprimées). */
    @Query("SELECT * FROM morceau_archive WHERE supprime = 0 ORDER BY uuid")
    fun fluxActives(): Flow<List<LigneMorceauArchive>>

    @Query("SELECT * FROM morceau_archive WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<LigneMorceauArchive?>
}

/** Type de chaque objet synchronisable présent (index uuid → table). */
@Dao
interface DaoObjetLocal {
    @Upsert
    fun ecrire(objet: ObjetLocal)

    @Query("SELECT type FROM objet_local WHERE uuid = :uuid")
    fun type(uuid: String): String?

    @Query("DELETE FROM objet_local WHERE uuid = :uuid")
    fun retirer(uuid: String): Int

    @Query("SELECT COUNT(*) FROM objet_local")
    fun compter(): Int
}

@Dao
interface DaoEtatSynchro {
    @Query("SELECT * FROM etat_synchro WHERE id = 1")
    fun lire(): LigneEtatSynchro?

    @Upsert
    fun ecrire(etat: LigneEtatSynchro)

    @Query("SELECT * FROM etat_synchro WHERE id = 1")
    fun flux(): Flow<LigneEtatSynchro?>
}

@Dao
interface DaoVus {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    fun ajouter(vus: List<Vu>)

    @Query("SELECT uuid FROM vu")
    fun tous(): List<String>

    @Query("DELETE FROM vu")
    fun vider()
}

@Dao
interface DaoRejets {
    @Insert
    fun ajouter(rejet: LigneRejet): Long

    @Query("SELECT * FROM rejet ORDER BY id")
    fun tous(): List<LigneRejet>

    @Query("SELECT * FROM rejet ORDER BY id DESC")
    fun flux(): Flow<List<LigneRejet>>

    /** La personne a pris connaissance du rejet : il reste dans la table (jamais effacé seul). */
    @Query("UPDATE rejet SET ecarte_le = :quand WHERE id = :id")
    fun ecarter(id: Long, quand: String): Int
}

@Dao
interface DaoEnvois {
    @Upsert
    fun ecrire(envoi: EnvoiImport)

    @Query("SELECT * FROM envoi_import WHERE uuid = :uuid")
    fun parUuid(uuid: String): EnvoiImport?

    @Query("SELECT * FROM envoi_import ORDER BY cree_le, uuid")
    fun tous(): List<EnvoiImport>

    @Query("SELECT * FROM envoi_import WHERE etat = :etat ORDER BY cree_le, uuid")
    fun parEtat(etat: String): List<EnvoiImport>

    /** Les partitions « Reçues » visibles : ni rangées, ni supprimées par la personne. */
    @Query("SELECT * FROM envoi_import WHERE etat NOT IN ('rangee', 'supprimee') ORDER BY cree_le DESC, uuid")
    fun fluxRecues(): Flow<List<EnvoiImport>>

    @Query("SELECT * FROM envoi_import WHERE uuid = :uuid")
    fun fluxParUuid(uuid: String): Flow<EnvoiImport?>
}

@Dao
interface DaoFichiers {
    @Upsert
    fun ecrire(fichier: FichierLocal)

    @Query("SELECT * FROM fichier_local WHERE sha256 = :sha256")
    fun parSha(sha256: String): FichierLocal?

    @Query("SELECT * FROM fichier_local ORDER BY sha256")
    fun tous(): List<FichierLocal>

    @Query("SELECT * FROM fichier_local ORDER BY sha256")
    fun flux(): Flow<List<FichierLocal>>

    /** Empreintes des PDF présents et vérifiés (seuls ceux-là s'ouvrent). */
    @Query("SELECT sha256 FROM fichier_local WHERE etat = 'present'")
    fun fluxPresents(): Flow<List<String>>
}

@Dao
interface DaoOuvertures {
    @Upsert
    fun ecrire(ouverture: OuverturePartie)

    @Query("SELECT * FROM ouverture_partie")
    fun toutes(): List<OuverturePartie>

    @Query("SELECT * FROM ouverture_partie ORDER BY derniere DESC LIMIT :limite")
    fun fluxRecentes(limite: Int): Flow<List<OuverturePartie>>
}

@Dao
interface DaoJournal {
    @Insert
    fun ajouter(ligne: LigneJournal): Long

    /** Garde les `garder` lignes les plus récentes (journal borné, §3.6 de CLAUDE.md : liste fermée). */
    @Query("DELETE FROM journal WHERE id <= (SELECT MAX(id) FROM journal) - :garder")
    fun borner(garder: Int): Int

    @Query("SELECT * FROM journal WHERE envoye = 0 ORDER BY id LIMIT :limite")
    fun aEnvoyer(limite: Int): List<LigneJournal>

    @Query("UPDATE journal SET envoye = 1 WHERE id IN (:ids)")
    fun marquerEnvoyes(ids: List<Long>): Int

    @Query("SELECT * FROM journal ORDER BY id DESC LIMIT :limite")
    fun fluxDerniers(limite: Int): Flow<List<LigneJournal>>

    @Query("SELECT COUNT(*) FROM journal")
    fun compter(): Int
}

/** Transactions de [DepotRoom] : tout ou rien (une page tirée et son curseur, par exemple). */
@Dao
abstract class DaoTransactions {
    @Transaction
    open fun executer(bloc: () -> Unit) {
        bloc()
    }
}
