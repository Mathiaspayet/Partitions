package fr.partitions.lecteur.donnees

import android.content.Context
import androidx.room3.Database
import androidx.room3.Room
import androidx.room3.RoomDatabase
import androidx.room3.migration.Migration
import androidx.sqlite.SQLiteDriver
import androidx.sqlite.driver.AndroidSQLiteDriver

/**
 * La base locale de la tablette (Room 3). Version 1.
 *
 * Le schéma de chaque version est exporté dans `android/app/schemas/` (versionné dans Git) : c'est
 * lui que le test de migration compare. La construction le réécrit d'après le code : un schéma changé
 * sans nouvelle version est refusé par SchemaBaseTest (empreintes figées) et par la CI. Pour changer
 * le schéma :
 *  1. modifier les tables dans Tables.kt ;
 *  2. passer [VERSION] à 2 ;
 *  3. écrire `MIGRATION_1_2` (une `Migration` explicite) et l'ajouter à [MIGRATIONS] ;
 *  4. ajouter le test `migration_de_1_a_2` à MigrationBaseTest (androidTest, MigrationTestHelper) ;
 *  5. ajouter `2 to "<identityHash de 2.json>"` à SchemaBaseTest.EMPREINTES, et versionner 2.json.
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
        const val VERSION = 1

        /** Migrations explicites, de version en version (aucune pour l'instant : version 1). */
        val MIGRATIONS = emptyArray<Migration>()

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
