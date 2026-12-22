package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.reglages.ZonesTactiles
import fr.partitions.noyau.geometrie.Boite
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.util.Collections
import java.util.concurrent.Executors

/** Le cache borné en octets : plus ancien d'abord, épinglés jamais retirés, réserve d'images. */
class CacheLruTest {
    private class Image(val octets: Long)

    @Test
    fun `retire les plus anciennes au-dela de la limite`() {
        val cache = CacheLru<String, Image>(300, { it.octets })
        cache.mettre("a", Image(100))
        cache.mettre("b", Image(100))
        cache.mettre("c", Image(100))
        assertEquals(300, cache.octets)
        cache.lire("a") // « a » devient la plus récente
        cache.mettre("d", Image(100))
        assertFalse("b était la moins récemment utilisée", cache.contient("b"))
        assertTrue(cache.contient("a") && cache.contient("c") && cache.contient("d"))
        assertEquals(300, cache.octets)
    }

    @Test
    fun `une image epinglee (a l'ecran) n'est jamais retiree`() {
        val cache = CacheLru<String, Image>(200, { it.octets })
        cache.mettre("ecran", Image(150))
        cache.epingler(listOf("ecran"))
        cache.mettre("suivante", Image(150))
        assertTrue(cache.contient("ecran"))
        assertFalse(cache.contient("suivante") && cache.octets > 200 && !cache.estEpinglee("suivante"))
        // Dépassement toléré seulement pour ce qui est épinglé.
        cache.epingler(listOf("ecran", "suivante"))
        cache.mettre("autre", Image(150))
        assertTrue(cache.contient("ecran"))
        assertFalse(cache.contient("autre"))
        // Désépinglée : la limite s'applique de nouveau.
        cache.epingler(emptyList())
        assertTrue(cache.octets <= 200)
    }

    @Test
    fun `les images retirees vont dans la reserve pour etre reutilisees`() {
        val cache = CacheLru<String, Image>(100, { it.octets }, reserveMax = 2)
        val a = Image(100)
        cache.mettre("a", a)
        cache.mettre("b", Image(100))
        assertSame(a, cache.reprendre { it.octets >= 100 })
        assertNull("déjà reprise", cache.reprendre { it.octets >= 100 })
    }

    @Test
    fun `memoire basse - tout sauf l'ecran`() {
        val cache = CacheLru<String, Image>(1_000, { it.octets })
        cache.mettre("ecran", Image(100))
        cache.mettre("avant", Image(100))
        cache.epingler(listOf("ecran"))
        cache.vider()
        assertTrue(cache.contient("ecran"))
        assertEquals(1, cache.nombre)
        assertEquals(100, cache.octets)
        assertNull(cache.reprendre { true })
    }
}

/** La file à priorités du rendu (§12.5) : un seul fil, visibles d'abord, demandes inutiles annulées. */
class FileRenduTest {
    @Test
    fun `visibles puis suivantes puis precedentes, une seule a la fois`() = runBlocking {
        val executeur = Executors.newSingleThreadExecutor()
        val portee = CoroutineScope(SupervisorJob())
        val bloque = CompletableDeferred<Unit>()
        val ordre = Collections.synchronizedList(ArrayList<String>())
        val fils = Collections.synchronizedSet(HashSet<String>())
        val file = FileRendu<String, String>(portee, executeur.asCoroutineDispatcher(), { null }) { cle ->
            fils.add(Thread.currentThread().name)
            if (cle == "bloquante") bloque.await()
            ordre.add(cle)
            "image $cle"
        }
        try {
            // Une première demande occupe le fil pendant qu'on planifie les autres.
            val premiere = file.planifier(listOf("bloquante" to Priorite.VISIBLE))
            val attentes = file.planifier(
                listOf("bloquante" to Priorite.VISIBLE, "precedente" to Priorite.PRECEDENTE, "suivante" to Priorite.SUIVANTE, "visible" to Priorite.VISIBLE),
            )
            bloque.complete(Unit)
            withTimeout(5_000) { attentes.values.forEach { it.await() } }
            assertEquals("image bloquante", premiere.getValue("bloquante").await())
            assertEquals(listOf("bloquante", "visible", "suivante", "precedente"), ordre)
            assertEquals("un seul fil de rendu", 1, fils.size)
            assertEquals(4, file.rendusFaits)
        } finally {
            portee.cancel()
            executeur.shutdown()
        }
    }

