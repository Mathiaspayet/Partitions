package fr.partitions.lecteur.annotations

import android.graphics.RectF
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.noyau.Contrats
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Symboles (contrats/symboles copiés dans les assets, lus comme l'export PDF), police des textes, choix
 * des couleurs e-ink, choix de la saisie selon le fabricant et routage des touchers (A2).
 */
@RunWith(AndroidJUnit4::class)
class SymbolesEtSaisieTest {
    private val contexte = ApplicationProvider.getApplicationContext<android.content.Context>()

    @Test
    fun `les 25 symboles des contrats sont dans l'appli, a l'octet pres, et se lisent`() {
        val dossier = File(Contrats.dossier, "symboles")
        val contrats = dossier.listFiles { f -> f.name.endsWith(".svg") }!!.map { it.name.removeSuffix(".svg") }.sorted()
        assertEquals("§5.5 : 25 symboles", 25, contrats.size)
        assertEquals("la palette propose exactement les symboles des contrats", contrats, Symboles.NOMS.sorted())
        for (nom in Symboles.NOMS) {
            val octets = contexte.assets.open(Symboles.fichier(nom)).use { it.readBytes() }
            assertArrayEquals("asset $nom identique au contrat", File(dossier, "$nom.svg").readBytes(), octets)
            val commandes = Symboles.commandes(String(octets))
            assertTrue("$nom a au moins un chemin", commandes.isNotEmpty() && commandes.all { it.isNotEmpty() })
            val chemin = Symboles.chemin(contexte.assets, nom)
            assertNotNull("symbole $nom lisible", chemin)
            chemin!!
            val bornes = RectF()
            @Suppress("DEPRECATION")
            chemin.computeBounds(bornes, true)
            assertTrue("$nom dessine quelque chose", bornes.width() > 5 && bornes.height() > 5)
            assertTrue("$nom reste dans sa boîte 100 × 100 : $bornes", bornes.left >= -0.5 && bornes.top >= -0.5 && bornes.right <= 100.5 && bornes.bottom <= 100.5)
            assertTrue("libellé en français pour $nom", Symboles.libelle(nom) != nom)
        }
    }

    @Test
    fun `symbole inconnu ou commande relative - rien n'est dessine, sans erreur`() {
        assertNull(Symboles.chemin(contexte.assets, "symbole_futur"))
        assertNull(Symboles.chemin(contexte.assets, "../secret"))
        try {
            Symboles.commandes("<svg><path d=\"m 10 10 l 5 5 z\"/></svg>")
            fail("commande relative acceptée")
        } catch (e: Symboles.SymboleIllisible) {
            // attendu
        }
        val c = Symboles.commandes("<svg viewBox=\"0 0 100 100\"><path fill-rule=\"nonzero\" d=\"M10 10 20 10L20 20Q30 30 40 40C50 50 60 60 70 70Z\"/></svg>").single()
        assertEquals(listOf('M', 'L', 'Q', 'C', 'Z'), c.map { it.lettre })
        assertEquals(listOf(10f, 10f, 20f, 10f), c[0].nombres)
    }

    @Test
    fun `la police Noto Sans des contrats est embarquee`() {
        val octets = contexte.assets.open(PoliceAnnotations.FICHIER).use { it.readBytes() }
        assertArrayEquals(File(Contrats.dossier, "polices/NotoSans-Regular.ttf").readBytes(), octets)
    }

    @Test
    fun `e-ink - stylo en noir et gris seulement, surligneur gris`() {
        assertEquals(listOf("#000000", "#555555"), Palettes.couleursStylo(eink = true).map { it.valeur })
        assertEquals(listOf("#555555"), Palettes.couleursSurligneur(eink = true).map { it.valeur })
        assertEquals("#000000", Palettes.pourProfil("#9B2C2C", eink = true, surligneur = false))
        assertEquals("#555555", Palettes.pourProfil("#555555", eink = true, surligneur = false))
        assertEquals("#9B2C2C", Palettes.pourProfil("#9B2C2C", eink = false, surligneur = false))
        assertEquals("#555555", Palettes.pourProfil("#F2C200", eink = true, surligneur = true))
        assertTrue(Palettes.couleursStylo(eink = false).size >= 5)
        // Affichage sur liseuse des annotations venues d'ailleurs : noir, ou gris si gris ou clair.
        assertEquals("#000000", Palettes.affichageEink("#9B2C2C", surligneur = false))
        assertEquals("#000000", Palettes.affichageEink("#1F4E79", surligneur = false))
        assertEquals("#555555", Palettes.affichageEink("#555555", surligneur = false))
        assertEquals("#555555", Palettes.affichageEink("#F2C200", surligneur = false))
        assertEquals("#555555", Palettes.affichageEink("#000000", surligneur = true))
        assertEquals("#000000", Palettes.affichageEink("pas une couleur", surligneur = false))
    }

    @Test
    fun `la saisie suit le fabricant`() {
        assertEquals(TypeSaisie.ONYX, Fabriques.typeSaisie("ONYX", "Onyx"))
        assertEquals(TypeSaisie.ONYX, Fabriques.typeSaisie("onyx", null))
        assertEquals(TypeSaisie.ONYX, Fabriques.typeSaisie("Hangzhou", "ONYX"))
        assertEquals(TypeSaisie.JETPACK_INK, Fabriques.typeSaisie("samsung", "samsung"))
        assertEquals(TypeSaisie.JETPACK_INK, Fabriques.typeSaisie("Bigme", "Bigme"))
        assertEquals(TypeSaisie.JETPACK_INK, Fabriques.typeSaisie(null, null))
        // Sous Robolectric, l'appareil n'est pas une Onyx.
        assertEquals(TypeSaisie.JETPACK_INK, Fabriques.typeSaisie())
    }

    @Test
    fun `routage A2 - stylet ecrit, gomme du stylet gomme, doigt tourne les pages, paume ignoree`() {
        val r = RoutageSaisie()
        assertEquals("inactive : tout passe", DecisionSaisie.LaisserPasser, r.decider(Pointeur.STYLET, 50f, 50f, 0))
        r.zone = RectF(0f, 0f, 1000f, 1000f)
        r.exclusions = listOf(RectF(0f, 0f, 1000f, 100f))
        r.outil = OutilEncre.STYLO
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.STYLET, 500f, 500f, 0))
        assertEquals("barre d'outils : au doigt", DecisionSaisie.LaisserPasser, r.decider(Pointeur.STYLET, 500f, 50f, 0))
        assertEquals("hors de la page", DecisionSaisie.LaisserPasser, r.decider(Pointeur.STYLET, 1500f, 500f, 0))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.GOMME), r.decider(Pointeur.GOMME_STYLET, 500f, 500f, 0))
        // Sans « stylet seulement », le doigt écrit aussi, même large : aucun stylet vu, donc pas de paume.
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 10_000))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 20_000, contactMm = 30f))
        r.styletVu(30_000)
        assertEquals("un doigt écrit encore", DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 35_000, contactMm = 10f))
        assertEquals("une main posée", DecisionSaisie.Ignorer, r.decider(Pointeur.DOIGT, 500f, 500f, 35_000, contactMm = 12f))
        assertEquals("grande surface = paume", DecisionSaisie.Ignorer, r.decider(Pointeur.DOIGT, 500f, 500f, 35_000, contactMm = 25f))
        assertEquals("mesure absurde : on ne s'y fie pas", DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 35_000, contactMm = 900f))
        assertEquals("doigt juste après le stylet = paume", DecisionSaisie.Ignorer, r.decider(Pointeur.DOIGT, 500f, 500f, 30_400))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 31_000))
        r.styletSeulement = true
        assertEquals("stylet seulement : le doigt tourne les pages", DecisionSaisie.LaisserPasser, r.decider(Pointeur.DOIGT, 500f, 500f, 40_000))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.STYLET, 500f, 500f, 40_000))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.GOMME), r.decider(Pointeur.GOMME_STYLET, 500f, 500f, 40_000))
        r.outil = null
        assertEquals(DecisionSaisie.LaisserPasser, r.decider(Pointeur.STYLET, 500f, 500f, 50_000))
    }

    @Test
    fun `un stylet qui a deja servi est retenu - la paume est ecartee des le premier geste`() {
        var decouvertes = 0
        val memoire = MemoireStylet { decouvertes++ }
        memoire.vu(1_000)
        memoire.vu(2_000)
        assertEquals("retenu une seule fois", 1, decouvertes)
        assertEquals(2_000L, memoire.dernier)
        // Au lancement suivant : connu, mais pas encore revu ; la main se pose avant la pointe.
        val r = RoutageSaisie(MemoireStylet().apply { retenir() })
        r.zone = RectF(0f, 0f, 1000f, 1000f)
        r.outil = OutilEncre.STYLO
        assertEquals(DecisionSaisie.Ignorer, r.decider(Pointeur.DOIGT, 500f, 500f, 100, contactMm = 25f))
        assertEquals(DecisionSaisie.Tracer(OutilEncre.STYLO), r.decider(Pointeur.DOIGT, 500f, 500f, 100, contactMm = 8f))
    }
}
