package fr.partitions.lecteur.ui.bibliotheque

import android.content.res.Configuration
import android.content.res.Resources
import androidx.activity.OnBackPressedDispatcher
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.essai.PLACE_LIBRE_ESSAI
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.degager
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.ui.etat.LocalPlaceDesMessages
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.reglages.LocalPlaceLibre
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.lecteur.ui.reglages.ValeurRubrique
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.LigneLocale
import java.time.Instant
import java.time.ZoneId
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/** Tout ce qu'il faut pour essayer la coquille de l'appli : la bibliothèque de démonstration de Camille. */
abstract class EssaiCoquille(val regle: RegleCapture) {
    protected val compose get() = regle.compose
    protected lateinit var essai: ConteneurEssai
    protected val conteneur get() = essai.conteneur
    protected val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val fuseau = java.util.TimeZone.getDefault()

    private lateinit var retourSysteme: OnBackPressedDispatcher

    /** Change : l'écran est refait à neuf, comme au lancement de l'appli. */
    protected var lancement by mutableIntStateOf(0)

    /** Change : la largeur de l'écran en dp, comme une tablette qu'on tourne. */
    protected var largeur by mutableStateOf<Int?>(null)

    /** Une formation visible sur la tablette, où Camille ne joue pas : son nom la mettrait en tête. */
    protected fun autreFormation() {
        val formation = buildJsonObject { put("nom", "Atelier du samedi"); put("type", "autre"); put("couleur", "#F2C14E"); put("archive", false) }
        conteneur.depot.ecrire(LigneLocale(TypesObjet.ENSEMBLE, DonneesEssai.uuid("ensemble:atelier"), formation, revisionBase = 9000, donneesBase = formation))
    }

    @Before
    fun preparer() {
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(regle.profil.profil)
        DonneesEssai.remplir(conteneur)
    }

    @After
    fun fermer() {
        compose.mainClock.autoAdvance = true
        montage.demonter(compose)
        essai.fermer()
        java.util.TimeZone.setDefault(fuseau)
    }

    /** `cycle` : la vie de l'écran, s'il faut l'éteindre et le rallumer. */
    protected fun afficher(cycle: LifecycleOwner? = null) = regle.afficher {
        montage.Contenu {
            retourSysteme = LocalOnBackPressedDispatcherOwner.current!!.onBackPressedDispatcher
            val place = remember { mutableStateOf(0.dp) }
            CompositionLocalProvider(
                LocalConteneur provides conteneur, LocalPlaceDesMessages provides place, LocalPlaceLibre provides PLACE_LIBRE_ESSAI,
                LocalLifecycleOwner provides (cycle ?: LocalLifecycleOwner.current),
            ) {
                val configuration = LocalConfiguration.current
                val tournee = remember(configuration, largeur) { largeur?.let { l -> Configuration(configuration).apply { screenWidthDp = l } } ?: configuration }
                CompositionLocalProvider(LocalConfiguration provides tournee) {
                    Box(Modifier.fillMaxSize()) {
                        key(lancement) { EcranBibliotheque(navigateur) }
                        MessagesPassagers(Modifier.align(Alignment.BottomCenter))
                    }
                }
            }
        }
    }

