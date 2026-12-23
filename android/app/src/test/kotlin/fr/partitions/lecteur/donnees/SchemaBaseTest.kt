package fr.partitions.lecteur.donnees

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Le schéma de la base de la tablette ne change jamais sans nouvelle version (§12.4).
 *
 * La construction (KSP) réécrit `app/schemas/…/<VERSION>.json` d'après le code, juste avant ce test : si
 * une table change alors que [BaseLecteur.VERSION] ne monte pas, l'empreinte (`identityHash`) de la
 * version actuelle change. Sur une tablette déjà installée, Room refuserait alors d'ouvrir la base
 * (« Room cannot verify the data integrity ») et l'appli ne démarrerait plus. Ce test le voit, en local
 * comme en CI ; la CI vérifie en plus que `app/schemas` n'a pas bougé pendant la construction.
 *
 * Changer le schéma : monter [BaseLecteur.VERSION] à N+1, écrire `MIGRATION_N_N+1` dans
 * [BaseLecteur.MIGRATIONS] et le test `migration_de_N_a_N+1` de `MigrationBaseTest` (androidTest : créer la
 * version N, insérer des lignes, migrer, les relire), puis ajouter ici `N+1 to "<identityHash de N+1.json>"`.
 * Ne jamais modifier une empreinte déjà écrite : elle est celle des tablettes installées.
 */
class SchemaBaseTest {
    companion object {
        /** L'empreinte (`identityHash`) de chaque version publiée du schéma : figée. */
        val EMPREINTES = mapOf(
            1 to "a0f40a5bade477d5c36b974722aa90b6",
            2 to "ebb109cbe01e635b6943d57ad9445929",
        )

        private val DOSSIER = File(System.getProperty("partitions.schemas") ?: "schemas", "fr.partitions.lecteur.donnees.BaseLecteur")
        private val TEST_MIGRATIONS = File("src/androidTest/kotlin/fr/partitions/lecteur/donnees/MigrationBaseTest.kt")

        private fun champ(json: String, nom: String): String? =
            Regex("\"$nom\"\\s*:\\s*\"?([0-9A-Za-z]+)\"?").find(json)?.groupValues?.get(1)

        /**
         * Ce qui manque pour que chaque version au-delà de la première ait sa migration et son test sur
         * émulateur (vide : rien ne manque). `migrations` : (départ, arrivée) de [BaseLecteur.MIGRATIONS].
         */
        fun migrationsManquantes(version: Int, migrations: List<Pair<Int, Int>>, sourceTest: String): List<String> =
            (2..version).flatMap { v ->
                val manque = ArrayList<String>()
                if ((v - 1 to v) !in migrations) manque += "MIGRATION_${v - 1}_$v absente de BaseLecteur.MIGRATIONS"
                val nom = "migration_de_${v - 1}_a_$v"
                val corps = Regex("fun $nom\\(\\)[^\\n]*\\n([\\s\\S]*?)\\n    }").find(sourceTest)?.groupValues?.get(1)
                if (corps == null) {
                    manque += "test « $nom » absent de MigrationBaseTest"
                } else if ("createDatabase(${v - 1})" !in corps || !Regex("runMigrationsAndValidate\\($v\\b").containsMatchIn(corps)) {
                    manque += "le test « $nom » doit créer la version ${v - 1} puis migrer vers $v"
                }
                manque
            }
    }

    @Test
    fun `chaque version publiee a son empreinte figee`() {
        assertEquals(
            "BaseLecteur.VERSION = ${BaseLecteur.VERSION} : ajoutez l'empreinte de chaque version à SchemaBaseTest.EMPREINTES",
            (1..BaseLecteur.VERSION).toSet(),
            EMPREINTES.keys,
        )
    }

    @Test
    fun `le schema exporte de chaque version garde son empreinte`() {
        for ((version, empreinte) in EMPREINTES) {
            val fichier = File(DOSSIER, "$version.json")
            assertTrue("${fichier.path} manque : versionnez le schéma exporté de la version $version", fichier.isFile)
            val json = fichier.readText()
            assertEquals("${fichier.path} : numéro de version", version.toString(), champ(json, "version"))
            val message = if (version == BaseLecteur.VERSION) {
                "Le schéma de la base a changé sans nouvelle version (${fichier.name} réécrit par la construction) : " +
                    "les tablettes déjà installées ne pourraient plus ouvrir leur base. Remettez les tables comme avant, " +
                    "ou montez BaseLecteur.VERSION et écrivez la migration (voir SchemaBaseTest)."
            } else {
                "${fichier.path} a été modifié : le schéma d'une version publiée ne change jamais."
            }
            assertEquals(message, empreinte, champ(json, "identityHash"))
        }
    }

    @Test
    fun `aucun schema au-dela de la version actuelle`() {
        val versions = DOSSIER.listFiles { f -> f.name.endsWith(".json") }!!.map { it.name.removeSuffix(".json").toInt() }.sorted()
        assertEquals((1..BaseLecteur.VERSION).toList(), versions)
    }

    @Test
    fun `chaque version a sa migration et son test sur emulateur`() {
        val migrations = BaseLecteur.MIGRATIONS.map { it.startVersion to it.endVersion }
        assertEquals(emptyList<String>(), migrationsManquantes(BaseLecteur.VERSION, migrations, TEST_MIGRATIONS.readText()))
    }

    @Test
    fun `la verification des migrations voit ce qui manque`() {
        val test = """
            |class MigrationBaseTest {
            |    @Test
            |    fun migration_de_1_a_2() = runBlocking {
            |        aide.createDatabase(1).close()
            |        aide.runMigrationsAndValidate(2, BaseLecteur.MIGRATIONS.toList()).close()
            |    }
            |}
        """.trimMargin()
        assertEquals(emptyList<String>(), migrationsManquantes(1, emptyList(), ""))
        assertEquals(emptyList<String>(), migrationsManquantes(2, listOf(1 to 2), test))
        assertEquals(listOf("MIGRATION_1_2 absente de BaseLecteur.MIGRATIONS"), migrationsManquantes(2, emptyList(), test))
        assertEquals(listOf("test « migration_de_1_a_2 » absent de MigrationBaseTest"), migrationsManquantes(2, listOf(1 to 2), ""))
        assertEquals(
            listOf("le test « migration_de_1_a_2 » doit créer la version 1 puis migrer vers 2"),
            migrationsManquantes(2, listOf(1 to 2), test.replace("createDatabase(1)", "createDatabase(2)")),
        )
        assertEquals(
            listOf("MIGRATION_2_3 absente de BaseLecteur.MIGRATIONS", "test « migration_de_2_a_3 » absent de MigrationBaseTest"),
            migrationsManquantes(3, listOf(1 to 2), test),
        )
    }
}