    @Test
    fun `une demande plus utile est annulee avant de demarrer, une image en cache n'est pas refaite`() = runBlocking {
        val executeur = Executors.newSingleThreadExecutor()
        val portee = CoroutineScope(SupervisorJob())
        val bloque = CompletableDeferred<Unit>()
        val faits = Collections.synchronizedList(ArrayList<String>())
        val cache = mapOf("en-cache" to "image en cache")
        val file = FileRendu<String, String>(portee, executeur.asCoroutineDispatcher(), { cache[it] }) { cle ->
            if (cle == "bloquante") bloque.await()
            faits.add(cle)
            "image $cle"
        }
        try {
            file.planifier(listOf("bloquante" to Priorite.VISIBLE))
            val ancien = file.planifier(listOf("bloquante" to Priorite.VISIBLE, "page 5" to Priorite.SUIVANTE))
            // La personne a tourné : la page 5 n'est plus utile, la page 6 l'est.
            val nouveau = file.planifier(listOf("bloquante" to Priorite.VISIBLE, "page 6" to Priorite.VISIBLE, "en-cache" to Priorite.VISIBLE))
            assertTrue(ancien.getValue("page 5").isCancelled)
            assertTrue("déjà prête", nouveau.getValue("en-cache").isCompleted)
            bloque.complete(Unit)
            withTimeout(5_000) { nouveau.getValue("page 6").await() }
            assertEquals(listOf("bloquante", "page 6"), faits)
        } finally {
            portee.cancel()
            executeur.shutdown()
        }
    }

    @Test
    fun `une page illisible n'arrete jamais la file`() = runBlocking {
        val executeur = Executors.newSingleThreadExecutor()
        val portee = CoroutineScope(SupervisorJob())
        val file = FileRendu<String, String>(portee, executeur.asCoroutineDispatcher(), { null }) { cle ->
            if (cle == "abimee") throw IllegalStateException("PDF abîmé")
            "image $cle"
        }
        try {
            val attentes = file.planifier(listOf("abimee" to Priorite.VISIBLE, "bonne" to Priorite.SUIVANTE))
            try {
                withTimeout(5_000) { attentes.getValue("abimee").await() }
                fail("l'erreur doit arriver à qui attend")
            } catch (e: IllegalStateException) {
                assertEquals("PDF abîmé", e.message)
            }
            assertEquals("image bonne", withTimeout(5_000) { attentes.getValue("bonne").await() })
        } finally {
            portee.cancel()
            executeur.shutdown()
        }
    }
}

/** Thèmes de lecture : mêmes valeurs que le lecteur web (serveur/lecteur/tests/js/themes.test.mjs). */
class ThemesLectureTest {
    private fun argb(r: Int, v: Int, b: Int, a: Int = 255) = (a shl 24) or (r shl 16) or (v shl 8) or b
    private fun canaux(p: Int) = listOf((p shr 16) and 0xFF, (p shr 8) and 0xFF, p and 0xFF, (p ushr 24) and 0xFF)
    private fun pixel(theme: ThemeLecture, r: Int, v: Int, b: Int, seuil: Int = 127) =
        canaux(ThemesLecture.appliquer(ThemesLecture.matrice(theme, seuil), argb(r, v, b)))

