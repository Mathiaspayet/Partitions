package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotDisplayed
import androidx.compose.ui.test.assertIsNotFocused
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.OuverturePartie
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.degager
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.ui.bibliotheque.EssaiBibliotheque.partieSax
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import java.util.TimeZone
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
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

/** L'accueil (§12.11), affiché en vrai : à la une, reprendre, mes formations, setlists à venir, reçues. */
abstract class EssaiAccueil(val regle: RegleCapture) {
    protected val compose get() = regle.compose
    protected lateinit var essai: ConteneurEssai
    protected val conteneur get() = essai.conteneur
    protected val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()
    private val fuseau = TimeZone.getDefault()

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer(regle.profil.profil)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    /** Les données d'essai ; `recentes` : ce qui a été ouvert, du plus ancien au plus récent, sinon celles des données d'essai. */
    protected fun remplir(vararg recentes: String) {
        DonneesEssai.remplir(conteneur)
        EssaiBibliotheque.saxophones(conteneur)
        EssaiBibliotheque.miniatures(conteneur)
        recentes.forEachIndexed { i, partie -> conteneur.base.ouvertures().ecrire(OuverturePartie(partie, "2026-12-21T18:%02d:00Z".format(i))) }
    }

    protected fun retirer(vararg uuids: String) = uuids.forEach { conteneur.depot.ecrire(conteneur.depot.ligne(it)!!.copy(supprime = true)) }

    protected fun sansSetlist() = retirer(CONCERT_DU_JOUR, uuid("setlist:repetition-jeudi"), uuid("setlist:fete-musique"), uuid("setlist:printemps"))

    protected fun afficher(contenu: @Composable () -> Unit = { EcranBibliotheque(navigateur) }) {
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides conteneur) { contenu() } } }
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

    protected fun cadre(tag: String) = compose.onNodeWithTag(tag, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot

    /** Rien hors de portée du doigt, aucun mot coupé ; puis la photo. */
    protected fun controler(nom: String) {
        // Les miniatures sont lues à côté de l'écran : la photo les attend.
        Thread.sleep(200)
        compose.waitForIdle()
        assertEquals(nom, emptyList<String>(), compose.defautsDeToucher())
        assertEquals("$nom : mots coupés", emptyList<String>(), compose.motsCoupes())
        regle.photographier(nom)
    }
}

