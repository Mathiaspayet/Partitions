package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isOn
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_TROMPETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.oeuvre.EcranOeuvre
import fr.partitions.lecteur.ui.setlists.EcranEditionSetlist
import fr.partitions.lecteur.ui.setlists.EcranSetlist
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.TimeZone

/**
 * Ce que la personne fait sur les écrans (tablette classique) : naviguer, chercher, favoris, choix de
 * partie, « Tout télécharger », mode scène, créer et réordonner une setlist (glisser).
 */
@RunWith(AndroidJUnit4::class)
class InteractionsBibliothequeTest {
    @get:Rule
    val regle = RegleCapture(ProfilsCapture.TABLETTE)

    private val compose get() = regle.compose
    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur
    private val navigateur = NavigateurEnregistreur()
    private val fuseau = TimeZone.getDefault()
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        TimeZone.setDefault(TimeZone.getTimeZone("Europe/Paris"))
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(conteneur)
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
        TimeZone.setDefault(fuseau)
    }

    private fun afficher(contenu: @Composable () -> Unit) =
        regle.afficher { montage.Contenu { CompositionLocalProvider(LocalConteneur provides conteneur) { contenu() } } }

    private fun attendre(condition: () -> Boolean) = compose.waitUntil(10_000) {
        compose.waitForIdle()
        condition()
    }

    private fun attendreTag(tag: String) = attendre { compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }

    private fun attendreTexte(texte: String) = attendre { compose.onAllNodesWithText(texte, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun tag(tag: String): SemanticsNodeInteraction = compose.onNodeWithTag(tag, useUnmergedTree = true)

    private fun absent(texte: String) = compose.onAllNodesWithText(texte, substring = true).fetchSemanticsNodes().isEmpty()

    @Test
    fun `accueil - jouer la setlist du jour, ouvrir une partition recente, aller a l'aide`() {
        afficher { EcranBibliotheque(navigateur) }
        attendreTexte("Prête hors ligne")
        compose.onNodeWithText("Jouer la setlist").performClick()
        assertEquals(RouteLecture(setlist = CONCERT_DU_JOUR, element = "e1"), navigateur.routes.last())
        tag("recente:$RADETZKY_CLARINETTE").performClick()
        assertEquals(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur.routes.last())
        compose.ouvrirRubrique(Rubriques.PLUS)
        // « Plus » est la page des réglages : elle n'a plus de ligne « Réglages ».
        attendreTag("rangee:AIDE")
        tag("rangee:AIDE").performScrollTo().performClick()
        assertEquals(RouteAide, navigateur.routes.last())
    }

    @Test
    fun `recherche instantanee sans accents`() {
        afficher { EcranBibliotheque(navigateur) }
        attendreTag("carte-du-jour")
        tag("recherche").performTextInput("jesus")
        attendreTexte("Jésus que ma joie demeure")
        assertTrue(absent("Marche de Radetzky"))
        compose.onNodeWithText("1 résultat").assertIsDisplayed()
    }

    @Test
    fun `ouvrir une oeuvre - ma partie si elle est la, sinon sa fiche`() {
        afficher { EcranBibliotheque(navigateur) }
        attendreTag("rubrique:formation:$BIG_BAND")
        compose.waitForIdle()
        tag("rubrique:formation:$BIG_BAND").performSemanticsAction(SemanticsActions.OnClick) // par l'action : la colonne bouge encore
        attendreTexte("When the Saints")
        tag("oeuvre:${uuid("oeuvre:saints")}").performClick()
        assertEquals("PDF pas encore copié : la fiche explique", RouteOeuvre(uuid("oeuvre:saints"), BIG_BAND), navigateur.routes.last())
        tag("oeuvre:${uuid("oeuvre:maple-leaf")}").performClick()
        assertEquals(RouteLecture(partie = uuid("partie:maple-leaf:saxophone-alto")), navigateur.routes.last())
    }

    @Test
    fun `retirer un favori, hors ligne`() {
        afficher { EcranBibliotheque(navigateur) }
        compose.ouvrirRubrique(Rubriques.FAVORIS)
        val maple = uuid("oeuvre:maple-leaf")
        attendreTag("oeuvre:$maple")
        tag("actions:$maple").performClick()
        attendreTag("favori:$maple")
        tag("favori:$maple").performClick()
        attendre { runBlocking { conteneur.bibliotheque.favoris().first() } == setOf(RADETZKY) }
        attendre { compose.onAllNodesWithTag("oeuvre:$maple", useUnmergedTree = true).fetchSemanticsNodes().isEmpty() }
    }

    @Test
    fun `fiche - toujours celle-ci, je ne joue pas, je joue`() {
        afficher { EcranOeuvre(RouteOeuvre(RADETZKY, HARMONIE), navigateur) }
        attendreTag("choisir:$RADETZKY_TROMPETTE")
        tag("choisir:$RADETZKY_TROMPETTE").performClick()
        val fiche = { runBlocking { conteneur.bibliotheque.ficheOeuvre(RADETZKY, HARMONIE).first()!!.resume.maPartie } }
        attendre { fiche() == MaPartie.Partie(RADETZKY_TROMPETTE) }
        // Un seul interrupteur dit les deux choix : « Je ne joue pas ce morceau », allumé puis éteint.
        tag("tacet").assertIsOff().performClick()
        attendre { fiche() == MaPartie.Tacet }
        attendre { compose.onAllNodes(hasTestTag("tacet") and isOn()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Ouvrir ma partie").assertDoesNotExist()
        tag("tacet").performClick()
        attendre { fiche() == MaPartie.Partie(RADETZKY_CLARINETTE) }
        attendreTexte("Ouvrir ma partie")
        compose.onNodeWithText("Ouvrir ma partie").performClick()
        assertEquals(RouteLecture(partie = RADETZKY_CLARINETTE), navigateur.routes.last())
    }

    @Test
    fun `setlist - tout telecharger, aller a un morceau, et en scene rien a modifier`() {
        val synchro = SynchroEssai(reponse = false)
        ServicesBibliotheque.brancherSynchro(conteneur, synchro)
        val repetition = uuid("setlist:repetition-jeudi")
        afficher { EcranSetlist(RouteSetlist(repetition), navigateur) }
        attendreTag("tout-telecharger")
        tag("marque:e3").assertIsDisplayed()
        tag("tout-telecharger").performClick()
        assertEquals(listOf(repetition), synchro.demandes)
        attendreTexte("Le NAS ne répond pas")
        tag("element:e2").performClick()
        assertEquals(RouteLecture(setlist = repetition, element = "e2"), navigateur.routes.last())
        tag("modifier").performClick()
        assertEquals(RouteEditionSetlist(repetition), navigateur.routes.last())

        runBlocking { conteneur.etatScene.entrer() }
        attendre { compose.onAllNodesWithTag("modifier", useUnmergedTree = true).fetchSemanticsNodes().isEmpty() }
        assertTrue(compose.onAllNodesWithTag("dupliquer", useUnmergedTree = true).fetchSemanticsNodes().isEmpty())
        assertTrue(compose.onAllNodesWithTag("tout-telecharger", useUnmergedTree = true).fetchSemanticsNodes().isEmpty())
        // « Aller à » marche aussi en scène.
        tag("element:e1").performClick()
        assertEquals(RouteLecture(setlist = repetition, element = "e1"), navigateur.routes.last())
    }

    @Test
    fun `dupliquer une setlist ouvre la copie dans l'editeur`() {
        afficher { EcranSetlist(RouteSetlist(CONCERT_DU_JOUR), navigateur) }
        attendreTag("dupliquer")
        tag("dupliquer").performClick()
        attendre { navigateur.routes.lastOrNull() is RouteEditionSetlist }
        val copie = (navigateur.routes.last() as RouteEditionSetlist).setlist!!
        assertEquals("Concert de Noël (copie)", runBlocking { conteneur.bibliotheque.setlist(copie).first()!!.resume.titre })
    }

    @Test
    fun `creer une setlist - formation, morceaux, pause, enregistrer`() {
        afficher { EcranEditionSetlist(RouteEditionSetlist(), navigateur) }
        attendreTag("champ-titre")
        tag("champ-titre").performTextInput("Bal du 14 juillet")
        compose.onNodeWithText("Harmonie de démonstration").performClick()
        tag("champ-date").performTextInput("14/7/2027")
        tag("champ-heure").performTextInput("21h")
        tag("ajouter-morceau").performClick()
        attendreTag("panneau-morceau")
        tag("ajouter:$RADETZKY").performClick()
        tag("ajouter:${uuid("oeuvre:danube")}").performClick()
        attendreTexte("« Le Beau Danube bleu » ajouté")
        tag("fermer-panneau").performClick()
        tag("ajouter-pause").performClick()
        tag("champ-texte").performTextInput("Entracte")
        tag("valider-texte").performClick()
        attendreTag("enregistrer")
        tag("enregistrer").performClick()
        attendre { navigateur.routes.lastOrNull() is RouteSetlist }
        assertEquals(1, navigateur.retours)
        val uuid = (navigateur.routes.last() as RouteSetlist).setlist
        val lue = runBlocking { conteneur.bibliotheque.setlist(uuid).first()!! }
        assertEquals("Bal du 14 juillet", lue.resume.titre)
        assertEquals(HARMONIE, lue.resume.ensemble)
        assertEquals("2027-07-14", lue.donnees.date)
        assertEquals("21:00", lue.donnees.heure)
        assertEquals(listOf("oeuvre", "oeuvre", "pause"), lue.donnees.elements.map { it.type })
        assertEquals(listOf(RADETZKY, uuid("oeuvre:danube"), null), lue.donnees.elements.map { it.oeuvre })
        assertEquals(1L, conteneur.depot.ligne(uuid)!!.versionLocale)
    }

    @Test
    fun `reordonner en faisant glisser, puis enregistrer`() {
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), navigateur) }
        attendreTag("poignee:e1")
        val avant = conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale
        // Un peu plus d'une ligne vers le bas (lignes de 65 px) : un seul cran, même si plusieurs
        // mouvements du doigt arrivent avant que la liste soit redessinée.
        tag("poignee:e1").performTouchInput {
            down(center)
            repeat(10) { moveBy(Offset(0f, 8f)) }
            up()
        }
        compose.waitForIdle()
        tag("enregistrer").performClick()
        attendre { navigateur.retours == 1 }
        val ordre = runBlocking { conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!.donnees.elements.map { it.cle } }
        assertEquals(listOf("e2", "e1", "e3", "e4", "e5", "e6", "e7"), ordre)
        assertEquals(avant + 1, conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale)
    }

    @Test
    fun `quitter l'editeur avec des changements demande confirmation`() {
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), navigateur) }
        attendreTag("retirer:e3")
        tag("retirer:e3").performClick()
        compose.onNodeWithContentDescription("Retour").performClick()
        attendreTexte("Abandonner les changements ?")
        assertEquals(0, navigateur.retours)
        tag("abandonner").performClick()
        assertEquals(1, navigateur.retours)
        assertEquals("rien n'a été écrit", 7, runBlocking { conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!.donnees.elements.size })
    }

    @Test
    fun `en scene, l'editeur ne modifie rien`() {
        runBlocking { conteneur.etatScene.entrer() }
        afficher { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), navigateur) }
        attendreTexte("Pas de modification en mode scène")
        assertTrue(compose.onAllNodesWithTag("enregistrer", useUnmergedTree = true).fetchSemanticsNodes().isEmpty())
    }
}