    @Test
    fun `le blanc devient le papier, le noir l'encre, l'alpha ne change pas`() {
        val attendus = mapOf(
            ThemeLecture.SEPIA to (listOf(244, 236, 216) to listOf(59, 47, 37)),
            ThemeLecture.GRIS_CLAIR to (listOf(218, 218, 218) to listOf(20, 20, 20)),
            ThemeLecture.ANTHRACITE to (listOf(43, 45, 48) to listOf(226, 226, 226)),
            ThemeLecture.NOIR to (listOf(0, 0, 0) to listOf(255, 255, 255)),
        )
        for ((theme, couleurs) in attendus) {
            assertEquals("$theme : papier", couleurs.first + 255, pixel(theme, 255, 255, 255))
            assertEquals("$theme : encre", couleurs.second + 255, pixel(theme, 0, 0, 0))
            val f = ThemesLecture.fond(theme)
            assertEquals(couleurs.first, canaux(f).take(3))
        }
        val r = pixel(ThemeLecture.NOIR, 128, 128, 128)[0]
        assertTrue("gris moyen entre les deux : $r", r in 101..159)
        assertEquals(77, canaux(ThemesLecture.appliquer(ThemesLecture.matrice(ThemeLecture.SEPIA), argb(10, 20, 30, 77)))[3])
        assertNull(ThemesLecture.matrice(ThemeLecture.ORIGINAL))
        assertEquals(listOf(255, 255, 255), canaux(ThemesLecture.fond(ThemeLecture.ORIGINAL)).take(3))
        assertEquals(listOf(ThemeLecture.ANTHRACITE, ThemeLecture.NOIR), ThemeLecture.entries.filter { ThemesLecture.estInverse(it) })
    }

    @Test
    fun `contraste eleve - sous le seuil noir, au-dessus de seuil + 16 blanc`() {
        assertEquals(listOf(0, 0, 0, 255), pixel(ThemeLecture.CONTRASTE, 100, 100, 100, 150))
        assertEquals(listOf(0, 0, 0, 255), pixel(ThemeLecture.CONTRASTE, 150, 150, 150, 150))
        assertEquals(listOf(255, 255, 255, 255), pixel(ThemeLecture.CONTRASTE, 166, 166, 166, 150))
        assertEquals(listOf(128, 128, 128, 255), pixel(ThemeLecture.CONTRASTE, 158, 158, 158, 150))
        val m = ThemesLecture.matrice(ThemeLecture.CONTRASTE, 150)!!
        assertEquals(-16f * 150, m[4], 1e-3f)
        assertEquals(16f, m[0] + m[1] + m[2], 1e-4f)
        assertTrue(ThemesLecture.demandeSeuil(ThemeLecture.CONTRASTE))
        assertFalse(ThemesLecture.demandeSeuil(ThemeLecture.SEPIA))
    }

    @Test
    fun `seuil d'Otsu et histogramme de luminance`() {
        val cases = IntArray(256)
        assertEquals("page vide", 127, ThemesLecture.seuilOtsu(cases))
        cases[30] = 100
        cases[230] = 900
        val seuil = ThemesLecture.seuilOtsu(cases)
        assertTrue("$seuil", seuil in 30 until 230)
        val uniforme = IntArray(256).also { it[200] = 50 }
        assertEquals("page uniforme", 127, ThemesLecture.seuilOtsu(uniforme))

        val h = ThemesLecture.histogramme(intArrayOf(argb(255, 255, 255), argb(0, 0, 0), argb(255, 0, 0)))
        assertEquals(1, h[255])
        assertEquals(1, h[0])
        assertEquals(1, h[Math.round(0.299 * 255).toInt()])
        assertEquals(3, h.sum())
    }

    @Test
    fun `Otsu sur une image connue - un scan gris pale devient net`() {
        // Un « scan » : papier gris clair (200) bruité, encre gris moyen (90) : le seuil tombe entre les deux.
        val pixels = IntArray(10_000) { i ->
            val encre = i % 10 == 0
            val g = if (encre) 85 + i % 11 else 195 + i % 13
            argb(g, g, g)
        }
        val t = ThemesLecture.seuilOtsu(ThemesLecture.histogramme(pixels))
        assertTrue("seuil $t entre l'encre et le papier", t in 95..194)
        assertEquals(listOf(0, 0, 0, 255), pixel(ThemeLecture.CONTRASTE, 90, 90, 90, t))
        assertEquals(listOf(255, 255, 255, 255), pixel(ThemeLecture.CONTRASTE, 200, 200, 200, t))
    }

