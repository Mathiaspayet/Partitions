package fr.partitions.lecteur.annotations

import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.click
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Le calque d'annotations dans un lecteur minimal : ce qu'il dessine, quand il prend les touchers
 * (outils gomme, symboles, texte), quand il les laisse au lecteur (lecture, stylet seulement,
 * verrouillé), et la saisie au stylet qu'il active.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class CalqueAnnotationsTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer().also { DonneesEssai.remplir(it.conteneur) }
    private val conteneur get() = essai.conteneur
    private val service get() = ServiceAnnotations.de(conteneur)
    private val fausse = SaisieFactice()
    private var page: PageAffichee? = null
    private var tapesDuLecteur = 0

    @After
    fun fermer() = essai.fermer()

    private fun afficher(verrouille: Boolean = false) {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur, LocalFabriqueSaisie provides { fausse }) {
                ThemePartitions {
                    LecteurEssai(
                        RADETZKY_CLARINETTE, "partie-essai.pdf", 0, verrouille = verrouille,
                        gestes = Modifier.pointerInput(Unit) { detectTapGestures { tapesDuLecteur++ } },
                        pageVue = { page = it },
                    )
                }
            }
        }
        attendreNombre(2)
    }

    private fun attendreNombre(n: Int) {
        compose.waitUntil(5_000) {
            runCatching { compose.onNodeWithTag("calque-annotations").fetchSemanticsNode().config[NombreAnnotations] == n }.getOrDefault(false)
        }
    }

    /** La barre attend le compte lu dans la base pour s'afficher en une fois (§12.9) : on l'attend aussi. */
    private fun attendreBarre() {
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("barre-annotations").fetchSemanticsNodes().isNotEmpty() }
    }

    /** Position dans la boîte des touchers du calque (partie visible de la page) d'un point du repère. */
    private fun local(u: Double, v: Double): Offset {
        val p = page!!
        val e = p.versEcran(Point(u, v))
        return Offset((e.x - p.rectangleEcran.left).toFloat(), (e.y - p.rectangleEcran.top).toFloat())
    }

    private fun lignes() = runBlocking { conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first() }

    @Test
    fun `en lecture, le calque dessine sans prendre les touchers, Annoter ouvre la barre et active la saisie`() {
        afficher()
        compose.onNodeWithTag("calque-entree").assertDoesNotExist()
        compose.onNodeWithTag("annoter").assertExists()
        assertFalse(fausse.estActive)

        compose.onNodeWithTag("annoter").performClick()
        compose.waitForIdle()
        assertEquals(Outil.STYLO, service.choix.value.outil)
        attendreBarre()
        compose.onNodeWithTag("barre-annotations").assertExists()
        assertTrue("saisie active sur la page", fausse.estActive)
        assertEquals(page!!.rectangleEcran, fausse.zone)
        assertTrue("la barre est une zone laissée au doigt", fausse.exclusions.any { it.height() > 0 && it.top <= 1f })
        // Stylo : les touchers de la page sont pour la saisie ; le calque ne garde que le bout gomme du stylet.

        compose.onNodeWithTag("terminer").performClick()
        compose.waitForIdle()
        assertEquals(Outil.AUCUN, service.choix.value.outil)
        assertFalse(fausse.estActive)
        assertEquals("un bouton de la barre ne tourne pas la page", 0, tapesDuLecteur)
        // Outil fermé : un toucher sur la page est pour le lecteur.
        compose.onNodeWithTag("calque-annotations").performTouchInput { click(center) }
        compose.waitForIdle()
        assertEquals(1, tapesDuLecteur)
    }

    @Test
    fun `gomme au doigt - l'annotation touchee disparait, le lecteur ne recoit pas le geste`() {
        afficher()
        service.choisirOutil(Outil.GOMME)
        compose.waitForIdle()
        compose.onNodeWithTag("calque-entree").performTouchInput {
            down(local(0.10, 0.318))
            moveTo(local(0.20, 0.318))
            moveTo(local(0.30, 0.318))
            up()
        }
        compose.waitUntil(5_000) { runBlocking { conteneur.depot.ligne(uuid("annotation:camille-texte"))!!.supprime } }
        attendreNombre(1)
        assertEquals(0, tapesDuLecteur)
    }

    @Test
    fun `symbole pose d'un toucher, puis texte ecrit dans le formulaire`() {
        afficher()
        service.choisirOutil(Outil.SYMBOLE)
        compose.waitForIdle()
        attendreBarre()
        compose.onNodeWithTag("symbole-point_orgue").performClick()
        compose.onNodeWithTag("calque-entree").performTouchInput { click(local(0.7, 0.55)) }
        compose.waitUntil(5_000) { lignes().any { it.dessin["symbole"]?.jsonPrimitive?.content == "point_orgue" } }
        val s = lignes().single { it.dessin["symbole"]?.jsonPrimitive?.content == "point_orgue" }
        assertEquals(0.7, s.dessin["x"]!!.jsonPrimitive.content.toDouble(), 2e-3)
        assertEquals(0.55, s.dessin["y"]!!.jsonPrimitive.content.toDouble(), 2e-3)
        assertEquals(0, tapesDuLecteur)

        compose.onNodeWithTag("outil-texte").performClick()
        compose.onNodeWithTag("calque-entree").performTouchInput { click(local(0.3, 0.9)) }
        compose.onNodeWithTag("formulaire-texte").assertExists()
        compose.onNodeWithTag("champ-texte").performTextInput("Plus fort")
        compose.onNodeWithTag("valider-texte").performClick()
        compose.waitUntil(5_000) { lignes().any { it.dessin["texte"]?.jsonPrimitive?.content == "Plus fort" } }
        compose.onNodeWithTag("formulaire-texte").assertDoesNotExist()
    }

    @Test
    fun `stylet seulement - le doigt reste au lecteur, meme avec la gomme`() {
        runBlocking { conteneur.reglages.modifier { it.copy(styletSeulement = true) } }
        attendre { conteneur.reglagesActuels.value.styletSeulement }
        afficher()
        service.choisirOutil(Outil.GOMME)
        compose.waitForIdle()
        compose.onNodeWithTag("calque-entree").performTouchInput { click(local(0.15, 0.318)) }
        compose.waitForIdle()
        assertEquals("le toucher du doigt est passé au lecteur", 1, tapesDuLecteur)
        assertFalse(conteneur.depot.ligne(uuid("annotation:camille-texte"))!!.supprime)
    }

    @Test
    fun `verrouille (scene) - dessin seul, ni barre, ni outil, ni saisie`() {
        service.choisirOutil(Outil.GOMME)
        afficher(verrouille = true)
        compose.onNodeWithTag("annoter").assertDoesNotExist()
        compose.onNodeWithTag("barre-annotations").assertDoesNotExist()
        compose.onNodeWithTag("calque-entree").assertDoesNotExist()
        service.choisirOutil(Outil.STYLO)
        compose.waitForIdle()
        assertFalse(fausse.estActive)
        compose.onNodeWithTag("calque-annotations").assert(SemanticsMatcher.expectValue(NombreAnnotations, 2))
        // Même une fois le compte lu dans la base (une barre ne s'affiche qu'à ce moment-là) : aucune barre.
        Thread.sleep(200)
        compose.mainClock.advanceTimeBy(500)
        compose.waitForIdle()
        compose.onNodeWithTag("barre-annotations").assertDoesNotExist()
    }

    @Test
    fun `l'autre compte se montre en lecture seule quand le reglage le demande`() {
        EssaiAnnotations.annotationRecue(
            conteneur, "sacha-p0", DonneesEssai.SACHA, RADETZKY_CLARINETTE, 0, "texte",
            kotlinx.serialization.json.buildJsonObject {
                put("x", kotlinx.serialization.json.JsonPrimitive(0.5)); put("y", kotlinx.serialization.json.JsonPrimitive(0.9))
                put("texte", kotlinx.serialization.json.JsonPrimitive("Sacha")); put("taille", kotlinx.serialization.json.JsonPrimitive(0.03))
            },
        )
        afficher()
        runBlocking { conteneur.reglages.modifier { it.copy(annotationsAutreCompte = true) } }
        attendreNombre(3)
        // La gomme ne touche pas l'annotation de l'autre compte.
        service.choisirOutil(Outil.GOMME)
        compose.waitForIdle()
        compose.onNodeWithTag("calque-entree").performTouchInput {
            down(local(0.48, 0.915))
            moveTo(local(0.6, 0.915))
            up()
        }
        compose.waitForIdle()
        Thread.sleep(200)
        assertFalse(conteneur.depot.ligne(uuid("annotation:sacha-p0"))!!.supprime)
        attendreNombre(3)
    }

    @Test
    fun `la barre passe en bas sur demande, et s'ecarte du formulaire ouvert`() {
        afficher()
        compose.onNodeWithTag("annoter").performClick()
        compose.waitForIdle()
        attendreBarre()
        val hauteur = compose.onNodeWithTag("calque-annotations").fetchSemanticsNode().boundsInRoot.height
        fun hautDeLaBarre() = compose.onNodeWithTag("barre-annotations").fetchSemanticsNode().boundsInRoot.top
        assertTrue("barre en haut par défaut", hautDeLaBarre() < 1f)

        compose.onNodeWithTag("deplacer-barre").performClick()
        compose.waitUntil(5_000) { hautDeLaBarre() > hauteur / 2 }
        assertEquals("bas", runBlocking { conteneur.reglages.fluxModule(ServiceAnnotations.CLE_BARRE, "").first() })
        assertTrue("la saisie laisse la barre au doigt", fausse.exclusions.any { it.bottom > hauteur - 2f })
        assertTrue(
            "le haut de la page, que la barre a quitté, est de nouveau pour l'encre : ${fausse.exclusions}",
            fausse.exclusions.none { it.top < hauteur / 2 },
        )

        // Un texte demandé en bas de la page : la barre remonte pour ne pas le cacher, puis redescend.
        service.choisirOutil(Outil.TEXTE)
        compose.waitForIdle()
        compose.onNodeWithTag("calque-entree").performTouchInput { click(local(0.5, 0.7)) }
        compose.waitUntil(5_000) { hautDeLaBarre() < 1f }
        compose.onNodeWithTag("formulaire-texte").assertExists()
        service.fermerDemande()
        compose.waitUntil(5_000) { hautDeLaBarre() > hauteur / 2 }
    }

    @Test
    fun `reprise - les copies faites ailleurs arrivent avant le toucher, le bandeau le dit sans rien doubler`() {
        // Une nouvelle version de la partie, l'ancienne annotée : le bandeau propose la reprise.
        val nouvelle = uuid("partie:radetzky:clarinette-1:v2")
        val ancienne = conteneur.depot.ligne(RADETZKY_CLARINETTE)!!
        conteneur.depot.ecrire(ancienne.copy(uuid = nouvelle, donnees = kotlinx.serialization.json.JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonNull))))
        conteneur.depot.ecrire(ancienne.copy(donnees = kotlinx.serialization.json.JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonPrimitive(nouvelle)))))
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions { PropositionReprise(nouvelle) }
            }
        }
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("reprendre").fetchSemanticsNodes().isNotEmpty() }
        // Pendant que le bandeau est affiché, la synchro apporte les copies faites sur l'autre appareil.
        val miennes = runBlocking { conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first() }.filter { it.utilisateur == DonneesEssai.CAMILLE }
        for (a in miennes) EssaiAnnotations.annotationRecue(conteneur, "copie-${a.uuid}", DonneesEssai.CAMILLE, nouvelle, a.page, a.type, a.dessin)
        compose.onNodeWithTag("reprendre").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText("déjà sur cette version", substring = true).fetchSemanticsNodes().isNotEmpty() }
        compose.onAllNodesWithText("reprise.", substring = true).assertCountEquals(0)
        assertEquals("aucun doublon", miennes.size, runBlocking { conteneur.bibliotheque.annotations(nouvelle).first() }.size)
    }

    @Test
    fun `reprise - un trait ecrit pendant que le bandeau est affiche n'empeche pas de reprendre`() {
        // En répétition : on note d'abord une respiration, puis on touche « Reprendre » (constat AND-CF-1).
        val nouvelle = uuid("partie:radetzky:clarinette-1:v2")
        val ancienne = conteneur.depot.ligne(RADETZKY_CLARINETTE)!!
        conteneur.depot.ecrire(ancienne.copy(uuid = nouvelle, donnees = kotlinx.serialization.json.JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonNull))))
        conteneur.depot.ecrire(ancienne.copy(donnees = kotlinx.serialization.json.JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonPrimitive(nouvelle)))))
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides conteneur) {
                ThemePartitions { PropositionReprise(nouvelle) }
            }
        }
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("reprendre").fetchSemanticsNodes().isNotEmpty() }
        val p = EssaiAnnotations.page(nouvelle, "partie-essai.pdf", 0, Taille(800.0, 1200.0))
        val a = p.versEcran(Point(0.2, 0.6))
        val b = p.versEcran(Point(0.4, 0.61))
        val trait = runBlocking { service.tracer(p, EssaiAnnotations.trait(a.x.toFloat(), a.y.toFloat(), b.x.toFloat(), b.y.toFloat()), OutilEncre.STYLO) }
        compose.waitForIdle()
        compose.onNodeWithTag("reprendre").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText("4 annotations reprises.", substring = true).fetchSemanticsNodes().isNotEmpty() }
        val miennes = runBlocking { conteneur.bibliotheque.annotations(nouvelle).first() }.filter { it.utilisateur == DonneesEssai.CAMILLE }
        assertEquals("les 4 copies et le trait", 5, miennes.size)
        assertTrue(miennes.any { it.uuid == trait })
    }

    /** La barre seule, l'outil déjà choisi (comme à l'ouverture de « Annoter »). */
    private fun afficherBarre(c: fr.partitions.lecteur.Conteneur) {
        ServiceAnnotations.de(c).choisirOutil(Outil.SYMBOLE)
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides c) {
                ThemePartitions { BarreAnnotationsInterne(enBas = false) }
            }
        }
    }

    @Test
    fun `la barre ne dit pas « pas encore reliee » a une tablette reliee pendant que la base repond`() {
        // Première image, avant toute réponse de la base (horloge de Compose arrêtée) : jamais le message
        // des tablettes pas reliées (faux, et sur une liseuse un rafraîchissement de plus), ni une barre
        // à moitié lue : elle attend la réponse de la base pour s'afficher en une fois (§12.9).
        compose.mainClock.autoAdvance = false
        afficherBarre(conteneur)
        compose.onAllNodesWithText("pas encore reliée", substring = true).assertCountEquals(0)
        compose.onAllNodesWithTag("barre-annotations").assertCountEquals(0)
        // Puis la base a répondu : toujours les outils, et l'autre compte de la maison.
        compose.mainClock.autoAdvance = true
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("autre-compte").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("symbole-point_orgue").assertExists()
        compose.onAllNodesWithText("pas encore reliée", substring = true).assertCountEquals(0)
    }

    @Test
    fun `la barre s'affiche en une fois, complete - jamais les outils sans le bouton de l'autre compte`() {
        // Sur une liseuse, chaque changement est un rafraîchissement : la barre ne doit pas montrer ses
        // outils puis, un instant après, le bouton « Annotations de … » (§12.9). On regarde chaque image.
        compose.mainClock.autoAdvance = false
        afficherBarre(conteneur)
        var images = 0
        var complete = false
        while (!complete && images < 400) {
            val outils = compose.onAllNodesWithTag("symbole-point_orgue").fetchSemanticsNodes().isNotEmpty()
            val autre = compose.onAllNodesWithTag("autre-compte").fetchSemanticsNodes().isNotEmpty()
            assertEquals("image $images : les outils et l'autre compte arrivent ensemble", outils, autre)
            compose.onAllNodesWithText("pas encore reliée", substring = true).assertCountEquals(0)
            complete = outils && autre
            Thread.sleep(5)
            compose.mainClock.advanceTimeByFrame()
            images++
        }
        assertTrue("la barre finit par s'afficher", complete)
        compose.mainClock.autoAdvance = true
    }

    @Test
    fun `le bouton nomme l'autre compte, et dit « des autres » s'il y en a plusieurs`() {
        // La barre n'écrit que le prénom ; la phrase entière est pour le lecteur d'écran.
        afficherBarre(conteneur)
        compose.waitUntil(5_000) { compose.onAllNodesWithContentDescription("Annotations de Sacha").fetchSemanticsNodes().isNotEmpty() }
        DonneesEssai.compte(conteneur, "noa", "Noa")
        compose.waitUntil(5_000) { compose.onAllNodesWithContentDescription("Annotations des autres").fetchSemanticsNodes().isNotEmpty() }
    }

    @Test
    fun `une tablette pas reliee le dit dans la barre, une fois la base lue`() {
        val vide = ConteneurEssai.creer()
        try {
            afficherBarre(vide.conteneur)
            compose.waitUntil(5_000) { compose.onAllNodesWithText("pas encore reliée", substring = true).fetchSemanticsNodes().isNotEmpty() }
            compose.onAllNodesWithTag("symbole-point_orgue").assertCountEquals(0)
        } finally {
            vide.fermer()
        }
    }
}