/** Ce que l'accueil montre selon ce qu'il y a sur la tablette, au téléphone, sur tablette et sur liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AccueilTest(profil: ProfilsCapture) : EssaiAccueil(RegleCapture(profil)) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres(): List<Array<Any>> = listOf(ProfilsCapture.TELEPHONE, ProfilsCapture.TABLETTE, ProfilsCapture.LISEUSE).map { arrayOf(it) }
    }

    @get:Rule val regleDuTest = regle

    private val telephone get() = regle.profil == ProfilsCapture.TELEPHONE
    private val tablette get() = regle.profil == ProfilsCapture.TABLETTE
    private val liseuse get() = regle.profil == ProfilsCapture.LISEUSE

    @Test
    fun `a la une - la prochaine setlist, ses pages numerotees, et la carte y mene`() {
        remplir()
        afficher()
        attendre("l'état de la setlist") { existe("etat-setlist") }
        assertTrue(ecrit("Prête hors ligne"))
        assertTrue("la date, sans titre « Bibliothèque »", ecrit("Lundi 21 décembre") && !ecrit("Bibliothèque"))
        for (texte in listOf("Ce soir, 20 h 30", "Concert de Noël", "Harmonie de démonstration · Salle des fêtes")) assertTrue(texte, ecrit(texte))
        // Les morceaux seulement, dans l'ordre : « Entracte » n'est pas une page.
        assertTrue(ecrit("Marche de Radetzky") && ecrit("Le Beau Danube bleu") && !ecrit("Entracte"))
        assertFalse("elle n'est pas répétée dans « Setlists à venir »", existe("setlist:$CONCERT_DU_JOUR"))
        // Le NAS n'a pas encore fait sa miniature : un dessin le dit, pas une page vide (au téléphone, elle est plus loin dans la rangée).
        if (!telephone) assertTrue(compose.onAllNodesWithContentDescription("Reçue, pas encore rangée", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty())
        compose.onNodeWithTag("carte-du-jour").performClick()
        assertEquals(RouteSetlist(CONCERT_DU_JOUR), navigateur.routes.last())
        compose.onNodeWithText("Jouer la setlist").performClick()
        assertEquals(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e1"), navigateur.routes.last())
    }

    @Test
    fun `la carte de la prochaine setlist arrive entiere, et ne redevient jamais vide`() {
        remplir()
        val source = SourceBibliotheque(conteneur)
        val pages = runBlocking { source.parties().first() }.let { p -> listOf(p.getValue(RADETZKY_CLARINETTE).sha256) }
        var ouverture by mutableIntStateOf(0)
        compose.mainClock.autoAdvance = false
        afficher { key(ouverture) { EcranBibliotheque(navigateur) } }
        jusqua("la carte") { existe("carte-du-jour") }
        assertTrue("ses pages sont lues avant qu'elle se montre", pages.all { CacheMiniatures.dejaLue(conteneur.dossiers, it, 1) != null })
        // L'état ne se relit pas à vide quand la setlist change de contenu, puis quand une autre prend sa place…
        val concert = conteneur.depot.ligne(CONCERT_DU_JOUR)!!
        conteneur.depot.ecrire(concert.copy(donnees = JsonObject(concert.donnees + ("titre" to JsonPrimitive("Concert de Noël, salle Pleyel")))))
        jusqua("le nouveau titre") { ecrit("salle Pleyel") }
        retirer(CONCERT_DU_JOUR)
        jusqua("la setlist suivante") { existe("carte-du-jour") && ecrit("Répétition du jeudi") && !ecrit("Concert de Noël") }
        // … ni quand on revient à l'accueil : l'écran, reconstruit, repart de zéro.
        ouverture++
        compose.mainClock.advanceTimeByFrame()
        jusqua("la carte, au retour") { existe("carte-du-jour") }
        compose.mainClock.autoAdvance = true
    }

    /** Avance image par image jusqu'à `fini` ; sur chacune, la carte à la une, si elle est là, est entière : état lu, bouton allumé. */
    private fun jusqua(quoi: String, fini: () -> Boolean) {
        val fin = System.currentTimeMillis() + 10_000
        val carte = hasAnyAncestor(hasTestTag("carte-du-jour"))
        var image = 0
        var encore = 20 // Encore quelques images après : c'est là que la carte se vidait.
        while (encore > 0) {
            if (existe("carte-du-jour")) {
                assertTrue("$quoi, image $image : l'état est lu", compose.onAllNodes(hasTestTag("etat-setlist") and carte, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty())
                compose.onNodeWithText("Jouer la setlist").assertIsEnabled()
            }
            if (fini()) encore--
            assertTrue("$quoi : jamais vu, après $image images", System.currentTimeMillis() < fin)
            compose.mainClock.advanceTimeByFrame()
            Thread.sleep(5)
            image++
        }
    }

    @Test
    fun `un etat qui ne vient jamais ne bloque pas l'accueil`() {
        var pret = false
        var vu = 0L
        val debut = System.currentTimeMillis()
        afficher {
            // Le calcul de l'état n'a pas répondu (null), et ne répondra pas.
            if (premierAffichagePret(lue = true) { null } && !pret) {
                pret = true
                vu = System.currentTimeMillis()
            }
        }
        assertFalse("il attend d'abord", pret)
        attendre("l'écran, sans l'état") { pret }
        assertTrue("il a attendu ${vu - debut} ms", vu - debut >= if (liseuse) 3_000 else 700)
    }

    @Test
    fun `sans setlist - on reprend ou on en etait, sans partie vide`() {
        remplir(uuid("partie:maple-leaf:saxophone-alto"), RADETZKY_CLARINETTE, partieSax("jupiter", "baryton"), partieSax("bolero", "alto-2"), partieSax("bolero", "alto-1"))
        sansSetlist()
        afficher()
        attendre("l'accueil") { existe("accueil") }
        assertTrue(ecrit("Reprendre"))
        assertFalse(existe("carte-du-jour") || ecrit("Setlists à venir") || ecrit("Aucune setlist"))
        // Un morceau n'y est qu'une fois, avec la partie ouverte en dernier et son nom court.
        assertTrue(existe("recente:" + partieSax("bolero", "alto-1")) && !existe("recente:" + partieSax("bolero", "alto-2")))
        assertTrue(ecrit("Alto 1 · Maurice Ravel") && ecrit("Baryton · Gustav Holst"))
        assertEquals("sur un grand écran, les formations sont dans la colonne", !tablette, ecrit("Mes formations"))
        controler("accueil-sans-setlist")
    }

    @Test
    fun `rien d'ouvert, rien de prevu - les formations, ou un mot d'explication`() {
        remplir()
        sansSetlist()
        retirer(*runBlocking { SourceBibliotheque(conteneur).recentes().first() }.map { it.partie.uuid }.toTypedArray())
        conteneur.base.envois().run { tous().forEach { ecrire(it.copy(etat = EtatsEnvoi.RANGEE)) } }
        afficher()
        attendre("la page") { if (tablette) ecrit("Rien à reprendre pour l'instant") else ecrit("Mes formations") }
        assertFalse(ecrit("Reprendre") || ecrit("Setlists à venir"))
        controler("accueil-rien")
    }

    @Test
    fun `mes formations - une carte ouvre la sienne`() {
        if (tablette) return
        remplir()
        afficher()
        attendre("l'accueil") { existe("accueil") }
        if (liseuse) {
            // Rien n'est coupé en bas de l'écran : ce qui n'y tient pas entier est à la page suivante.
            compose.onNodeWithTag("carte:$HARMONIE").assertIsNotDisplayed()
            compose.onNodeWithText("Suivante").performClick()
            attendre("la seconde page") { ecrit("Page 2 sur 2") }
            compose.onNodeWithTag("carte-du-jour").assertIsNotDisplayed()
            controler("accueil-page-2")
            compose.onNodeWithTag("carte:$HARMONIE").performClick()
        } else {
            // Au-dessus de la barre qui flotte : amenée seulement au bas de l'écran, la carte serait dessous.
            compose.degager(hasTestTag("carte:$HARMONIE"))
            compose.onNodeWithTag("carte:$HARMONIE").performClick()
        }
        attendre("l'harmonie") { !existe("accueil") && ecrit("Harmonie de démonstration") }
    }

    @Test
    fun `la loupe ouvre la recherche a la place de la date, rien ne bouge dessous`() {
        remplir()
        afficher()
        attendre("l'accueil") { existe("carte-du-jour") }
        val avant = cadre("carte-du-jour").top
        if (!telephone) {
            assertTrue("la place ne manque pas : le champ est là", existe("recherche") && !existe("chercher"))
            return
        }
        compose.onNodeWithTag("chercher").performClick()
        compose.onNodeWithTag("recherche").assertIsFocused()
        assertEquals(avant, cadre("carte-du-jour").top)
        compose.onNodeWithTag("recherche").performTextInput("bolero")
        attendre("les résultats") { existe("resultats") && ecrit("Boléro") }
        compose.onNodeWithContentDescription("Fermer la recherche").performClick()
        attendre("l'accueil") { existe("carte-du-jour") && !existe("recherche") }
        assertTrue(ecrit("Lundi 21 décembre"))
    }

    @Test
    fun `au retour d'un morceau trouve, le clavier ne remonte pas sur les autres resultats`() {
        if (!telephone) return
        remplir()
        // Comme la navigation de l'appli : l'écran quitté est retiré, ses états sauvegardés, puis refait au retour.
        var ailleurs by mutableStateOf(false)
        afficher {
            val ecrans = rememberSaveableStateHolder()
            if (!ailleurs) ecrans.SaveableStateProvider("bibliothèque") { EcranBibliotheque(navigateur) }
        }
        attendre("l'accueil") { existe("carte-du-jour") }
        compose.onNodeWithTag("chercher").performClick()
        compose.onNodeWithTag("recherche").assertIsFocused()
        compose.onNodeWithTag("recherche").performTextInput("bolero")
        attendre("les résultats") { existe("resultats") && ecrit("Boléro") }
        ailleurs = true
        attendre("l'écran suivant") { !existe("resultats") }
        ailleurs = false
        attendre("les résultats, au retour") { existe("resultats") && ecrit("Boléro") }
        compose.onNodeWithTag("recherche").assertIsNotFocused()
        // Refermée puis rouverte, elle attend de nouveau qu'on écrive.
        compose.onNodeWithContentDescription("Fermer la recherche").performClick()
        compose.onNodeWithTag("chercher").performClick()
        compose.onNodeWithTag("recherche").assertIsFocused()
    }

    @Test
    fun `faire defiler ne redessine pas toute la page - les miniatures attendues ne sont lues qu'a l'ouverture`() {
        var rang by mutableIntStateOf(0)
        var lectures = 0
        var dessins = 0
        afficher {
            miniaturesPretes(100.dp) {
                lectures++
                listOf("page-$rang")
            }
            SideEffect { dessins++ }
        }
        attendre("la page est prête") { lectures == 1 }
        compose.waitUntil(5_000) { dessins >= 2 } // Le second : la page se montre, ses miniatures lues.
        val avant = dessins
        for (i in 1..3) {
            rang = i
            compose.waitForIdle()
        }
        assertEquals("aucune lecture de plus", 1, lectures)
        assertEquals("rien n'est redessiné", avant, dessins)
    }

    @Test
    fun `Plus porte une pastille quand quelque chose attend, jamais en scene`() {
        remplir()
        afficher()
        attendre("une partition reçue attend") { existe("attente") }
        assertEquals("TalkBack le dit avec l'entrée", listOf("quelque chose vous attend"), compose.onNodeWithTag("rubrique:plus").fetchSemanticsNode().config[SemanticsProperties.ContentDescription])
        val plus = cadre("rubrique:plus")
        runBlocking { conteneur.etatScene.entrer() }
        attendre("la scène") { !existe("attente") }
        runBlocking { conteneur.etatScene.sortir() }
        attendre("fin de la scène") { existe("attente") }
        assertEquals("la barre ne bouge pas", plus, cadre("rubrique:plus"))
    }
}