    protected fun existe(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    protected fun ecrit(texte: String) = compose.onAllNodesWithText(texte, substring = true, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    protected fun attendre(quoi: String, condition: () -> Boolean) = try {
        compose.waitUntil(10_000) {
            compose.waitForIdle()
            condition()
        }
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        throw AssertionError("Jamais vu : $quoi", e)
    }

    protected fun toucher(tag: String) = compose.onNodeWithTag(tag).performClick()

    /** La page de cette formation, seule à l'écran (son nom est aussi dans la feuille, et sur l'accueil). */
    protected fun page(nom: String) = !existe("feuille-formations") && !existe("accueil") && ecrit(nom)

    protected fun cadre(tag: String) = compose.onNodeWithTag(tag, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot

    protected fun retenue() = runBlocking { conteneur.reglages.fluxModule(CLE_DERNIERE_FORMATION, "").first() }

    /**
     * Chaque ligne de « Plus » mène quelque part. Il n'y a plus de ligne « Réglages » : ses rubriques y sont directement.
     * Sur liseuse, le dernier groupe est à la seconde page ; sur un grand écran, une rubrique s'ouvre à côté de la liste.
     */
    protected fun ouvrirChaqueRubrique() {
        for (rubrique in Rubrique.entries) {
            val ligne = "rangee:${rubrique.name}"
            if (!existe(ligne)) compose.onNodeWithText("Suivante").performClick()
            if (existe("barre-bas")) compose.degager(hasTestTag(ligne)) else compose.onNodeWithTag(ligne).performScrollTo()
            navigateur.routes.clear()
            compose.onNodeWithTag(ligne).performClick()
            if (navigateur.routes.isEmpty()) {
                attendre("${rubrique.titre} à côté de la liste") { existe("rubrique:${rubrique.titre}") }
            } else {
                assertEquals(rubrique.route, navigateur.routes.single())
            }
        }
    }

    protected fun retourAndroid() {
        compose.runOnUiThread { retourSysteme.onBackPressed() }
        compose.waitForIdle()
    }
}

/** Un écran qu'on éteint et qu'on rallume, sans refaire l'activité. */
private class CycleEssai : LifecycleOwner {
    override val lifecycle = LifecycleRegistry.createUnsafe(this).apply { currentState = Lifecycle.State.RESUMED }

    fun etat(etat: Lifecycle.State) {
        lifecycle.currentState = etat
    }
}

/** La barre du bas (moins de 840 dp) : sur un téléphone tenu droit, couché, et sur la liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CoquilleBarreTest(profil: ProfilsCapture) : EssaiCoquille(RegleCapture(profil)) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres(): List<Array<Any>> = listOf(ProfilsCapture.TELEPHONE, ProfilsCapture.TELEPHONE_COUCHE, ProfilsCapture.LISEUSE).map { arrayOf(it) }
    }

    @get:Rule val regleDuTest = regle

    private val couche get() = regle.profil == ProfilsCapture.TELEPHONE_COUCHE

    @Test
    fun `cinq entrees, des la premiere image, et elles ne bougent pas quand la base repond`() {
        compose.mainClock.autoAdvance = false
        afficher()
        val cles = listOf("accueil", "formations", "setlists", "toutes", "plus")
        val places = cles.map { cadre("rubrique:$it") }
        assertFalse("la base n'a pas encore répondu", existe("accueil"))
        compose.mainClock.autoAdvance = true
        attendre("l'accueil") { existe("accueil") }
        assertEquals(places, cles.map { cadre("rubrique:$it") })
        compose.onNodeWithTag("rubrique:accueil").assertIsSelected()
        for (nom in listOf("Accueil", "Formations", "Setlists", "Morceaux", "Plus")) compose.onNodeWithText(nom).assertIsDisplayed()
    }

    @Test
    fun `Formations ouvre la derniere ouverte, un second toucher ouvre le choix, et elle est retenue au lancement suivant`() {
        afficher()
        attendre("l'accueil") { existe("accueil") }
        toucher("rubrique:formations")
        attendre("la première de mes formations") { page("Big band du jeudi") }
        assertFalse("un seul toucher n'ouvre pas le choix", existe("feuille-formations"))
        assertFalse("ni « Bibliothèque » en haut de la page d'une formation", ecrit("Bibliothèque"))
        compose.onNodeWithTag("rubrique:formations").assertIsSelected()

        toucher("rubrique:formations")
        attendre("le choix d'une formation") { existe("feuille-formations") }
        compose.onNodeWithText("Choisir une formation").assertIsDisplayed()
        compose.onNodeWithTag("rubrique:formation:$BIG_BAND").assertIsSelected()
        if (!couche) {
            // La feuille s'ouvre sans attendre la page derrière : la capture, elle, l'attend.
            attendre("les morceaux derrière la feuille") { ecrit("The Entertainer") }
            regle.photographier("coquille-formations")
        }
        toucher("rubrique:formation:$HARMONIE")
        attendre("l'harmonie, et la feuille se referme") { page("Harmonie de démonstration") }

        toucher("rubrique:accueil")
        attendre("l'accueil") { existe("accueil") }
        toucher("rubrique:formations")
        attendre("l'harmonie, dernière ouverte") { page("Harmonie de démonstration") }
        attendre("l'harmonie retenue sur l'appareil") { retenue() == HARMONIE }

        lancement++
        attendre("l'accueil, au lancement suivant") { existe("accueil") }
        toucher("rubrique:formations")
        attendre("l'harmonie, au lancement suivant") { page("Harmonie de démonstration") }
    }

    @Test
    fun `le choix d'une formation - les miennes d'abord, leur nombre de morceaux, et trois facons d'en sortir`() {
        autreFormation()
        afficher()
        compose.ouvrirRubrique(Rubriques.formation(HARMONIE))
        attendre("la feuille refermée") { !existe("feuille-formations") }
        val formations = runBlocking { SourceBibliotheque(conteneur).formations().first() }
        assertTrue("les données d'essai ont une formation où Camille ne joue pas", formations.any { !it.mienne } && formations.count { it.mienne } > 1)
        toucher("rubrique:formations")
        attendre("la feuille") { existe("feuille-formations") }
        val hauts = formations.map { compose.onNodeWithTag("rubrique:formation:${it.formation.uuid}").fetchSemanticsNode().positionInRoot.y }
        assertEquals("les miennes d'abord", hauts.sorted(), hauts)
        assertTrue(ecrit("Autres formations"))
        val nombre = formations.first { it.formation.uuid == HARMONIE }.nbEnCours
        assertTrue("« $nombre morceaux » pour TalkBack", compose.onAllNodesWithContentDescription("$nombre morceaux", substring = true, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty())
        assertEquals("TalkBack ne lit plus ce qui est derrière", 0, compose.onAllNodesWithTag("rubrique:accueil").fetchSemanticsNodes().size)
        assertEquals(emptyList<String>(), compose.motsCoupes())

        retourAndroid()
        attendre("« Retour » referme la feuille") { !existe("feuille-formations") }
        assertTrue("la formation est toujours là", page("Harmonie de démonstration"))
        toucher("rubrique:formations")
        attendre("la feuille") { existe("feuille-formations") }
        compose.onNodeWithTag("voile-formations").performTouchInput { down(androidx.compose.ui.geometry.Offset(width / 2f, 8f)); up() }
        attendre("toucher à côté referme la feuille") { !existe("feuille-formations") }
    }

    @Test
    fun `Morceaux - tous, puis ses filtres`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.TOUTES)
        attendre("tous les morceaux") { existe("toutes") }
        compose.onNodeWithTag("filtre:toutes").assertIsSelected()
        val total = runBlocking { conteneur.bibliotheque.oeuvres().first() }.size
        assertTrue(ecrit("$total morceaux"))
        toucher("filtre:favoris")
        attendre("les favoris") { existe("favoris") && existe("oeuvre:$RADETZKY") }
        toucher("filtre:recents")
        attendre("les partitions ouvertes récemment") { existe("recente:${DonneesEssai.RADETZKY_CLARINETTE}") }
        toucher("filtre:recues")
        attendre("les partitions reçues") { existe("recue:${DonneesEssai.RECUE}") }
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        compose.onNodeWithText("Gérer les partitions reçues").performClick()
        assertEquals(RouteRecues, navigateur.routes.last())
        compose.onNodeWithTag("rubrique:toutes").assertIsSelected()
        toucher("rubrique:toutes")
        attendre("un second toucher enlève le filtre") { existe("toutes") }
    }

    @Test
    fun `Plus - tous les reglages en cartes, chacun avec sa valeur, et chaque ligne ouvre sa page`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.PLUS)
        attendre("la page Plus") { existe("page-plus") }
        attendre("l'état de la synchronisation et les reçues à ranger") { ecrit("À jour, ") && ecrit("1 à ranger") }
        if (!couche) regle.photographier("coquille-plus")
        if (regle.profil == ProfilsCapture.TELEPHONE) {
            regle.sombre = true
            regle.photographier("coquille-plus-nuit")
            regle.sombre = false
        }
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        ouvrirChaqueRubrique()
    }

    @Test
    fun `Setlists est une page - la barre reste, sans bouton de retour ni second repere de scene`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficher()
        compose.ouvrirRubrique(Rubriques.SETLISTS)
        attendre("les setlists") { existe("setlist:$CONCERT_DU_JOUR") }
        assertTrue("la barre reste", existe("rubrique:accueil"))
        assertTrue("pas de retour vers nulle part", compose.onAllNodesWithContentDescription("Retour").fetchSemanticsNodes().isEmpty())
        assertEquals("un seul repère « Mode scène »", 1, compose.onAllNodesWithTag("repere-scene", useUnmergedTree = true).fetchSemanticsNodes().size)
        toucher("setlist:$CONCERT_DU_JOUR")
        assertEquals(RouteSetlist(CONCERT_DU_JOUR), navigateur.routes.last())
    }

    @Test
    fun `Retour - efface la recherche, puis ramene a l'accueil`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.TOUTES)
        attendre("tous les morceaux") { existe("toutes") }
        compose.onNodeWithTag("recherche", useUnmergedTree = true).performTextInput("joie")
        attendre("les résultats") { existe("resultats") }
        retourAndroid()
        attendre("la liste entière") { existe("toutes") && !existe("resultats") }
        retourAndroid()
        attendre("l'accueil") { existe("accueil") }
        compose.onNodeWithTag("rubrique:accueil").assertIsSelected()
    }

    @Test
    fun `Retour - dans une formation, la feuille d'abord, puis la recherche, puis l'accueil`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.formation(HARMONIE))
        val beau = "morceau:" + DonneesEssai.uuid("oeuvre:danube")
        attendre("ses morceaux") { existe("morceau:$RADETZKY") && existe(beau) }
        compose.onNodeWithTag("recherche", useUnmergedTree = true).performTextInput("radetzky")
        attendre("un seul morceau") { existe("morceau:$RADETZKY") && !existe(beau) }
        toucher("rubrique:formations")
        attendre("la feuille") { existe("feuille-formations") }
        retourAndroid()
        attendre("la feuille refermée") { !existe("feuille-formations") }
        assertFalse("la recherche est restée", existe(beau))
        retourAndroid()
        attendre("tout le répertoire") { existe(beau) }
        assertFalse("toujours dans la formation", existe("accueil"))
        retourAndroid()
        attendre("l'accueil") { existe("accueil") }
        toucher("rubrique:formations")
        attendre("tout le répertoire, au retour") { existe(beau) }
    }

    @Test
    fun `laissee ouverte la veille, l'appli dit le bon jour quand on la rallume, puis au passage de minuit`() {
        val horloge = conteneur.horloges as HorlogesEssai
        horloge.maintenant = Instant.parse("2026-12-20T20:00:00Z")
        val cycle = CycleEssai()
        afficher(cycle)
        attendre("la veille du concert") { ecrit("Dimanche 20 décembre") && ecrit("Demain, 20 h 30") }

        // La tablette s'éteint le soir et se rallume le lendemain, l'appli toujours ouverte.
        compose.runOnUiThread { cycle.etat(Lifecycle.State.CREATED) }
        horloge.maintenant = Instant.parse("2026-12-21T18:00:00Z")
        compose.runOnUiThread { cycle.etat(Lifecycle.State.RESUMED) }
        attendre("le jour du concert") { ecrit("Lundi 21 décembre") && ecrit("Ce soir, 20 h 30") }
        compose.ouvrirRubrique(Rubriques.PLUS)
        attendre("synchronisée aujourd'hui") { ecrit("À jour, 18 h 30") }
    }

    @Test
    fun `restee allumee a minuit, l'appli change de jour`() {
        val horloge = conteneur.horloges as HorlogesEssai
        horloge.maintenant = Instant.parse("2026-12-21T22:59:58Z")
        afficher()
        attendre("le jour du concert") { ecrit("Lundi 21 décembre") && ecrit("Ce soir, 20 h 30") }
        horloge.maintenant = Instant.parse("2026-12-21T23:00:01Z")
        compose.mainClock.advanceTimeBy(4_000)
        attendre("le lendemain, et la setlist suivante") { ecrit("Mardi 22 décembre") && existe("carte-du-jour") && !ecrit("Concert de Noël") }
        compose.ouvrirRubrique(Rubriques.PLUS)
        attendre("plus « À jour » : c'était hier") { ecrit("hier à 18 h 30") }
        assertFalse(ecrit("À jour"))
    }

    @Test
    fun `un message passager s'affiche au-dessus de la barre`() {
        afficher()
        attendre("l'accueil") { existe("accueil") }
        conteneur.gardien.signaler(Signalement("« Radetzky » est archivé."))
        attendre("le message") { existe("message-passager") }
        val message = cadre("message-passager")
        val barre = cadre("barre-bas")
        assertTrue("message $message au-dessus de la barre $barre", message.bottom <= barre.top)
    }

    @Test
    fun `une formation disparue ramene a l'accueil`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.formation(BIG_BAND))
        attendre("le big band") { page("Big band du jeudi") }
        val ligne = conteneur.depot.ligne(BIG_BAND)!!
        conteneur.depot.ecrire(ligne.copy(supprime = true))
        attendre("l'accueil") { existe("accueil") }
        toucher("rubrique:formations")
        attendre("une autre formation") { page("Groupe pop") }
    }
}

/** Petit téléphone et texte agrandi : rien de coupé, rien hors de portée, dans chaque page de la coquille. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CoquillePetitsEcransTest(qualificatifs: String, police: Float) : EssaiCoquille(RegleCapture(ProfilsCapture.TELEPHONE, police, qualificatifs)) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1}")
        fun parametres(): List<Array<Any>> = listOf("w320dp-h640dp-port-xhdpi", "w360dp-h780dp-port-hdpi", "w780dp-h360dp-land-hdpi").flatMap { ecran -> listOf(1f, 1.3f).map { arrayOf<Any>(ecran, it) } }
    }

    @get:Rule val regleDuTest = regle

    @Test
    fun `chaque page tient dans l'ecran, et le nom de chaque entree de la barre est entier`() {
        afficher()
        attendre("l'accueil") { existe("accueil") }
        val pages = listOf(Rubriques.ACCUEIL to "accueil", Rubriques.TOUTES to "toutes", Rubriques.RECUES to "filtre:recues", Rubriques.PLUS to "page-plus")
        for ((rubrique, repere) in pages) {
            compose.ouvrirRubrique(rubrique)
            attendre(rubrique) { existe(repere) }
            controler(rubrique)
        }
        compose.ouvrirRubrique(Rubriques.formation(BIG_BAND))
        toucher("rubrique:formations")
        attendre("la feuille") { existe("feuille-formations") }
        controler("la feuille des formations")
    }

    private fun controler(page: String) {
        assertEquals(page, emptyList<String>(), compose.defautsDeToucher())
        assertEquals("$page : mots coupés", emptyList<String>(), compose.motsCoupes())
        val abreges = compose.onAllNodesWithTag("barre-bas", useUnmergedTree = true).fetchSemanticsNodes().flatMap { it.children }.flatMap { entree ->
            entree.children.filter { n ->
                val mesures = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
                n.config.getOrNull(androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult)?.action?.invoke(mesures)
                mesures.any { it.isLineEllipsized(0) || it.lineCount > 1 }
            }.map { n -> n.config.getOrNull(SemanticsProperties.Text).toString() }
        }
        assertEquals("$page : noms abrégés dans la barre", emptyList<String>(), abreges)
    }
}

/** Le seuil entre la barre et la colonne, et ce que la colonne a de propre. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CoquilleColonneTest(private val seuil: Int) : EssaiCoquille(RegleCapture(ProfilsCapture.TABLETTE, qualificatifs = "w${seuil}dp-h800dp-land-mdpi")) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} dp")
        fun parametres(): List<Array<Any>> = listOf(839, 840, 1280).map { arrayOf(it) }
    }

    @get:Rule val regleDuTest = regle

    @Test
    fun `une barre en bas sous 840 dp, une colonne a partir de 840`() {
        afficher()
        attendre("l'accueil") { existe("accueil") }
        assertEquals(seuil < 840, existe("barre-bas"))
        assertEquals(seuil >= 840, existe("rubriques"))
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        if (seuil < 840) {
            compose.ouvrirRubrique(Rubriques.PLUS)
            attendre("la page Plus") { existe("rangee:LECTURE") }
            assertEquals("les cartes vont d'un bord à l'autre, sans vide à droite", seuil - 24f, compose.onNodeWithTag("rangee:LECTURE").fetchSemanticsNode().boundsInRoot.right, 1f)
            return
        }

        // Les formations sont à un toucher ; pas de feuille.
        compose.ouvrirRubrique(Rubriques.formation(BIG_BAND))
        attendre("le big band") { existe("oeuvre:" + DonneesEssai.uuid("oeuvre:maple-leaf")) }
        compose.onNodeWithTag("rubrique:formation:$BIG_BAND").assertIsSelected()
        assertTrue("rien pour changer de formation dans la page", compose.onAllNodesWithContentDescription("Choisir une formation").fetchSemanticsNodes().isEmpty())
        attendre("le big band retenu") { retenue() == BIG_BAND }

        // Les filtres n'ont pas d'entrée à eux : « Morceaux » reste allumé.
        compose.ouvrirRubrique(Rubriques.RECENTS)
        attendre("les récents") { existe("recente:${DonneesEssai.RADETZKY_CLARINETTE}") }
        compose.onNodeWithTag("rubrique:toutes").assertIsSelected()

        compose.ouvrirRubrique(Rubriques.SETLISTS)
        attendre("les setlists") { existe("setlist:$CONCERT_DU_JOUR") }
        assertTrue("la colonne reste", existe("rubrique:accueil"))
        // La synchronisation, les reçues, les réglages et l'aide sont dans « Plus », comme au téléphone.
        compose.ouvrirRubrique(Rubriques.PLUS)
        attendre("la page Plus") { existe("page-plus") && ecrit("À jour, ") }
        if (seuil == 1280) regle.photographier("coquille-plus")
        ouvrirChaqueRubrique()
    }
}

/** Une tablette qu'on tourne : la largeur passe d'un côté à l'autre du seuil, sans refaire l'activité. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CoquilleRotationTest : EssaiCoquille(RegleCapture(ProfilsCapture.TABLETTE, qualificatifs = "w800dp-h1280dp-port-mdpi")) {
    @get:Rule val regleDuTest = regle

    @Test
    fun `tournee pendant le choix d'une formation - la page se lit, et la feuille ne revient pas toute seule`() {
        afficher()
        compose.ouvrirRubrique(Rubriques.formation(HARMONIE))
        attendre("ses morceaux") { existe("oeuvre:$RADETZKY") }
        toucher("rubrique:formations")
        attendre("la feuille") { existe("feuille-formations") }
        largeur = 1280
        attendre("la colonne, sans la feuille") { existe("rubriques") && !existe("feuille-formations") }
        // L'arbre que lit TalkBack : la page n'y est plus cachée.
        attendre("la page se lit") { existe("oeuvre:$RADETZKY") }
        largeur = 800
        attendre("la barre") { existe("barre-bas") && existe("oeuvre:$RADETZKY") }
        assertFalse("rien ne s'ouvre sans être demandé", existe("feuille-formations"))
    }
}

/** La colonne sur une fenêtre basse (téléphone couché assez large), le texte agrandi, avec plus de formations qu'elle n'en montre. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CoquilleColonneBasseTest : EssaiCoquille(RegleCapture(ProfilsCapture.TABLETTE, 1.3f, "w860dp-h400dp-land-hdpi")) {
    @get:Rule val regleDuTest = regle

    @Test
    fun `« Plus » reste a portee, et tout le reste se rejoint en faisant defiler`() {
        autreFormation()
        afficher()
        attendre("l'accueil") { existe("accueil") }
        compose.onNodeWithTag("rubrique:plus").assertIsDisplayed()
        assertEquals(emptyList<String>(), compose.motsCoupes())
        compose.onNodeWithTag("rubrique:setlists").performScrollTo().assertIsDisplayed()
        toucher("rubrique:setlists")
        attendre("les setlists") { existe("setlist:$CONCERT_DU_JOUR") }
    }
}

/** Les règles sans écran : rubrique montrée, sigle, état de la synchronisation en une ligne. */
@RunWith(AndroidJUnit4::class)
class ReglesCoquilleTest {
    private val res: Resources get() = ApplicationProvider.getApplicationContext<android.app.Application>().resources
    private val zone = ZoneId.of("Europe/Paris")
    private val maintenant = Instant.parse("2026-12-21T18:00:00Z")

    @Test
    fun `rubrique montree - la derniere formation, sinon la premiere, et l'accueil si elle a disparu`() {
        val formations = listOf("a", "b")
        assertEquals("formation:b", rubriqueMontree(Rubriques.FORMATIONS, formations, "b"))
        assertEquals("formation:a", rubriqueMontree(Rubriques.FORMATIONS, formations, ""))
        assertEquals("disparue : la première", "formation:a", rubriqueMontree(Rubriques.FORMATIONS, formations, "c"))
        assertEquals("aucune formation : la page le dit", Rubriques.FORMATIONS, rubriqueMontree(Rubriques.FORMATIONS, emptyList(), "b"))
        assertEquals("pas encore lues", Rubriques.FORMATIONS, rubriqueMontree(Rubriques.FORMATIONS, null, "b"))
        assertEquals("formation:c", rubriqueMontree("formation:c", null, null))
        assertEquals(Rubriques.ACCUEIL, rubriqueMontree("formation:c", formations, "b"))
        assertEquals(Rubriques.RECENTS, rubriqueMontree(Rubriques.RECENTS, formations, "b"))
        assertEquals(
            listOf(Onglet.ACCUEIL, Onglet.FORMATIONS, Onglet.FORMATIONS, Onglet.MORCEAUX, Onglet.MORCEAUX, Onglet.SETLISTS, Onglet.PLUS),
            listOf(Rubriques.ACCUEIL, Rubriques.FORMATIONS, "formation:a", Rubriques.TOUTES, Rubriques.RECUES, Rubriques.SETLISTS, Rubriques.PLUS).map { Onglet.de(it) },
        )
    }

    /** Les mêmes cas que le site (`sigle_formation`) : une formation a le même carré partout. */
    @Test
    fun `sigle d'une formation`() {
        val attendus = mapOf(
            "Harmonie de démonstration" to "HD",
            "Harmonie La Violette" to "HV",
            "L'Écho de l'Étang" to "EE",
            "Big Band du jeudi" to "BB",
            "Orchestre d'harmonie des Trois-Rivières" to "OH",
            "La Fanfare d'essai" to "FE",
            "4 saisons" to "4S",
            "Quintette" to "QU",
            "Les Uns" to "UN",
            "La" to "LA",
            "De l'" to "DL",
            "  " to "",
            "♫" to "",
        )
        assertEquals(attendus, attendus.mapValues { sigleFormation(it.key) })
    }

    private fun resume(etat: EtatSynchro, jeton: Boolean = true, nas: Boolean = false, scene: Boolean = false, dernier: ResultatSynchro? = null, rejets: Int = 0, annotations: Int = 0) =
        resumeSynchro(res, SituationSynchro(etat, jeton, dernier, rejetsNonVus = rejets, annotationsAnciennes = annotations), nas, scene, maintenant, zone)

    @Test
    fun `etat de la synchronisation - A jour seulement si elle a reussi aujourd'hui`() {
        val aujourdHui = EtatSynchro(utilisateur = "camille", derniereSynchro = "2026-12-21T16:30:00Z")
        val hier = aujourdHui.copy(derniereSynchro = "2026-12-20T18:11:00Z")
        // « À jour » veut déjà dire aujourd'hui : l'heure suffit.
        assertEquals(ValeurRubrique("À jour, 17 h 30"), resume(aujourdHui))
        assertEquals(ValeurRubrique("À jour, 17 h 30"), resume(aujourdHui, dernier = ResultatSynchro(IssueSynchro.TERMINEE, maintenant)))
        assertEquals(ValeurRubrique("Synchronisée hier à 19 h 11"), resume(hier))
        assertEquals(ValeurRubrique("NAS éteint ou hors de portée"), resume(hier, nas = true))
        assertEquals(ValeurRubrique("Pas encore synchronisée"), resume(EtatSynchro(utilisateur = "camille")))
        assertEquals(ValeurRubrique("Tablette pas encore reliée au NAS"), resume(EtatSynchro(), jeton = false))
        assertEquals(ValeurRubrique("À relier de nouveau au NAS", attention = true), resume(hier.copy(jetonRefuse = true)))
        assertEquals("À relier de nouveau au NAS", resume(hier, jeton = false).texte)
        assertEquals("Attend la mise à jour de l'appli", resume(hier.copy(majRequise = true)).texte)
        assertEquals("Attend votre réponse", resume(aujourdHui.copy(gardeFou = true)).texte)
        assertEquals("2 modifications refusées par le NAS", resume(aujourdHui, rejets = 2).texte)
        assertEquals("1 annotation pas encore envoyée", resume(aujourdHui, annotations = 1, nas = true).texte)
        assertEquals("En pause pendant le mode scène", resume(hier.copy(jetonRefuse = true), scene = true).texte)
        assertEquals("En pause pendant le mode scène", resumeSynchro(res, null, false, true, maintenant, zone).texte)
    }
}
