package fr.partitions.lecteur.lecture

import android.view.View
import android.view.ViewGroup
import androidx.activity.ComponentActivity
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.annotations.LocalFabriqueSaisie
import fr.partitions.lecteur.annotations.Outil
import fr.partitions.lecteur.annotations.SaisieFactice
import fr.partitions.lecteur.annotations.ServiceAnnotations
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.theme.ThemePartitions
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Le lecteur sur un téléphone tenu droit, au doigt : le haut de la page n'est jamais caché par la barre
 * (§12.6), et écrire au doigt ne tourne jamais la page par accident (§12.8).
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w360dp-h780dp-port-hdpi")
class LecteurTelephoneTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private lateinit var essai: ConteneurEssai
    private val service get() = ServiceAnnotations.de(essai.conteneur)
    private var quitte = 0
    private var saisie: SaisieFactice? = null

    private val navigateur = object : Navigateur {
        override fun aller(route: Any) = Unit
        override fun retour() {
            quitte++
        }
        override fun remplacerTout(route: Any) = Unit
    }

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun attendre(condition: SemanticsMatcher) =
        compose.waitUntil(20_000) { compose.onAllNodes(condition).fetchSemanticsNodes().isNotEmpty() }

    private fun repere(texte: String) = attendre(hasTestTag("repere") and hasText(texte))

    private fun cadre(repere: String): Rect = compose.onNodeWithTag(repere).fetchSemanticsNode().boundsInRoot

    private fun ouvrir(route: RouteLecture = RouteLecture(partie = RADETZKY_CLARINETTE), place: String = "p. 2/3") {
        compose.setContent {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalFabriqueSaisie provides { SaisieFactice().also { saisie = it } }) {
                ThemePartitions(ProfilEcran.CLASSIQUE) { EcranLecture(route, navigateur) }
            }
        }
        attendre(hasTestTag("pages"))
        repere(place)
    }

    /** Une clarinette qui finit sur une page pleine : la page 2 du PDF d'essai, lue en dernier. */
    private fun finirSurUnePagePleine() {
        val ligne = essai.conteneur.depot.ligne(RADETZKY_CLARINETTE)!!
        val ordre = JsonArray(listOf(0, 2, 1).map { JsonPrimitive(it) })
        essai.conteneur.depot.ecrire(ligne.copy(donnees = JsonObject(ligne.donnees + ("ordre_lecture" to ordre))))
    }

    private fun toucherEcran(fractionX: Float) {
        compose.onNodeWithTag("ecran:Lecture").performTouchInput { click(Offset(width * fractionX, height * 0.5f)) }
        compose.waitForIdle()
    }

    private fun annoter() {
        compose.onNodeWithText("Annoter").performClick()
        attendre(hasTestTag("barre-annotations"))
    }

    @Test
    fun `le haut de la page est sous la barre du lecteur, et ne bouge pas en tournant les pages`() {
        ouvrir()
        val barre = cadre("barre-lecture")
        annoter()
        attendre(hasTestTag("barre-commandes"))
        val page = cadre("calque-entree")
        assertTrue("page $page sous la barre $barre", page.top >= barre.bottom)
        // Les outils se partagent le blanc du haut et celui du bas : aucune page n'est cachée, même la plus haute.
        val hauts = ArrayList<Float>()
        for (bouton in listOf("page-precedente", "page-suivante", "page-suivante")) {
            compose.onNodeWithTag(bouton).performClick()
            compose.waitForIdle()
            // Chaque moitié de la barre lit la base de son côté : l'une peut arriver un instant avant l'autre.
            attendre(hasTestTag("barre-commandes"))
            attendre(hasTestTag("barre-annotations"))
            val p = cadre("calque-entree")
            hauts.add(p.top)
            assertTrue("commandes au-dessus de $p", cadre("barre-commandes").bottom <= p.top)
            assertTrue("outils sous $p : ${cadre("barre-annotations")}", cadre("barre-annotations").top >= p.bottom)
        }
        assertEquals("même place pour toutes les pages", listOf(page.top, page.top, page.top), hauts)
        assertEquals("les outils restent ouverts", Outil.STYLO, service.choix.value.outil)
        compose.onNodeWithTag("page-suivante").assertIsNotEnabled()
        compose.onNodeWithText("Terminer").performClick()
        repere("p. 3/3")
    }

    @Test
    fun `en ecrivant au doigt, un geste a cote de la page ne tourne pas la page et n'ouvre rien`() {
        ouvrir()
        annoter()
        val page = cadre("calque-entree")
        val barre = cadre("barre-annotations")
        val ecran = cadre("pages")
        // Le blanc sous la page, ou au-dessus : là où il en reste.
        val sousLaPage = barre.top - page.bottom
        val y = if (sousLaPage > 20f) page.bottom + sousLaPage / 2 else page.top - 10f
        compose.onNodeWithTag("pages").performTouchInput {
            down(Offset(ecran.width * 0.8f, y))
            for (i in 1..6) moveTo(Offset(ecran.width * (0.8f - 0.1f * i), y))
            up()
        }
        compose.waitForIdle()
        compose.onNodeWithTag("pages").performTouchInput { click(Offset(ecran.width * 0.95f, y)) }
        compose.waitForIdle()
        assertEquals(Outil.STYLO, service.choix.value.outil)
        compose.onNodeWithText("Terminer").performClick()
        repere("p. 2/3")
    }

    /** Rien à annoter sur une pause : les outils se ferment, et l'écran répond comme à la lecture. */
    @Test
    fun `en annotant une setlist, la pause ne bloque pas l'ecran`() {
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e2"), "2/5 · p. 1/3")
        annoter()
        repeat(3) {
            attendre(hasTestTag("page-suivante"))
            compose.onNodeWithTag("page-suivante").performClick()
            compose.waitForIdle()
        }
        attendre(hasTestTag("page-speciale"))
        compose.waitForIdle()
        compose.onNodeWithTag("barre-annotations").assertDoesNotExist()
        assertEquals("plus d'outil choisi sans barre pour le quitter", Outil.AUCUN, service.choix.value.outil)
        // Un toucher au milieu montre la barre du lecteur, un toucher à droite tourne la page.
        toucherEcran(0.5f)
        attendre(hasTestTag("barre-lecture"))
        toucherEcran(0.95f)
        attendre(hasTestTag("calque-annotations"))
        compose.onNodeWithTag("page-speciale").assertDoesNotExist()
        compose.onNodeWithTag("barre-annotations").assertDoesNotExist()
    }

    /** Ce que la barre, le bandeau « Ensuite » et la proposition de scène laissent voir d'une page pleine. */
    private fun controlerSetlist(bandeauVoulu: String, margeDuHaut: Float = 0f) {
        finirSurUnePagePleine()
        ouvrir(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e1", position = 2), "1/5 · p. 2/3")
        val barre = cadre("barre-lecture")
        assertTrue("tous les boutons sur une ligne : $barre", barre.height <= 110 * 1.5f)
        val proposition = cadre("proposition-scene")
        compose.onNodeWithText("Pas maintenant").performClick()
        attendre(hasTestTag("bandeau-ensuite"))
        val bandeau = cadre("bandeau-ensuite")
        compose.onNodeWithText(bandeauVoulu, substring = true).assertIsDisplayed()
        annoter()
        val page = cadre("calque-entree")
        assertTrue("page $page sous la barre $barre", page.top >= barre.bottom - margeDuHaut)
        // Les 12 derniers dp d'une page A4 à cette taille sont sa marge du bas (1 cm sur le papier) : rien d'écrit.
        val marge = 12 * 1.5f
        assertTrue("page $page au-dessus du bandeau $bandeau", page.bottom <= bandeau.top + marge)
        assertTrue("page $page au-dessus de la proposition $proposition", page.bottom <= proposition.top + marge)
    }

    @Test
    fun `setlist - la barre tient sur une ligne, rien ne cache le bas de la page`() = controlerSetlist("Ensuite : 2/5 Le Beau")

    /** Le même téléphone, moins les barres d'Android (en répétition). */
    @Test
    @Config(qualifiers = "w360dp-h704dp-port-hdpi")
    fun `setlist, ecran un peu moins haut - rien ne cache le bas de la page`() = controlerSetlist("Ensuite : 2/5 Le Beau")

    /**
     * Un petit téléphone : le bandeau et la proposition se font plus petits pour laisser voir la fin du morceau.
     * La plus haute page de la partie touche le bas de l'écran : la barre mord un peu sur la marge du haut.
     */
    @Test
    @Config(qualifiers = "w360dp-h640dp-port-hdpi")
    fun `setlist, petit telephone - rien ne cache la fin du morceau`() = controlerSetlist("→ enchaîner : 2/5 Le Beau", margeDuHaut = 5 * 1.5f)

    @Test
    fun `retour pendant l'ecriture - on revient a la lecture sans quitter la partition`() {
        ouvrir()
        annoter()
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        compose.waitForIdle()
        assertEquals("retour à la lecture", Outil.AUCUN, service.choix.value.outil)
        assertTrue("toujours dans le lecteur", !compose.activity.isFinishing && quitte == 0)
        repere("p. 2/3")
    }

    @Test
    fun `retour juste apres un trait repris au bord par Android - on continue d'ecrire`() {
        ouvrir()
        annoter()
        val avant = bords()
        assertEquals("200 dp, la limite d'Android par bord", 300, avant.height())
        // Android a pris pour un « retour » un trait parti du bord, en haut de la page.
        compose.runOnUiThread {
            saisie!!.rappel!!.traitReprisParAndroid(300f)
            compose.activity.onBackPressedDispatcher.onBackPressed()
        }
        compose.waitForIdle()
        assertEquals("toujours les outils", Outil.STYLO, service.choix.value.outil)
        assertEquals("la bande réservée est venue là où l'on écrit", 300, bords().centerY())
        // Un autre toucher depuis : le « retour » suivant ne vient plus de ce trait-là.
        compose.runOnUiThread {
            saisie!!.rappel!!.traitReprisParAndroid(300f)
            saisie!!.rappel!!.toucherPose()
            compose.activity.onBackPressedDispatcher.onBackPressed()
        }
        compose.waitForIdle()
        assertEquals("un vrai retour termine", Outil.AUCUN, service.choix.value.outil)
        assertNull("à la lecture, les gestes d'Android marchent partout", bordsOuNull())
    }

    @Test
    fun `retour pendant la saisie d'un texte - le texte tape est pose, pas perdu`() {
        ouvrir()
        annoter()
        compose.onNodeWithTag("outil-texte").performScrollTo().performClick()
        compose.onNodeWithTag("calque-entree").performTouchInput { click(Offset(width * 0.3f, height * 0.3f)) }
        attendre(hasTestTag("champ-texte"))
        compose.onNodeWithTag("champ-texte").performTextInput("rit. ici")
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        compose.waitUntil(10_000) {
            runBlocking { essai.conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first() }.any { it.dessin["texte"] == JsonPrimitive("rit. ici") }
        }
        compose.waitForIdle()
        assertEquals("toujours l'outil Texte", Outil.TEXTE, service.choix.value.outil)
        compose.onNodeWithTag("champ-texte").assertDoesNotExist()
    }

    /** La bande des bords laissée à l'appli pendant qu'on annote (null : aucune). */
    private fun bordsOuNull(): android.graphics.Rect? {
        fun chercher(v: View): List<android.graphics.Rect> =
            v.systemGestureExclusionRects + ((v as? ViewGroup)?.let { g -> (0 until g.childCount).flatMap { chercher(g.getChildAt(it)) } } ?: emptyList())
        return chercher(compose.activity.window.decorView).singleOrNull()
    }

    private fun bords() = bordsOuNull()!!
}