/** L'accueil complet, photographié : de jour, la nuit, une tablette debout, un texte agrandi, un petit téléphone. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesAccueilTest(private val nom: String, profil: ProfilsCapture, police: Float, qualificatifs: String?) : EssaiAccueil(RegleCapture(profil, police, qualificatifs ?: profil.qualificatifs)) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} {1}")
        fun parametres(): List<Array<Any?>> = listOf(
            arrayOf("accueil", ProfilsCapture.TELEPHONE, 1f, null),
            arrayOf("accueil-police", ProfilsCapture.TELEPHONE, 1.3f, null),
            arrayOf("accueil-320", ProfilsCapture.TELEPHONE, 1f, "w320dp-h640dp-port-hdpi"),
            arrayOf("accueil", ProfilsCapture.TELEPHONE_COUCHE, 1f, null),
            arrayOf("accueil", ProfilsCapture.TABLETTE, 1f, null),
            arrayOf("accueil-portrait", ProfilsCapture.TABLETTE, 1f, "w800dp-h1280dp-port-mdpi"),
            arrayOf("accueil", ProfilsCapture.LISEUSE, 1f, null),
        )
    }

    @get:Rule val regleDuTest = regle

    @Test
    fun `accueil complet, de jour puis de nuit`() {
        remplir(
            uuid("partie:maple-leaf:saxophone-alto"), partieSax("gayaneh", "alto-1"), partieSax("espana", "alto-1"), RADETZKY_CLARINETTE,
            partieSax("jupiter", "baryton"), partieSax("bolero", "alto-1"),
        )
        afficher()
        attendre("l'état de la setlist") { existe("etat-setlist") }
        controler(nom)
        if (nom == "accueil" && regle.profil in setOf(ProfilsCapture.TELEPHONE, ProfilsCapture.TABLETTE)) {
            regle.sombre = true
            controler("accueil-nuit")
        }
    }
}