    @Test
    fun `inversion des annotations - le noir devient blanc, le blanc noir`() {
        val m = ThemesLecture.matriceInversionAnnotations()
        assertEquals(listOf(255, 255, 255, 255), canaux(ThemesLecture.appliquer(m, argb(0, 0, 0))))
        assertEquals(listOf(0, 0, 0, 255), canaux(ThemesLecture.appliquer(m, argb(255, 255, 255))))
        // Le rouge reste rouge (inversion + rotation de teinte de 180°).
        val rouge = canaux(ThemesLecture.appliquer(m, argb(155, 44, 44)))
        assertTrue("$rouge", rouge[0] > rouge[1] && rouge[0] > rouge[2])
        assertEquals(listOf(0, 0, 0), canaux(ThemesLecture.encre(ThemeLecture.ORIGINAL)).take(3))
        assertEquals(listOf(226, 226, 226), canaux(ThemesLecture.encre(ThemeLecture.ANTHRACITE)).take(3))
    }
}

/** Zones tactiles et balayage (T1). */
class GestesLectureTest {
    private val zones = ZonesTactiles(actives = true, largeurPourcent = 30, balayage = true)

    @Test
    fun `gauche precedente, droite suivante, milieu la barre`() {
        assertEquals(GesteLecture.Tourner(ActionLecture.PRECEDENTE, false), GestesLecture.toucher(100f, 400f, 1000f, 800f, zones, true))
        assertEquals(GesteLecture.Tourner(ActionLecture.SUIVANTE, false), GestesLecture.toucher(900f, 400f, 1000f, 800f, zones, true))
        assertEquals(GesteLecture.Barre, GestesLecture.toucher(500f, 400f, 1000f, 800f, zones, true))
        // Bandes réglables (bornées entre 10 et 50 %).
        assertEquals(GesteLecture.Barre, GestesLecture.toucher(150f, 400f, 1000f, 800f, zones.copy(largeurPourcent = 10), true))
        assertEquals(GesteLecture.Tourner(ActionLecture.PRECEDENTE, false), GestesLecture.toucher(80f, 400f, 1000f, 800f, zones.copy(largeurPourcent = 2), true))
    }

    @Test
    fun `zones coupees - les bords ne font rien, le milieu montre la barre, aucun balayage`() {
        assertEquals(GesteLecture.Rien, GestesLecture.toucher(900f, 400f, 1000f, 800f, zones, false))
        assertEquals(GesteLecture.Rien, GestesLecture.toucher(100f, 400f, 1000f, 800f, zones, false))
        assertEquals(GesteLecture.Barre, GestesLecture.toucher(500f, 400f, 1000f, 800f, zones, false))
        assertEquals(GesteLecture.Rien, GestesLecture.glisser(-300f, 0f, 1000f, 800f, zones, false))
        assertFalse(GestesLecture.zonesActives(zones, enScene = true, pedaleSeulementEnScene = true))
        assertTrue(GestesLecture.zonesActives(zones, enScene = true, pedaleSeulementEnScene = false))
        assertTrue(GestesLecture.zonesActives(zones, enScene = false, pedaleSeulementEnScene = true))
        assertFalse(GestesLecture.zonesActives(zones.copy(actives = false), enScene = false, pedaleSeulementEnScene = false))
        // Pédale apprise débranchée (indicateur allumé) : le toucher reprend le relais, même en scène.
        assertTrue(GestesLecture.zonesActives(zones, enScene = true, pedaleSeulementEnScene = true, pedaleDeconnectee = true))
        assertFalse(GestesLecture.zonesActives(zones, enScene = true, pedaleSeulementEnScene = true, pedaleDeconnectee = false))
        assertFalse(GestesLecture.zonesActives(zones.copy(actives = false), enScene = true, pedaleSeulementEnScene = true, pedaleDeconnectee = true))
    }

