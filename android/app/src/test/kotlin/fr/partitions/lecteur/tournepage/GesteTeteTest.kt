package fr.partitions.lecteur.tournepage

import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import java.io.File

/**
 * Le geste de la tête (T4) sans caméra : on donne à l'adaptateur des suites d'angles « vus par ML
 * Kit » (caméra frontale en miroir) et on regarde les pages tournées.
 */
@RunWith(AndroidJUnit4::class)
class GesteTeteTest {
    @get:Rule
    val compose = createComposeRule()

    private val banc = BancPedale()

    @After
    fun fermer() = banc.fermer()

    private fun analyseur(inverser: Boolean = false): Pair<AnalyseurGesteTete, MutableList<ActionLecture>> {
        val gestes = mutableListOf<ActionLecture>()
        return AnalyseurGesteTete({ gestes += it }, inverser) to gestes
    }

    /** La personne tourne la tête de `angle` degrés (positif : vers SA droite) ; ML Kit voit l'opposé. */
    private fun AnalyseurGesteTete.personne(t: Long, angle: Float?) = resultat(t, angle?.let { -it })

    @Test
    fun `tete tournee a droite puis revenue, page suivante`() {
        val (a, gestes) = analyseur()
        listOf(0L to 0f, 100L to 2f, 200L to 30f, 300L to 32f, 400L to 31f, 500L to 5f).forEach { (t, angle) -> a.personne(t, angle) }
        assertEquals(listOf(ActionLecture.SUIVANTE), gestes)
    }

    @Test
    fun `tete tournee a gauche, page precedente, puis une pause d'une seconde`() {
        val (a, gestes) = analyseur()
        listOf(0L to 0f, 100L to -30f, 300L to -30f, 400L to 0f).forEach { (t, angle) -> a.personne(t, angle) }
        assertEquals(listOf(ActionLecture.PRECEDENTE), gestes)
        // Pendant la pause qui suit un geste, un second mouvement est ignoré.
        listOf(500L to 0f, 600L to -30f, 800L to -30f, 900L to 0f).forEach { (t, angle) -> a.personne(t, angle) }
        assertEquals(1, gestes.size)
    }

    @Test
    fun `un regard trop bref, trop long ou sans visage ne tourne rien`() {
        val (a, gestes) = analyseur()
        // 100 ms seulement au-delà de 25° : trop bref.
        listOf(0L to 0f, 100L to 30f, 150L to 3f).forEach { (t, angle) -> a.personne(t, angle) }
        // Tête tournée plus de 2 s (on lit la partition de côté) : rien.
        listOf(1_000L to 0f, 1_100L to 30f, 1_300L to 30f, 2_000L to 30f, 3_200L to 30f, 3_300L to 0f).forEach { (t, angle) -> a.personne(t, angle) }
        // Visage perdu en cours de geste.
        listOf(5_000L to 0f, 5_100L to 30f, 5_300L to 30f).forEach { (t, angle) -> a.personne(t, angle) }
        a.personne(5_900, null)
        a.personne(6_000, 0f)
        assertTrue(gestes.isEmpty())
    }

    @Test
    fun `l'option inverser echange droite et gauche`() {
        val (a, gestes) = analyseur(inverser = true)
        listOf(0L to 0f, 100L to 30f, 300L to 30f, 400L to 0f).forEach { (t, angle) -> a.personne(t, angle) }
        assertEquals(listOf(ActionLecture.PRECEDENTE), gestes)
    }

    @Test
    fun `au plus dix images par seconde`() {
        val (a, _) = analyseur()
        val acceptees = (0L..1_000L step 33).count { a.accepter(it) }
        assertTrue("au plus 10 images sur une seconde, et non $acceptees", acceptees in 7..10)
        assertTrue(a.accepter(1_200))
        assertFalse(a.accepter(1_250))
        // Une horloge qui recule (redémarrage de la caméra) ne bloque pas l'analyse.
        assertTrue(a.accepter(10))
    }

    @Test
    fun `les cas partages du contrat passent par l'adaptateur Android`() {
        val dossier = File(System.getProperty("partitions.contrats") ?: "../../contrats")
        val contrat = Json.parseToJsonElement(File(dossier, "gestes_tete.json").readText()).jsonObject
        val cas = contrat["cas"]!!.jsonArray
        assertTrue(cas.size >= 10)
        for (c in cas) {
            val o = c.jsonObject
            val gestes = mutableListOf<Pair<Long, ActionLecture>>()
            var t = 0L
            val a = AnalyseurGesteTete({ gestes += t to it })
            for (image in o["entree"]!!.jsonArray) {
                val (temps, angle) = (image as JsonArray).let { it[0].jsonPrimitive.long to it[1] }
                t = temps
                a.personne(temps, if (angle is JsonNull) null else angle.jsonPrimitive.double.toFloat())
            }
            val attendus = o["attendu"]!!.jsonArray.map {
                val g = (it as JsonObject)
                g["t"]!!.jsonPrimitive.long to if (g["geste"]!!.jsonPrimitive.content == "droite") ActionLecture.SUIVANTE else ActionLecture.PRECEDENTE
            }
            assertEquals("cas « ${o["nom"]!!.jsonPrimitive.content} »", attendus, gestes)
        }
    }

    @Test
    fun `sans l'option, sans camera frontale ou sans autorisation, ni camera ni pastille`() {
        val appli = ApplicationProvider.getApplicationContext<android.app.Application>()
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides banc.conteneur) {
                ThemePartitions { GesteTeteLecteur() }
            }
        }
        compose.onNodeWithTag("pastille-camera").assertDoesNotExist()

        // Option choisie, mais pas de caméra frontale : rien non plus.
        shadowOf(appli.packageManager).setSystemFeature(PackageManager.FEATURE_CAMERA_FRONT, false)
        runBlocking { banc.conteneur.reglages.modifier { it.copy(gesteTete = true) } }
        banc.attendre { it.gesteTete }
        compose.waitForIdle()
        assertFalse(aCameraFrontale(appli))
        compose.onNodeWithTag("pastille-camera").assertDoesNotExist()

        // Caméra frontale, mais accès refusé : jamais de demande depuis le lecteur, aucune pastille.
        shadowOf(appli.packageManager).setSystemFeature(PackageManager.FEATURE_CAMERA_FRONT, true)
        shadowOf(appli).denyPermissions(Manifest.permission.CAMERA)
        assertTrue(aCameraFrontale(appli))
        assertFalse(cameraAutorisee(appli))
        compose.waitForIdle()
        compose.onNodeWithTag("pastille-camera").assertDoesNotExist()
    }
}
