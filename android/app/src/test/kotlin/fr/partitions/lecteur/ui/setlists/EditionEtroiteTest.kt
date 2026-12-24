package fr.partitions.lecteur.ui.setlists

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.ui.bibliotheque.MontageEssai
import fr.partitions.lecteur.ui.bibliotheque.NavigateurEnregistreur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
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

/**
 * Modifier une setlist sur un écran étroit : la place va aux titres. Une ligne au repos n'a que sa croix ; la toucher montre
 * dessous « Enchaîner » et « Note ». Rien n'est perdu, y compris au lecteur d'écran.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class EditionEtroiteTest(private val profil: ProfilsCapture, private val police: Float, qualificatifs: String) {
    companion object {
        private const val PETIT = "w320dp-h568dp-port-hdpi"

        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0} police {1} {2}")
        fun parametres(): List<Array<Any>> = listOf(
            arrayOf(ProfilsCapture.TELEPHONE, 1f, ProfilsCapture.TELEPHONE.qualificatifs), arrayOf(ProfilsCapture.TELEPHONE, 1.3f, ProfilsCapture.TELEPHONE.qualificatifs),
            arrayOf(ProfilsCapture.TELEPHONE, 1.3f, PETIT), arrayOf(ProfilsCapture.LISEUSE, 1f, "w420dp-h700dp-port-xhdpi"),
        )
    }

    @get:Rule
    val regle = RegleCapture(profil, police, qualificatifs)

    private val compose get() = regle.compose
    private val telephone = profil == ProfilsCapture.TELEPHONE && qualificatifs == profil.qualificatifs
    private lateinit var essai: ConteneurEssai
    private val navigateur = NavigateurEnregistreur()
    private val montage = MontageEssai()

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer(profil.profil)
        DonneesEssai.remplir(essai.conteneur)
        regle.afficher {
            montage.Contenu {
                CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranEditionSetlist(RouteEditionSetlist(CONCERT_DU_JOUR), navigateur) }
            }
        }
        compose.waitUntil(10_000) { present("edition:e1") }
    }

    @After
    fun fermer() {
        montage.demonter(compose)
        essai.fermer()
    }

    private fun present(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun tag(t: String) = compose.onNodeWithTag(t)

    /** La ligne d'un élément, amenée à l'écran : sur un petit téléphone, elle peut être plus bas. */
    private fun ligne(cle: String) = tag("edition:$cle").also {
        if (profil != ProfilsCapture.LISEUSE) compose.onNodeWithTag("elements").performScrollToNode(hasTestTag("edition:$cle"))
    }

    private fun elements() = runBlocking { essai.conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!.donnees.elements }

    @Test
    fun `toucher une ligne montre ses choix, enchainer et sa note`() {
        for (cle in listOf("enchainer:e2", "modifier:e2")) assertFalse(cle, present(cle))
        tag("edition:e1").assertTextContains("enchaîner avec le suivant")
        tag("edition:e2").performClick()
        tag("edition:e2").assertIsSelected()
        tag("enchainer:e2").performClick()
        tag("enchainer:e2").assertIsOn()
        assertEquals("rien hors de portée du doigt", emptyList<String>(), compose.defautsDeToucher())
        assertEquals("mots coupés", emptyList<String>(), compose.motsCoupes())
        if (telephone) {
            val nom = if (police == 1f) "edition-setlist-ligne" else "edition-setlist-ligne-police"
            regle.photographier(nom)
        }
        tag("modifier:e2").performClick()
        tag("champ-texte").performTextInput("Reprise au signe")
        tag("valider-texte").performClick()
        // Une pause se modifie de la même façon ; elle ne s'enchaîne pas.
        ligne("e3").performClick()
        assertTrue(present("modifier:e3") && !present("enchainer:e3") && !present("modifier:e2"))
        tag("enregistrer").performClick()
        compose.waitUntil(10_000) { navigateur.retours == 1 }
        val danube = elements().first { it.cle == "e2" }
        assertEquals("Reprise au signe" to true, danube.note to danube.enchainer)
    }

    @Test
    fun `les quatre ajouts sont sur une seule ligne`() {
        if (profil == ProfilsCapture.LISEUSE) return // Pas de défilement de côté en e-ink : ils passent à la ligne.
        val boutons = listOf("ajouter-morceau", "ajouter-recue", "ajouter-pause", "ajouter-texte")
        assertEquals(1, boutons.map { tag(it).fetchSemanticsNode().positionInRoot.y }.distinct().size)
        val largeur = tag("ecran:Modifier la setlist").fetchSemanticsNode().boundsInRoot.right
        if (telephone && police == 1f) assertTrue("tous visibles à 360 dp", tag("ajouter-texte").fetchSemanticsNode().boundsInRoot.right < largeur)
        tag("ajouter-texte").performScrollTo().performClick()
        compose.waitUntil(10_000) { present("panneau-texte") }
    }

    @Test
    fun `sans glisser, le lecteur d'ecran deplace un morceau par sa poignee`() {
        if (profil == ProfilsCapture.LISEUSE) return // Elle a ses boutons Monter et Descendre.
        val actions = compose.onNodeWithTag("poignee:e1", useUnmergedTree = true).fetchSemanticsNode().config[SemanticsActions.CustomActions]
        assertEquals("en tête, on ne peut que descendre", listOf("Descendre « Marche de Radetzky »"), actions.map { it.label })
        compose.runOnIdle { assertTrue(actions.single().action()) }
        tag("enregistrer").performClick()
        compose.waitUntil(10_000) { navigateur.retours == 1 }
        assertEquals(listOf("e2", "e1", "e3"), elements().take(3).map { it.cle })
    }
}