    @Test
    fun `sens haut et bas - en haut la precedente, en bas la suivante, balayage vers le haut`() {
        assertTrue(GestesLecture.vertical("VERTICAL"))
        assertFalse(GestesLecture.vertical("HORIZONTAL"))
        assertFalse(GestesLecture.vertical(null))
        assertEquals(GesteLecture.Tourner(ActionLecture.PRECEDENTE, false), GestesLecture.toucher(500f, 100f, 1000f, 800f, zones, true, vertical = true))
        assertEquals(GesteLecture.Tourner(ActionLecture.SUIVANTE, false), GestesLecture.toucher(500f, 700f, 1000f, 800f, zones, true, vertical = true))
        assertEquals("le bord droit n'est plus une zone", GesteLecture.Barre, GestesLecture.toucher(950f, 400f, 1000f, 800f, zones, true, vertical = true))
        assertEquals(GesteLecture.Tourner(ActionLecture.SUIVANTE, true), GestesLecture.glisser(10f, -200f, 1000f, 800f, zones, true, vertical = true))
        assertEquals(GesteLecture.Rien, GestesLecture.glisser(-200f, 10f, 1000f, 800f, zones, true, vertical = true))
    }

    @Test
    fun `balayage horizontal comme un livre`() {
        assertEquals(GesteLecture.Tourner(ActionLecture.SUIVANTE, true), GestesLecture.glisser(-200f, 20f, 1000f, 800f, zones, true))
        assertEquals(GesteLecture.Tourner(ActionLecture.PRECEDENTE, true), GestesLecture.glisser(200f, -20f, 1000f, 800f, zones, true))
        assertEquals("trop court", GesteLecture.Rien, GestesLecture.glisser(-50f, 0f, 1000f, 800f, zones, true))
        assertEquals("trop vertical", GesteLecture.Rien, GestesLecture.glisser(-200f, 180f, 1000f, 800f, zones, true))
        assertEquals("balayage coupé", GesteLecture.Rien, GestesLecture.glisser(-200f, 0f, 1000f, 800f, zones.copy(balayage = false), true))
    }
}

/** Le cadre du rognage manuel (§5.3) : repère de lecture ↔ repère des annotations. */
class CadreRognageTest {
    @Test
    fun `depart - le rognage choisi, sinon l'automatique, sinon la page`() {
        assertEquals(Boite(0.1, 0.2, 0.9, 0.8), CadreRognage.depart(listOf(0.1, 0.2, 0.9, 0.8), listOf(0.0, 0.0, 0.5, 0.5), 0))
        assertEquals(Boite(0.0, 0.0, 0.5, 0.5), CadreRognage.depart(null, listOf(0.0, 0.0, 0.5, 0.5), 0))
        assertEquals(Boite(0.0, 0.0, 1.0, 1.0), CadreRognage.depart(null, null, 90))
        // Rotation de 90° : le cadre est montré « à l'endroit ».
        val tourne = CadreRognage.depart(listOf(0.1, 0.2, 0.9, 0.8), null, 90)
        assertEquals(0.2, tourne.x0, 1e-9)
        assertEquals(0.1, tourne.y0, 1e-9)
        assertEquals(0.8, tourne.x1, 1e-9)
        assertEquals(0.9, tourne.y1, 1e-9)
    }

    @Test
    fun `aller-retour par le repere de lecture, pour chaque rotation`() {
        val rognage = listOf(0.1, 0.2, 0.7, 0.95)
        for (rotation in listOf(0, 90, 180, 270)) {
            val cadre = CadreRognage.depart(rognage, null, rotation)
            assertEquals("rotation $rotation", rognage, CadreRognage.aEnregistrer(cadre, rotation))
        }
    }

    @Test
    fun `on attrape le bord le plus proche et il reste dans la page`() {
        val cadre = Boite(0.1, 0.1, 0.9, 0.9)
        val bords = CadreRognage.bordsPres(cadre, 0.11, 0.5, 0.03, 0.03)
        assertTrue(bords.gauche && !bords.droite && !bords.haut && !bords.bas)
        assertTrue(CadreRognage.bordsPres(cadre, 0.5, 0.5, 0.03, 0.03).aucun)
        val coin = CadreRognage.bordsPres(cadre, 0.89, 0.91, 0.03, 0.03)
        assertTrue(coin.droite && coin.bas)
        assertEquals(Boite(0.0, 0.1, 0.9, 0.9), CadreRognage.deplacer(cadre, bords, -0.5, 0.0))
        // Jamais plus petit que 5 % : la page ne disparaît pas.
        val reduit = CadreRognage.deplacer(cadre, bords, 2.0, 0.0)
        assertEquals(0.85, reduit.x0, 1e-9)
    }
}
