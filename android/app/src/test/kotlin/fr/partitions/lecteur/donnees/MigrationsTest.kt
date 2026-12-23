package fr.partitions.lecteur.donnees

import android.database.sqlite.SQLiteDatabase
import androidx.room3.Room
import androidx.sqlite.driver.AndroidSQLiteDriver
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.ModesComplets
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.ServeurSimule
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.time.Instant

/**
 * Les migrations de la base, sans émulateur : une base de la version 1 créée avec le SQL de
 * `schemas/…/1.json` (celle des tablettes installées), remplie, puis ouverte par le code. Room compare le
 * schéma obtenu à celui du code et refuse la moindre différence. Le même parcours est refait par
 * `MigrationBaseTest` sur l'émulateur, avec l'aide de Room.
 */
@RunWith(AndroidJUnit4::class)
class MigrationsTest {
    private val contexte = ApplicationProvider.getApplicationContext<android.content.Context>()
    private val fichier: File = contexte.getDatabasePath("migration-jvm.db")
    private val moi = "11111111-1111-4111-8111-111111111111"
    private val harmonie = "44444444-4444-4444-8444-444444444444"
    private val oeuvre = "22222222-2222-4222-8222-222222222222"
    private var base: BaseLecteur? = null

    @Before
    fun preparer() {
        fichier.parentFile!!.mkdirs()
        SQLiteDatabase.deleteDatabase(fichier)
    }

    @After
    fun fermer() {
        base?.close()
        SQLiteDatabase.deleteDatabase(fichier)
    }

    /** La base telle que l'appli de cette version l'a créée (SQL du schéma exporté). */
    private fun creer(version: Int, remplir: (SQLiteDatabase) -> Unit) {
        val schema = File(System.getProperty("partitions.schemas") ?: "schemas", "fr.partitions.lecteur.donnees.BaseLecteur/$version.json")
        val base = Json.parseToJsonElement(schema.readText()).jsonObject["database"]!!.jsonObject
        SQLiteDatabase.openOrCreateDatabase(fichier, null).use { db ->
            for (e in base["entities"]!!.jsonArray.map { it.jsonObject }) {
                val table = e["tableName"]!!.jsonPrimitive.content
                val ordres = listOf(e["createSql"]!!) + e["indices"]?.jsonArray.orEmpty().map { it.jsonObject["createSql"]!! }
                ordres.forEach { db.execSQL(it.jsonPrimitive.content.replace("\${TABLE_NAME}", table)) }
            }
            base["setupQueries"]!!.jsonArray.forEach { db.execSQL(it.jsonPrimitive.content) }
            db.version = version
            remplir(db)
        }
    }

    private fun ouvrir(): BaseLecteur = Room.databaseBuilder(contexte, BaseLecteur::class.java, fichier.absolutePath)
        .setDriver(AndroidSQLiteDriver()).addMigrations(*BaseLecteur.MIGRATIONS).allowMainThreadQueries().build().also { base = it }

    private fun favori(db: SQLiteDatabase, uuid: String, versionLocale: Int, versionEnvoyee: Int) = db.execSQL(
        "INSERT INTO favori (uuid, utilisateur, oeuvre, donnees, supprime, version_locale, version_envoyee, auteur) VALUES (?, ?, ?, ?, 0, ?, ?, ?)",
        arrayOf<Any>(uuid, moi, oeuvre, """{"utilisateur": "$moi", "oeuvre": "$oeuvre"}""", versionLocale, versionEnvoyee, moi),
    )

    @Test
    fun `de 1 a 2, rien ne se perd et un tirage complet est demande`() {
        creer(1) { db ->
            favori(db, "f1", versionLocale = 2, versionEnvoyee = 1) // en attente d'envoi
            db.execSQL("INSERT INTO objet_local (uuid, type) VALUES ('f1', 'favori')")
            db.execSQL("INSERT INTO vu (uuid) VALUES ('reste')")
            db.execSQL("INSERT INTO etat_synchro (id, utilisateur, curseur, adresses, jeton_refuse, maj_requise, depuis_complet, garde_fou) VALUES (1, '$moi', 41, '[]', 0, 0, 0, 0)")
        }
        val base = ouvrir()
        val depot = DepotRoom(base)
        assertEquals(listOf("f1"), depot.lignesEnAttente().map { it.uuid })
        val etat = depot.etat()
        assertEquals(ModesComplets.REINITIALISATION, etat.modeComplet)
        assertEquals("le curseur reste", 41L, etat.curseur)
        assertEquals(moi, etat.utilisateur)
        assertTrue(depot.vus().isEmpty())
        assertEquals(0, base.morceauxArchives().compter())
    }

    @Test
    fun `de 1 a 2, une reconciliation en cours le reste, et une tablette pas encore reliee ne demande rien`() {
        creer(1) { db ->
            db.execSQL("INSERT INTO etat_synchro (id, utilisateur, curseur, adresses, jeton_refuse, maj_requise, mode_complet, depuis_complet, seuil_complet, epoque_cible, garde_fou) VALUES (1, '$moi', 41, '[]', 0, 0, 'reconciliation', 30, 5, 'e2', 0)")
        }
        val etat = DepotRoom(ouvrir()).etat()
        assertEquals(ModesComplets.RECONCILIATION, etat.modeComplet)
        assertEquals("reprise du début", 0L, etat.depuisComplet)
        assertNull(etat.seuilComplet)
        assertEquals("e2", etat.epoqueCible)
        fermer()

        creer(1) { db -> db.execSQL("INSERT INTO etat_synchro (id, curseur, adresses, jeton_refuse, maj_requise, depuis_complet, garde_fou) VALUES (1, 0, '[]', 0, 0, 0, 0)") }
        assertNull(DepotRoom(ouvrir()).etat().modeComplet)
    }

    @Test
    fun `de 1 a 2, un morceau archive sur le site avant la mise a jour arrive quand meme`() {
        val serveur = ServeurSimule(Instant.parse("2026-12-23T10:00:00Z"))
        serveur.creerObjet("utilisateur", moi, buildJsonObject { put("nom_affiche", "Camille") })
        serveur.creerObjet("ensemble", harmonie, buildJsonObject { put("nom", "Harmonie de démonstration") })
        serveur.creerObjet("oeuvre", oeuvre, buildJsonObject { put("titre", "Africa") })
        serveur.creerObjet("morceau_archive", "m1", buildJsonObject { put("utilisateur", moi); put("ensemble", harmonie); put("oeuvre", oeuvre) })
        // L'ancienne appli a tout tiré, archivage compris, qu'elle a sauté sans le garder.
        creer(1) { db ->
            db.execSQL("INSERT INTO etat_synchro (id, utilisateur, curseur, epoque, adresses, jeton_refuse, maj_requise, depuis_complet, garde_fou) VALUES (1, '$moi', ${serveur.compteur}, '${serveur.epoque}', '[]', 0, 0, 0, 0)")
        }
        val base = ouvrir()
        val depot = DepotRoom(base)
        val horloges = object : Horloges {
            override fun maintenant(): Instant = serveur.maintenant
            override fun ecouleMs() = 1_000L
            override fun boot(): Long? = 1
        }
        val moteur = MoteurSynchro(depot, ApiServeurSimule(serveur, moi), horloges, verrou = Mutex())
        assertEquals(IssueSynchro.TERMINEE, moteur.synchroniser().issue)
        assertEquals(listOf(oeuvre), base.morceauxArchives().toutes().map { it.oeuvre })
        assertNull("tirage complet terminé", depot.etat().modeComplet)
        assertEquals(serveur.compteur, depot.etat().curseur)
    }
}
