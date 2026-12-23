package fr.partitions.lecteur.annotations

import android.graphics.PointF
import android.graphics.RectF
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.SACHA
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.noyau.geometrie.Point
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import kotlin.math.cos
import kotlin.math.sin

/**
 * Captures du calque d'annotations (Roborazzi) sur la tablette classique et sur la liseuse e-ink :
 * chaque outil, chaque symbole, la couche de l'autre compte, la sélection, les formulaires du texte et
 * du lien, la proposition de reprise et la page verrouillée (scène). Sur e-ink, seuls le noir et le
 * gris existent.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesAnnotationsTest(private val profil: ProfilsCapture) {
    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil).also { DonneesEssai.remplir(it.conteneur) }
    private val conteneur get() = essai.conteneur
    private val service get() = ServiceAnnotations.de(conteneur)
    private val eink get() = profil.profil == fr.partitions.lecteur.reglages.ProfilEcran.EINK
    private var page: PageAffichee? = null

    @After
    fun fermer() = essai.fermer()

    // --- Annotations écrites comme le ferait le service (repère normalisé de la page, §5.5) ---

    private fun couleur(c: String, surligneur: Boolean = false) = Palettes.pourProfil(c, eink, surligneur)

    private fun creer(partie: String, page: Int, type: String, dessin: JsonObject): String =
        runBlocking { conteneur.ecritures.creerAnnotation(partie, page, type, dessin).uuid }

    private fun trait(partie: String, page: Int, points: List<Pair<Double, Double>>, c: String, epaisseur: Double, surligneur: Boolean = false) =
        creer(
            partie, page, if (surligneur) "surligneur" else "trait",
            buildJsonObject {
                put("points", buildJsonArray { points.forEachIndexed { i, (x, y) -> add(buildJsonArray { add(x); add(y); add(if (surligneur) 1.0 else 0.55 + 0.35 * sin(i * 0.4)) }) } })
                put("couleur", couleur(c, surligneur)); put("epaisseur", epaisseur); put("opacite", if (surligneur) Palettes.OPACITE_SURLIGNEUR else 1.0)
            },
        )

    private fun texte(partie: String, page: Int, x: Double, y: Double, t: String, taille: Double = 0.025, c: String = "#000000") =
        creer(partie, page, "texte", buildJsonObject { put("x", x); put("y", y); put("texte", t); put("taille", taille); put("couleur", couleur(c)) })

    private fun symbole(partie: String, page: Int, x: Double, y: Double, nom: String, taille: Double = 0.04, c: String = "#000000") =
        creer(partie, page, "symbole", buildJsonObject { put("x", x); put("y", y); put("symbole", nom); put("taille", taille); put("couleur", couleur(c)) })

    private fun lien(partie: String, page: Int, x: Double, y: Double, l: Double, h: Double, cible: Int, cibleY: Double?, libelle: String) =
        creer(
            partie, page, "lien",
            buildJsonObject {
                put("x", x); put("y", y); put("largeur", l); put("hauteur", h); put("cible_page", cible)
                if (cibleY != null) put("cible_y", cibleY)
                put("libelle", libelle)
            },
        )

    private fun ellipse(cx: Double, cy: Double, rx: Double, ry: Double, n: Int = 28) =
        (0..n).map { i -> val t = 2 * Math.PI * i / n + 0.3; cx + rx * cos(t) to cy + ry * sin(t) }

    /** Les annotations d'une page de travail : un trait de chaque outil, des symboles, un lien. */
    private fun pageAnnotee() {
        trait(RADETZKY_CLARINETTE, 0, ellipse(0.62, 0.405, 0.09, 0.03), "#9B2C2C", 0.003)
        trait(RADETZKY_CLARINETTE, 0, listOf(0.14 to 0.245, 0.35 to 0.245, 0.58 to 0.246), "#F2C200", 0.02, surligneur = true)
        trait(RADETZKY_CLARINETTE, 0, (0..14).map { 0.2 + it * 0.02 to 0.5 + 0.012 * sin(it * 0.9) }, "#1F4E79", 0.002)
        texte(RADETZKY_CLARINETTE, 0, 0.55, 0.115, "Respirer avant la reprise", 0.022, "#1F4E79")
        symbole(RADETZKY_CLARINETTE, 0, 0.73, 0.55, "point_orgue")
        symbole(RADETZKY_CLARINETTE, 0, 0.17, 0.645, "mf", 0.035)
        symbole(RADETZKY_CLARINETTE, 0, 0.33, 0.645, "crescendo", 0.05)
        symbole(RADETZKY_CLARINETTE, 0, 0.82, 0.73, "regard", 0.045, "#2E6B3A")
        lien(RADETZKY_CLARINETTE, 0, 0.66, 0.86, 0.2, 0.045, 1, 0.35, "D.S. page 2")
    }

    private fun afficher(partie: String = RADETZKY_CLARINETTE, pdf: String = "partie-essai.pdf", numero: Int = 0, verrouille: Boolean = false) {
        capture.afficher {
            CompositionLocalProvider(LocalConteneur provides conteneur, LocalFabriqueSaisie provides { SaisieFactice() }) {
                Box(Modifier.fillMaxSize()) {
                    // « ‹ » et « › » comme dans le vrai lecteur, à la première page d'une partie de trois.
                    LecteurEssai(partie, pdf, numero, verrouille = verrouille, pages = TournePages(numero > 0, true) {}, pageVue = { page = it })
                }
            }
        }
        capture.compose.waitUntil(5_000) { page != null }
    }

    /** Attend que le calque dessine `n` annotations (les lectures Room passent par un autre fil). */
    private fun attendreNombre(n: Int) {
        capture.compose.waitUntil(8_000) {
            runCatching { capture.compose.onNodeWithTag("calque-annotations").fetchSemanticsNode().config[NombreAnnotations] == n }.getOrDefault(false)
        }
        capture.compose.waitForIdle()
    }

    /**
     * La barre attend le compte lu dans la base (et l'autre compte de la maison) pour s'afficher en une
     * fois (§12.9) : on l'attend avant de photographier, sinon la capture peut la manquer.
     */
    private fun attendreBarre() {
        capture.compose.waitUntil(8_000) { capture.compose.onAllNodesWithTag("barre-annotations").fetchSemanticsNodes().isNotEmpty() }
        capture.compose.waitForIdle()
    }

    private fun profilApplique() = attendre { conteneur.reglagesActuels.value.profilEcran == profil.profil }

    @Test
    fun outils() {
        profilApplique()
        pageAnnotee()
        service.choisirOutil(Outil.STYLO)
        afficher()
        attendreNombre(11)
        attendreBarre()
        capture.photographier("annotations-outils")
    }

    /** La barre cache déjà un quart de la page de la liseuse : tourner la page depuis les outils n'en prend pas plus. */
    @Test
    fun `les boutons de page n'agrandissent pas la barre`() {
        profilApplique()
        afficher()
        fun styletSeulement(oui: Boolean) {
            val voulu = runBlocking { conteneur.reglages.modifier { it.copy(styletSeulement = oui) } }
            attendre { conteneur.reglagesActuels.value == voulu }
            capture.compose.waitForIdle()
        }
        fun hauteur() = capture.compose.onNodeWithTag("barre-annotations").fetchSemanticsNode().boundsInRoot.height
        for (outil in listOf(Outil.STYLO, Outil.SURLIGNEUR, Outil.TEXTE, Outil.SYMBOLE)) {
            service.choisirOutil(outil)
            attendreBarre()
            styletSeulement(false)
            capture.compose.onNodeWithTag("page-precedente").assertIsNotEnabled()
            capture.compose.onNodeWithTag("page-suivante").assertIsDisplayed()
            val avec = hauteur()
            styletSeulement(true)
            capture.compose.onNodeWithTag("page-suivante").assertDoesNotExist()
            assertEquals("$outil", hauteur(), avec)
        }
    }

    @Test
    fun lecture() {
        profilApplique()
        pageAnnotee()
        afficher()
        attendreNombre(11)
        capture.photographier("annotations-lecture")
    }

    @Test
    fun symboles() {
        profilApplique()
        val partie = uuid("partie:symboles")
        Symboles.LIBELLES.forEachIndexed { i, (nom, libelle) ->
            val x = 0.14 + (i % 5) * 0.18
            val y = 0.34 + (i / 5) * 0.12
            symbole(partie, 0, x, y, nom, 0.05)
            texte(partie, 0, x - 0.08, y + 0.035, libelle, 0.019)
        }
        afficher(partie, "reperes.pdf", 0)
        attendreNombre(50)
        capture.photographier("annotations-symboles")
    }

    @Test
    fun paletteSymboles() {
        profilApplique()
        pageAnnotee()
        // La barre placée en bas par la personne (bouton « Barre en bas »).
        runBlocking { conteneur.reglages.ecrireModule(ServiceAnnotations.CLE_BARRE, "bas") }
        service.choisirOutil(Outil.SYMBOLE)
        service.modifierChoix { it.copy(symbole = "point_orgue") }
        afficher()
        attendreNombre(11)
        attendreBarre()
        capture.compose.waitUntil(5_000) {
            capture.compose.onNodeWithTag("barre-annotations").fetchSemanticsNode().boundsInRoot.top > 100f
        }
        capture.photographier("annotations-palette-symboles")
    }

    @Test
    fun autreCompte() {
        profilApplique()
        pageAnnotee()
        fun recue(cle: String, type: String, dessin: JsonObject) =
            EssaiAnnotations.annotationRecue(conteneur, cle, SACHA, RADETZKY_CLARINETTE, 0, type, dessin)
        recue(
            "sacha-surligneur-c", "surligneur",
            buildJsonObject {
                put("points", buildJsonArray { for (x in listOf(0.13, 0.5, 0.88)) add(buildJsonArray { add(x); add(0.765); add(1.0) }) })
                put("couleur", if (eink) "#555555" else "#6FB4E8"); put("epaisseur", 0.025); put("opacite", 0.35)
            },
        )
        recue("sacha-texte-c", "texte", buildJsonObject { put("x", 0.14); put("y", 0.79); put("texte", "Sacha : on garde le tempo"); put("taille", 0.022); put("couleur", "#000000") })
        recue("sacha-symbole-c", "symbole", buildJsonObject { put("x", 0.5); put("y", 0.71); put("symbole", "accent"); put("taille", 0.04); put("couleur", "#000000") })
        runBlocking { conteneur.reglages.modifier { it.copy(annotationsAutreCompte = true) } }
        attendre { conteneur.reglagesActuels.value.annotationsAutreCompte }
        service.choisirOutil(Outil.SURLIGNEUR)
        afficher()
        attendreNombre(14)
        attendreBarre()
        capture.photographier("annotations-autre-compte")
    }

    @Test
    fun selection() {
        profilApplique()
        pageAnnotee()
        service.choisirOutil(Outil.SELECTION)
        afficher()
        attendreNombre(11)
        attendreBarre()
        val p = page!!
        fun e(u: Double, v: Double) = p.versEcran(Point(u, v)).let { PointF(it.x.toFloat(), it.y.toFloat()) }
        val lasso = listOf(e(0.1, 0.6), e(0.5, 0.6), e(0.5, 0.7), e(0.1, 0.7), e(0.1, 0.6))
        val n = runBlocking { service.selectionnerLasso(p, lasso) }
        assertEquals("mf et crescendo sélectionnés", 2, n)
        capture.compose.waitForIdle()
        capture.photographier("annotations-selection")
    }

    @Test
    fun texte() {
        profilApplique()
        pageAnnotee()
        service.choisirOutil(Outil.TEXTE)
        afficher()
        attendreNombre(11)
        attendreBarre()
        val p = page!!
        // Un texte en haut de la page : la barre passe en bas pour ne pas cacher l'endroit visé.
        val a = p.versEcran(Point(0.3, 0.2))
        val toutes = runBlocking { conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first() }
        service.demanderTexte(p, a.x.toFloat(), a.y.toFloat(), toutes, DonneesEssai.CAMILLE)
        capture.compose.waitForIdle()
        capture.compose.onNodeWithTag("formulaire-texte").assertExists()
        capture.photographier("annotations-texte")
    }

    @Test
    fun lien() {
        profilApplique()
        pageAnnotee()
        service.choisirOutil(Outil.LIEN)
        afficher()
        attendreNombre(11)
        attendreBarre()
        val p = page!!
        val a = p.versEcran(Point(0.12, 0.88))
        val b = p.versEcran(Point(0.4, 0.93))
        runBlocking { service.demanderLien(p, RectF(a.x.toFloat(), a.y.toFloat(), b.x.toFloat(), b.y.toFloat())) }
        capture.compose.waitForIdle()
        capture.compose.onNodeWithTag("formulaire-lien").assertExists()
        capture.photographier("annotations-lien")
    }

    @Test
    fun reprise() {
        profilApplique()
        // Une nouvelle version de la partie remplace l'ancienne, annotée (§12.11).
        val nouvelle = uuid("partie:radetzky:clarinette-1:v2")
        val ancienne = conteneur.depot.ligne(RADETZKY_CLARINETTE)!!
        conteneur.depot.ecrire(ancienne.copy(uuid = nouvelle, donnees = JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonNull))))
        conteneur.depot.ecrire(ancienne.copy(donnees = JsonObject(ancienne.donnees + ("remplacee_par" to JsonPrimitive(nouvelle)))))
        afficher(nouvelle)
        capture.compose.waitUntil(8_000) { runCatching { capture.compose.onNodeWithTag("reprise").fetchSemanticsNode() }.isSuccess }
        attendreNombre(0)
        capture.photographier("annotations-reprise")
    }

    @Test
    fun verrouille() {
        profilApplique()
        pageAnnotee()
        service.choisirOutil(Outil.STYLO)
        afficher(verrouille = true)
        attendreNombre(11)
        // Laisser à une barre le temps de lire le compte (elle ne s'affiche qu'ensuite) : toujours aucune.
        Thread.sleep(200)
        capture.compose.mainClock.advanceTimeBy(500)
        capture.compose.waitForIdle()
        capture.compose.onNodeWithTag("barre-annotations").assertDoesNotExist()
        capture.compose.onNodeWithTag("annoter").assertDoesNotExist()
        capture.photographier("annotations-verrouille")
    }

    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }
}
