package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.ReglagePage
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.Defilement
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlin.math.abs

/**
 * La mise en page du lecteur : les calculs viennent du noyau ; on vérifie ici le découpage en images
 * (taille de l'écran, jamais plus), la réutilisation des images et le contrat PageAffichee.
 */
class MiseEnPageTest {
    private val a4 = Taille(595.0, 842.0)
    private val partie = PartieLue(
        uuid = "p", oeuvre = "o", titre = "Marche", libelle = "Clarinette", fichier = File("essai.pdf"),
        reglages = listOf(
            ReglagePage(rognageAuto = listOf(0.097, 0.0239, 0.9032, 0.8982), coupureAuto = 0.467),
            ReglagePage(rognageAuto = listOf(0.1171, 0.0219, 0.9234, 0.8388), coupureAuto = 0.4076),
            ReglagePage(rognageAuto = listOf(0.097, 0.0219, 0.9032, 0.3941)),
        ),
    )
    private val tailles = List(3) { a4 }

    private fun ecran(mise: MiseEnPage, mode: ModePage, etat: EtatLecture = EtatLecture(0)) =
        Navigation.ecran(ContextePartie(mise.positions, mode, if (mode.type == ModePage.DEFILEMENT) Defilement(mise.ecran.hauteur, mise.pagesDefilement) else null), etat)

    @Test
    fun `une page - une image a la taille de la page a l'ecran, jamais plus que l'ecran`() {
        val mise = MiseEnPage(partie, tailles, Taille(1280.0, 800.0), "une_page")
        val dessin = mise.dessin(ecran(mise, ModePage()))
        assertEquals(1, dessin.morceaux.size)
        val tuiles = mise.tuiles(dessin.morceaux[0])
        assertEquals(1, tuiles.size)
        val t = tuiles[0]
        assertTrue(t.tuile.largeur <= 1280 && t.tuile.hauteur <= 800)
        val p = mise.placements[0]
        // L'image commence au coin de la page visible ; sa matrice est celle du noyau, décalée d'autant.
        assertEquals(p.x, t.gauche.toDouble(), 1.0)
        assertEquals(p.matrice[4] - t.gauche, t.tuile.matrice[4], 1e-5)
        assertEquals(p.matrice[0], t.tuile.matrice[0], 1e-5)
    }

    @Test
    fun `deux pages - la page de droite garde la meme image quand elle passe a gauche`() {
        val mise = MiseEnPage(partie, tailles, Taille(1280.0, 800.0), "deux_pages")
        val mode = ModePage(ModePage.DEUX_PAGES, 1)
        val avant = mise.dessin(ecran(mise, mode, EtatLecture(0)))
        val apres = mise.dessin(ecran(mise, mode, EtatLecture(1)))
        val droiteAvant = avant.morceaux.single { it.page == 1 }
        val gaucheApres = apres.morceaux.single { it.page == 1 }
        val tAvant = mise.tuiles(droiteAvant).single()
        val tApres = mise.tuiles(gaucheApres).single()
        assertEquals("même image (cache)", tAvant.tuile, tApres.tuile)
        assertEquals("décalée d'une demi-largeur", 640, tAvant.gauche - tApres.gauche)
        assertTrue(tAvant.tuile.largeur <= 640)
    }

    @Test
    fun `defilement - la page est coupee en tranches de la hauteur de l'ecran, seules les visibles sont demandees`() {
        val mise = MiseEnPage(partie, tailles, Taille(800.0, 500.0), "defilement")
        val mode = ModePage(ModePage.DEFILEMENT)
        val dessin = mise.dessin(ecran(mise, mode))
        val premiere = dessin.morceaux.first()
        val tuiles = mise.tuiles(premiere)
        assertTrue(tuiles.isNotEmpty())
        assertTrue(tuiles.all { it.tuile.hauteur <= 500 && it.tuile.largeur <= 800 })
        assertTrue("seulement ce qui se voit", tuiles.all { it.haut < 500 })
        // Toutes les tranches de la page mises bout à bout couvrent la page entière.
        val p = mise.placements[0]
        assertTrue(p.hauteur > 500)
    }

    @Test
    fun `rotation impossible - 0, sans plantage`() {
        val tordue = partie.copy(reglages = listOf(ReglagePage(rotation = 45)) + partie.reglages.drop(1))
        val mise = MiseEnPage(tordue, tailles, Taille(1280.0, 800.0), "une_page")
        assertEquals(listOf(0, 0, 0), mise.rotations)
        val tournee = MiseEnPage(partie.copy(reglages = listOf(ReglagePage(rotation = 90))), tailles, Taille(1280.0, 800.0), "une_page")
        assertEquals(90, tournee.rotations[0])
        val page = tournee.pageAffichee(tournee.dessin(ecran(tournee, ModePage())).morceaux[0])
        assertEquals(90, page.rotation)
        assertEquals(a4, page.tailleRepere)
    }

    @Test
    fun `ordre de lecture - pages inexistantes ignorees`() {
        assertEquals(listOf(0, 1, 0, 2), partie.copy(ordreLecture = listOf(0, 1, 0, 2, 7)).positions(3))
        assertNull(partie.copy(ordreLecture = listOf(9)).ordreValide(3))
        assertEquals(listOf(0, 1, 2), partie.positions(3))
    }

    @Test
    fun `un lien de saut se touche dans sa page, a l'ecran`() {
        val mise = MiseEnPage(partie, tailles, Taille(1280.0, 800.0), "une_page")
        val page = mise.pageAffichee(mise.dessin(ecran(mise, ModePage())).morceaux[0])
        val annotation = AnnotationLocale(
            uuid = "l", utilisateur = "moi", partie = "p", page = 0, type = "lien",
            dessin = buildJsonObject {
                put("x", 0.4); put("y", 0.4); put("largeur", 0.2); put("hauteur", 0.1); put("cible_page", 2); put("cible_y", 0.3)
                put("libelle", "D.S.")
            },
            enAttente = false,
        )
        val lien = LienSaut.depuis(annotation)
        assertNotNull(lien)
        assertEquals(2, lien!!.ciblePage)
        assertEquals(0.3, lien.cibleY!!, 1e-9)
        val centre = page.versEcran(fr.partitions.noyau.geometrie.Point(0.5, 0.45))
        val touche = LienSaut.touche(listOf(page), listOf(lien), centre.x.toFloat(), centre.y.toFloat())
        assertEquals(lien, touche?.second)
        val ailleurs = page.versEcran(fr.partitions.noyau.geometrie.Point(0.1, 0.9))
        assertNull(LienSaut.touche(listOf(page), listOf(lien), ailleurs.x.toFloat(), ailleurs.y.toFloat()))
        // Hors de la page visible (marge à gauche de la page centrée) : rien.
        assertNull(LienSaut.touche(listOf(page), listOf(lien), 2f, centre.y.toFloat()))

        // Les liens de l'autre compte ne comptent que s'ils sont affichés.
        val autre = annotation.copy(uuid = "l2", utilisateur = "autre")
        assertEquals(1, LienSaut.visibles(listOf(annotation, autre), "moi", autreCompte = false).size)
        assertEquals(2, LienSaut.visibles(listOf(annotation, autre), "moi", autreCompte = true).size)
        // Un lien incomplet ou une autre annotation : ignorés.
        assertNull(LienSaut.depuis(annotation.copy(type = "texte")))
        assertNull(LienSaut.depuis(annotation.copy(dessin = buildJsonObject { put("x", JsonPrimitive(0.1)) })))
        assertFalse(abs(centre.x) < 1)
    }
}
