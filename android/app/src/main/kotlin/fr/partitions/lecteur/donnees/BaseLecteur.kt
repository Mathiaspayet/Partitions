package fr.partitions.lecteur.donnees

import android.content.Context
import androidx.room3.Database
import androidx.room3.Room
import androidx.room3.RoomDatabase
import androidx.room3.migration.Migration
import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteDriver
import androidx.sqlite.driver.AndroidSQLiteDriver
import androidx.sqlite.execSQL
import fr.partitions.noyau.synchro.ModesComplets

/**
 * La base locale de la tablette (Room 3). Version 2 : la version 1, plus la table `morceau_archive`.
 *
 * Le schéma de chaque version est exporté dans `android/app/schemas/` (versionné dans Git) : c'est
 * lui que le test de migration compare. La construction le réécrit d'après le code : un schéma changé
 * sans nouvelle version est refusé par SchemaBaseTest (empreintes figées) et par la CI. Pour changer
 * le schéma de la version N :
 *  1. modifier les tables dans Tables.kt ;
 *  2. passer [VERSION] à N+1 ;
 *  3. écrire `MIGRATION_N_N+1` (une `Migration` explicite) et l'ajouter à [MIGRATIONS] ;
 *  4. ajouter le test `migration_de_N_a_N+1` à MigrationBaseTest (androidTest, MigrationTestHelper) et un
 *     essai à MigrationsTest (JVM) ;
 *  5. ajouter `N+1 to "<identityHash de N+1.json>"` à SchemaBaseTest.EMPREINTES, et versionner N+1.json.
 * Une migration manquante fait planter l'ouverture : c'est voulu (jamais de base recréée vide, ce
 * qui effacerait les annotations pas encore envoyées au NAS).
 */
@Database(
    entities = [
        LigneUtilisateur::class,
        LigneInstrument::class,
        LigneEnsemble::class,
        LignePupitre::class,
        LigneOeuvre::class,
        LigneRepertoire::class,
        LignePartie::class,
        LigneChoixPartie::class,
        LigneLecture::class,
        LigneSetlist::class,
        LigneAnnotation::class,
        LigneFavori::class,
        LigneMorceauArchive::class,
        ObjetLocal::class,
        LigneEtatSynchro::class,
        Vu::class,
        LigneRejet::class,
        EnvoiImport::class,
        FichierLocal::class,
        OuverturePartie::class,
        LigneJournal::class,
    ],
    version = BaseLecteur.VERSION,
    exportSchema = true,
)
abstract class BaseLecteur : RoomDatabase() {
    abstract fun utilisateurs(): DaoUtilisateur
    abstract fun instruments(): DaoInstrument
    abstract fun ensembles(): DaoEnsemble
    abstract fun pupitres(): DaoPupitre
    abstract fun oeuvres(): DaoOeuvre
    abstract fun repertoires(): DaoRepertoire
    abstract fun parties(): DaoPartie
    abstract fun choixParties(): DaoChoixPartie
    abstract fun lectures(): DaoLecture
    abstract fun setlists(): DaoSetlist
    abstract fun annotations(): DaoAnnotation
    abstract fun favoris(): DaoFavori
    abstract fun morceauxArchives(): DaoMorceauArchive

    abstract fun objets(): DaoObjetLocal
    abstract fun etatSynchro(): DaoEtatSynchro
    abstract fun vus(): DaoVus
    abstract fun rejets(): DaoRejets
    abstract fun envois(): DaoEnvois
    abstract fun fichiers(): DaoFichiers
    abstract fun ouvertures(): DaoOuvertures
    abstract fun journal(): DaoJournal
    abstract fun transactions(): DaoTransactions

    companion object {
        const val NOM_FICHIER = "partitions.db"

        /** Version du schéma. L'augmenter = écrire la Migration correspondante (jamais de base effacée). */
        const val VERSION = 2

        /**
         * 1 -> 2 : la table `morceau_archive`, puis un tirage complet. L'appli d'avant sautait les types qu'elle
         * ne connaissait pas en avançant quand même son curseur (§6.7) : un morceau archivé sur le site avant la
         * mise à jour de l'appli ne serait jamais arrivé. Rien n'est effacé : les lignes et les changements en
         * attente restent, et une réconciliation en cours (restauration du NAS) le reste, reprise du début.
         */
        val MIGRATION_1_2 = object : Migration(1, 2) {
            override suspend fun migrate(connection: SQLiteConnection) {
                connection.execSQL(
                    "CREATE TABLE IF NOT EXISTS `morceau_archive` (`uuid` TEXT NOT NULL, `utilisateur` TEXT, `ensemble` TEXT, `oeuvre` TEXT, " +
                        "`donnees` TEXT NOT NULL, `supprime` INTEGER NOT NULL, `revision_base` INTEGER, `donnees_base` TEXT, " +
                        "`version_locale` INTEGER NOT NULL, `version_envoyee` INTEGER NOT NULL, `auteur` TEXT, `modifie_le` TEXT, " +
                        "`ecoule_ms` INTEGER, `boot` INTEGER, `id_changement` TEXT, `id_version` INTEGER, PRIMARY KEY(`uuid`))",
                )
                connection.execSQL("CREATE INDEX IF NOT EXISTS `index_morceau_archive_utilisateur` ON `morceau_archive` (`utilisateur`)")
                connection.execSQL("DELETE FROM vu")
                connection.execSQL(
                    "UPDATE etat_synchro SET mode_complet = COALESCE(mode_complet, '${ModesComplets.REINITIALISATION}'), " +
                        "depuis_complet = 0, seuil_complet = NULL WHERE utilisateur IS NOT NULL",
                )
            }
        }

        /** Migrations explicites, de version en version. */
        val MIGRATIONS = arrayOf<Migration>(MIGRATION_1_2)

        /** Ouvre la base de l'appli (fichier `partitions.db`, journal WAL). */
        fun ouvrir(contexte: Context): BaseLecteur =
            Room.databaseBuilder(contexte.applicationContext, BaseLecteur::class.java, NOM_FICHIER)
                .setDriver(AndroidSQLiteDriver())
                .setJournalMode(RoomDatabase.JournalMode.WRITE_AHEAD_LOGGING)
                .addMigrations(*MIGRATIONS)
                .build()

        /** Base en mémoire, pour les tests (requêtes permises sur le fil principal de Robolectric). */
        fun enMemoire(contexte: Context, pilote: SQLiteDriver = AndroidSQLiteDriver()): BaseLecteur =
            Room.inMemoryDatabaseBuilder(contexte.applicationContext, BaseLecteur::class.java)
                .setDriver(pilote)
                .allowMainThreadQueries()
                .build()
                // Ouverte tout de suite, avant d'être partagée : Room 3 ouvre sa connexion à la première
                // requête, et quand plusieurs flux la demandent en même temps il peut en ouvrir deux.
                // Sur le fichier de l'appli les deux voient les mêmes tables ; sur « :memory: » la seconde
                // est une base vide, sans tables (« no such table » au hasard dans les essais).
                .also { it.etatSynchro().lire() }
    }
}
