package fr.partitions.lecteur.donnees

import androidx.room3.Room
import androidx.room3.testing.MigrationTestHelper
import androidx.sqlite.driver.AndroidSQLiteDriver
import androidx.sqlite.execSQL
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Les migrations de la base de la tablette (§12.3), sur l'émulateur : chaque version exportée dans
 * app/schemas doit être créée, puis migrée jusqu'à la dernière sans perte. `MigrationsTest` (JVM) refait le
 * même parcours sans émulateur, avec plus de cas.
 *
 * Attention : la construction réécrit le schéma de la version actuelle d'après le code. Ce test ne voit
 * donc pas, à lui seul, une table changée sans que la version monte : c'est SchemaBaseTest (empreintes
 * figées, test JVM) et la CI (app/schemas inchangé pendant la construction) qui le voient.
 *
 * Ajouter une version N : écrire la Migration(N-1, N) dans BaseLecteur.MIGRATIONS, puis ajouter ici le
 * test `migration_de_<N-1>_a_<N>` : créer N-1 (`createDatabase(N-1)`), insérer des lignes, migrer
 * (`runMigrationsAndValidate(N, …)`), relire les lignes. SchemaBaseTest vérifie qu'il existe.
 */
@RunWith(AndroidJUnit4::class)
class MigrationBaseTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val fichier = instrumentation.targetContext.getDatabasePath("migration-essai.db")

    @get:Rule
    val aide = MigrationTestHelper(instrumentation, fichier, AndroidSQLiteDriver(), BaseLecteur::class)

    /** Chaque test part d'un fichier neuf : l'aide de Room refuse de « créer » une base qui existe déjà. */
    @Before
    fun effacerLaBaseDEssai() {
        instrumentation.targetContext.deleteDatabase(fichier.name)
    }

    @Test
    fun version1_conforme_au_schema_exporte() = runBlocking {
        val connexion = aide.createDatabase(1)
        connexion.execSQL("INSERT INTO journal (quand, niveau, message, envoye) VALUES ('2026-12-21T18:00:00Z', 'info', 'essai', 0)")
        connexion.close()
        aide.runMigrationsAndValidate(1, BaseLecteur.MIGRATIONS.toList()).close()
    }

    /** La table des morceaux archivés ; les changements en attente restent, un tirage complet est demandé. */
    @Test
    fun migration_de_1_a_2() = runBlocking {
        val avant = aide.createDatabase(1)
        avant.execSQL(
            "INSERT INTO favori (uuid, utilisateur, oeuvre, donnees, supprime, version_locale, version_envoyee) " +
                "VALUES ('f1', 'u1', 'o1', '{\"utilisateur\": \"u1\", \"oeuvre\": \"o1\"}', 0, 2, 1)",
        )
        avant.execSQL(
            "INSERT INTO etat_synchro (id, utilisateur, curseur, adresses, jeton_refuse, maj_requise, depuis_complet, garde_fou) " +
                "VALUES (1, 'u1', 41, '[]', 0, 0, 0, 0)",
        )
        avant.close()
        val apres = aide.runMigrationsAndValidate(2, BaseLecteur.MIGRATIONS.toList())
        apres.prepare("SELECT version_locale, version_envoyee FROM favori WHERE uuid = 'f1'").use { r ->
            assertTrue(r.step())
            assertEquals(listOf(2L, 1L), listOf(r.getLong(0), r.getLong(1)))
        }
        apres.prepare("SELECT curseur, mode_complet FROM etat_synchro").use { r ->
            assertTrue(r.step())
            assertEquals(41L, r.getLong(0))
            assertEquals("reinitialisation", r.getText(1))
        }
        apres.prepare("SELECT COUNT(*) FROM morceau_archive").use { r ->
            assertTrue(r.step())
            assertEquals(0L, r.getLong(0))
        }
        apres.close()
    }

    @Test
    fun la_vraie_base_s_ouvre_sur_le_fichier_cree() = runBlocking {
        aide.createDatabase(BaseLecteur.VERSION).close()
        val base = Room.databaseBuilder(instrumentation.targetContext, BaseLecteur::class.java, fichier.absolutePath)
            .setDriver(AndroidSQLiteDriver())
            .addMigrations(*BaseLecteur.MIGRATIONS)
            .build()
        aide.closeWhenFinished(base)
        assertEquals(0, base.journal().compter())
    }
}
