package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import android.graphics.Matrix
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_TROMPETTE
import fr.partitions.lecteur.essai.DonneesEssai.RECUE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.lecteur.pdf.DocumentPdf
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ModePage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * La lecture de bout en bout sur les données d'essai partagées : base Room en mémoire, PDF de
 * contrats/pdf rendus par MoteurPdfImages, navigation du noyau, écritures locales.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class SessionLectureTest {
    private lateinit var essai: ConteneurEssai
    private lateinit var porteeRendu: CoroutineScope
    private lateinit var rendu: RenduPages
    private lateinit var chargement: ChargementLecture

    private val positions = ArrayList<Pair<String, Int>>()
    private val ouvertures = ArrayList<String>()
    private val coupures = ArrayList<Triple<String, Int, Double>>()
    private val rappels = RappelsLecture(
        position = { p, n -> positions.add(p to n) },
        ouverture = { ouvertures.add(it) },
        coupure = { p, page, v -> coupures.add(Triple(p, page, v)) },
    )

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
        porteeRendu = CoroutineScope(SupervisorJob())
        rendu = RenduPages(MoteurPdfImages(), porteeRendu, RenduPages.limite(1280, 800), RenduPages.nouveauFil(porteeRendu))
        chargement = ChargementLecture(essai.conteneur)
    }

    @After
    fun fermer() {
        porteeRendu.cancel()
        essai.fermer()
    }

    private suspend fun SessionLecture.attendre(condition: (Affichage) -> Boolean): Affichage =
        withTimeout(20_000) { affichage.filterNotNull().first(condition) }

    private suspend fun SessionLecture.attendreEtat(): EtatSession =
        withTimeout(20_000) { etat.first { it != EtatSession.Chargement } }

    private suspend fun attendreRendus(nombre: Int) = withTimeout(20_000) {
        while (rendu.rendusFaits < nombre) delay(5)
    }

    private suspend fun partie(uuid: String = RADETZKY_CLARINETTE): ContenuLecture.Partie =
        chargement.contenu(RouteLecture(partie = uuid)).first() as ContenuLecture.Partie

    @Test
    fun `une partie rouvre a sa derniere position, la page suivante est deja prete`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        val c = partie()
        assertEquals("Marche de Radetzky", c.partie.titre)
        assertEquals("Clarinette en Si♭ 1", c.partie.libelle)
        val depart = chargement.dernierePosition(RADETZKY_CLARINETTE)
        assertEquals("Lecture.derniere_position (L11)", 1, depart)
        session.dimensionner(1280, 800)
        session.ouvrir(c.copy(position = depart))
        val a = session.attendre { true }
        assertEquals(1, a.position)
        assertEquals(2, a.pageLue)
        assertEquals(3, a.nbPages)
        assertNull("pas de repère n°/total hors setlist", a.repere)
        assertEquals(1, a.pages.size)
        assertTrue(a.pages[0].tuiles.isNotEmpty())
        assertEquals(RADETZKY_CLARINETTE, a.pages[0].affichee.partie)
        // Visible, puis suivante et précédente préparées d'avance.
        attendreRendus(3)

        session.appliquer(Commande.Suivante)
        // Rien à attendre : l'écran suivant est publié pendant l'appel.
        val apres = session.affichage.value!!
        assertEquals(2, apres.position)
        assertTrue(apres.tournee)
        val ms = session.dernierTournageMs!!
        println("Temps d'un tournage de page (image déjà prête) : ${"%.2f".format(ms)} ms")
        assertTrue("tournage immédiat : $ms ms", ms < 50.0)

        // Au bout : rien ne bouge.
        session.appliquer(Commande.Suivante)
        assertEquals(apres.numero, session.affichage.value!!.numero)
        session.appliquer(Commande.Precedente)
        session.attendre { it.position == 1 }
        session.appliquer(Commande.Precedente)
        session.attendre { it.position == 0 }
        // Les commandes propres aux setlists ne font rien sur une partie seule.
        session.appliquer(Commande.MorceauSuivant)
        assertEquals(0, session.affichage.value!!.position)

        // Position écrite à chaque changement (pas à l'ouverture), ouverture notée une fois.
        assertEquals(listOf(RADETZKY_CLARINETTE to 2, RADETZKY_CLARINETTE to 1, RADETZKY_CLARINETTE to 0), positions)
        assertEquals(listOf(RADETZKY_CLARINETTE), ouvertures)
        session.fermer()
    }

    @Test
    fun `telephone droit - la premiere page est tout de suite a sa place, et toutes les pages au meme endroit`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(400, 780, hautReserve = 100)
        session.ouvrir(partie())
        fun haut(a: Affichage) = a.pages.minOf { it.affichee.rectangleEcran.top }
        val a = session.attendre { true }
        val depart = haut(a)
        assertTrue("sous la barre : $depart", depart >= 100f)
        assertFalse(a.aPrecedente)
        assertTrue(a.aSuivante)
        session.appliquer(Commande.Suivante)
        assertEquals(depart, haut(session.attendre { it.position == 1 }))
        session.appliquer(Commande.Suivante)
        val derniere = session.attendre { it.position == 2 }
        assertEquals(depart, haut(derniere))
        assertTrue(derniere.aPrecedente)
        assertFalse(derniere.aSuivante)
        // Demi-page : la ligne de coupure suit, et son glissement rend la même coupure.
        session.definirMode(ModePage(ModePage.DEMI_PAGE))
        session.appliquer(Commande.Precedente)
        val demi = session.attendre { it.ligneCoupure != null }
        assertEquals(depart, haut(demi))
        val ligne = demi.ligneCoupure!!
        val bas = demi.pages.single { it.affichee.morceau.place == "bas" }.affichee
        assertEquals(ligne.y, bas.morceau.decoupe.y0, 1e-6)
        val coupure = ligne.coupurePour(ligne.y)
        assertEquals(coupure, bas.versRepere(200f, ligne.y.toFloat()).y, 1e-6)
        session.fermer()
    }

    @Test
    fun `deux pages en paysage, une seule a la verticale`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        session.definirMode(ModePage(ModePage.DEUX_PAGES, 2))
        session.ouvrir(partie())
        val a = session.attendre { it.pages.size == 2 }
        assertEquals(ModePage.DEUX_PAGES, a.mode.type)
        assertEquals(listOf(0, 1), a.pages.map { it.affichee.page })
        assertTrue("page de droite dans la moitié droite", a.pages[1].affichee.morceau.decoupe.x0 >= 640.0)
        session.appliquer(Commande.Suivante)
        val b = session.attendre { it.position == 2 }
        assertEquals("avancer de deux : la dernière seule à gauche", 1, b.pages.size)
        session.dimensionner(800, 1280)
        val c = session.attendre { it.mode.type == ModePage.UNE_PAGE }
        assertEquals(1, c.pages.size)
        assertEquals(2, c.position)
        session.fermer()
    }

    @Test
    fun `telephone couche - la page prend toute la largeur, le choix revient en le redressant`() = runBlocking {
        fun Affichage.largeurPage() = pages.first().affichee.rectangleEcran.width()
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(540, 1170)
        session.ouvrir(partie())
        val droit = session.attendre { it.pages.size == 1 }
        val lue = droit.pageLue
        // Couché, sans changer de réglage : une page entière n'y prendrait qu'un tiers de la largeur.
        session.dimensionner(1170, 540, ecranBas = true)
        val couche = session.attendre { it.mode.type == ModePage.DEFILEMENT }
        assertEquals("toute la largeur", 1170f, couche.largeurPage(), 12f)
        assertEquals("la même page", lue, couche.pageLue)
        // Suivante : un écran plus bas dans la même page, jamais une page sautée.
        session.appliquer(Commande.Suivante)
        val plusBas = session.attendre { it.numero != couche.numero }
        assertEquals(lue, plusBas.pageLue)
        // Redressé : de nouveau la page entière qu'on lisait, dans le mode choisi.
        session.dimensionner(540, 1170)
        val redresse = session.attendre { it.mode.type == ModePage.UNE_PAGE }
        assertEquals(lue, redresse.pageLue)
        assertEquals(1, redresse.pages.size)
        // Une fenêtre large mais pas basse (tablette) garde le mode choisi : la page y tient entière.
        session.dimensionner(1170, 540)
        val tablette = session.attendre { it.numero != redresse.numero }
        assertEquals(ModePage.UNE_PAGE, tablette.mode.type)
        assertTrue("page de ${tablette.largeurPage()}", tablette.largeurPage() < 1170 * 0.6f)
        session.fermer()
    }

    @Test
    fun `demi-page - la coupure se deplace au doigt et s'enregistre arrondie`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        session.definirMode(ModePage(ModePage.DEMI_PAGE))
        session.ouvrir(partie())
        session.attendre { it.position == 0 }
        session.appliquer(Commande.Suivante)
        val demi = session.attendre { it.ligneCoupure != null }
        assertEquals(2, demi.pages.size)
        val ligne = demi.ligneCoupure!!
        assertTrue(ligne.modifiable)
        assertEquals("la page du bas est la page 1 (sa coupure automatique)", 0, ligne.page)
        session.deplacerCoupure(0.612345)
        val deplacee = session.attendre { it.ligneCoupure != null && it.ligneCoupure!!.y != ligne.y }
        assertTrue(deplacee.ligneCoupure!!.y > ligne.y)
        session.enregistrerCoupure()
        assertEquals(listOf(Triple(RADETZKY_CLARINETTE, 0, 0.6123)), coupures)
        session.fermer()
    }

    @Test
    fun `setlist - le bandeau se fait petit quand le blanc sous la page est plus petit que lui`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(400, 820, hautReserve = 105, basReserve = 78)
        session.ouvrir(chargement.contenu(RouteLecture(setlist = CONCERT_DU_JOUR)).first() as ContenuLecture.Setlist)
        val a = session.attendre { it.element == "e1" }
        val sousLaPage = 820 - a.pages.single().affichee.rectangleEcran.bottom
        assertTrue("$sousLaPage px sous la page", sousLaPage >= 78 && !a.bandeauReduit)
        val haut = a.pages.single().affichee.rectangleEcran.top
        // Un écran moins haut : la page reste sous la barre, le bandeau n'a plus toute sa place.
        session.dimensionner(400, 715, hautReserve = 105, basReserve = 78)
        val b = session.attendre { it.bandeauReduit }
        assertTrue("haut $haut, puis ${b.pages.single().affichee.rectangleEcran.top}", b.pages.single().affichee.rectangleEcran.top >= 105f)
        session.fermer()
    }

    @Test
    fun `setlist - un seul flux, pages pleines pour la pause et le texte, bandeau Ensuite et repere`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        val c = chargement.contenu(RouteLecture(setlist = CONCERT_DU_JOUR)).first() as ContenuLecture.Setlist
        assertTrue("concert daté du jour : le lecteur propose la scène", c.concertDuJour)
        assertEquals(DonneesEssai.HARMONIE, c.ensemble)
        assertTrue(c.recues.containsKey(RECUE))
        session.dimensionner(1280, 800)
        session.ouvrir(c)
        var a = session.attendre { it.element == "e1" }
        assertEquals("1/5", a.repere)
        assertEquals("Marche de Radetzky", a.titre)
        assertEquals("Clarinette en Si♭ 1", a.libelle)
        assertNull(a.bandeau)
        assertEquals(7, session.morceaux.value.size)

        // Dernière page du morceau : bandeau « Ensuite : … » et « → enchaîner » (élément courant).
        session.appliquer(Commande.Suivante)
        session.appliquer(Commande.Suivante)
        a = session.attendre { it.element == "e1" && it.position == 2 }
        val bandeau = a.bandeau
        assertNotNull(bandeau)
        assertTrue(bandeau!!.texte, bandeau.texte.startsWith("Ensuite : 2/5 Le Beau Danube bleu"))
        assertTrue(bandeau.enchainer)
        // « Suivante » passe directement au morceau suivant, sans écran entre les deux.
        session.appliquer(Commande.Suivante)
        a = session.attendre { it.element == "e2" }
        assertEquals(0, a.position)
        assertEquals("2/5", a.repere)

        // Morceau suivant : la pause devient une page pleine.
        session.appliquer(Commande.MorceauSuivant)
        a = session.attendre { it.element == "e3" }
        assertEquals("Entracte", a.speciale?.titre)
        assertTrue(a.pages.isEmpty())
        assertNull("pause : pas numérotée", a.repere)
        session.appliquer(Commande.Suivante)
        a = session.attendre { it.element == "e4" }
        session.appliquer(Commande.MorceauSuivant)
        a = session.attendre { it.element == "e5" }
        assertEquals("Présentation des musiciens", a.speciale?.titre)
        session.appliquer(Commande.MorceauSuivant)
        session.appliquer(Commande.MorceauSuivant)
        // La partition reçue sur la tablette : lue comme une partie, mais non modifiable.
        a = session.attendre { it.element == "e7" }
        assertEquals("5/5", a.repere)
        assertEquals(uuid("partie:recue:valse"), a.partie?.uuid)
        assertFalse(a.partie!!.modifiable)
        assertEquals(6, a.nbPages)
        // « Précédente » au début d'un morceau : dernière position du précédent.
        session.appliquer(Commande.Precedente)
        a = session.attendre { it.element == "e6" }
        assertEquals(2, a.position)
        // Aller à (liste de la setlist).
        session.allerAElement("e3")
        session.attendre { it.element == "e3" }

        assertTrue("en setlist, la reprise L11 ne s'applique pas : rien n'est écrit", positions.isEmpty())
        assertTrue("jamais plus de deux PDF ouverts", rendu.documentsOuverts.size <= RenduPages.MAX_DOCUMENTS)
        session.fermer()
    }

    @Test
    fun `selecteur rapide dans une setlist - une autre partie pour la seance`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        val c = chargement.contenu(RouteLecture(setlist = CONCERT_DU_JOUR)).first() as ContenuLecture.Setlist
        session.dimensionner(1280, 800)
        session.ouvrir(c)
        session.attendre { it.element == "e1" }
        val proposees = chargement.autresParties(RADETZKY, c.ensemble)
        assertEquals("ma partie d'abord", RADETZKY_CLARINETTE, proposees.first().uuid)
        assertTrue(proposees.first().correspond)
        assertTrue(proposees.all { it.presente })
        session.changerPartieDuMorceau(RADETZKY, chargement.partieSeule(RADETZKY_TROMPETTE)!!)
        val a = session.attendre { it.partie?.uuid == RADETZKY_TROMPETTE }
        assertEquals("e1", a.element)
        assertEquals("Trompette en Si♭ 2", a.libelle)
        assertEquals(4, a.nbPages)
        session.fermer()
    }

    @Test
    fun `memoire insuffisante pendant le rendu - un message, l'appli reste ouverte`() = runBlocking {
        val images = MoteurPdfImages()
        val pleine = object : MoteurPdf {
            override suspend fun ouvrir(fichier: File): DocumentPdf {
                val document = images.ouvrir(fichier)
                return object : DocumentPdf by document {
                    override suspend fun rendre(page: Int, cible: Bitmap, matrice: Matrix): Unit = throw OutOfMemoryError("Failed to allocate")
                }
            }
        }
        val renduPlein = RenduPages(pleine, porteeRendu, RenduPages.limite(1280, 800), RenduPages.nouveauFil(porteeRendu))
        val session = SessionLecture(renduPlein, this, rappels)
        session.dimensionner(1280, 800)
        session.ouvrir(partie())
        val e = withTimeout(20_000) { session.etat.first { it is EtatSession.Probleme } }
        assertEquals(EtatSession.Probleme(ProblemeLecture.ILLISIBLE, PdfIllisible.TEXTE), e)
        session.fermer()
    }

    @Test
    fun `partie illisible - un message, jamais de plantage, aussi dans une setlist`() = runBlocking {
        val abime = File(essai.conteneur.dossiers.racine, "abime.pdf").apply { writeText("ceci n'est pas un PDF") }
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        val c = partie()
        session.ouvrir(c.copy(partie = c.partie.copy(fichier = abime)))
        val e = session.attendreEtat()
        assertEquals(EtatSession.Probleme(ProblemeLecture.ILLISIBLE, PdfIllisible.TEXTE), e)
        session.fermer()

        val dansSetlist = SessionLecture(rendu, this, rappels)
        dansSetlist.dimensionner(1280, 800)
        val s = chargement.contenu(RouteLecture(setlist = CONCERT_DU_JOUR)).first() as ContenuLecture.Setlist
        val parties = s.parties.mapValues { (uuid, p) -> if (uuid == RADETZKY_CLARINETTE) p.copy(fichier = abime) else p }
        dansSetlist.ouvrir(s.copy(parties = parties))
        val a = dansSetlist.attendre { it.element == "e1" }
        assertEquals("Marche de Radetzky", a.speciale?.titre)
        assertEquals(SessionLecture.MOTIF_ILLISIBLE, a.speciale?.motif)
        dansSetlist.appliquer(Commande.Suivante)
        assertEquals("le flux continue", "e2", dansSetlist.attendre { it.element == "e2" }.element)
        dansSetlist.fermer()
    }

    @Test
    fun `partie pas encore sur la tablette, partie introuvable, partition recue`() = runBlocking {
        val saints = chargement.contenu(RouteLecture(partie = uuid("partie:saints:saxophone-alto"))).first() as ContenuLecture.Partie
        assertNull(saints.partie.fichier)
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        session.ouvrir(saints)
        assertEquals(EtatSession.Probleme(ProblemeLecture.PAS_TELECHARGEE), session.attendreEtat())

        assertNull(chargement.contenu(RouteLecture(partie = "inconnue")).first())
        val introuvable = SessionLecture(rendu, this, rappels)
        introuvable.introuvable()
        assertEquals(EtatSession.Probleme(ProblemeLecture.INTROUVABLE), introuvable.etat.value)

        val recue = chargement.contenu(RouteLecture(recue = RECUE)).first() as ContenuLecture.Partie
        assertFalse(recue.partie.modifiable)
        assertEquals("Valse en la mineur", recue.partie.titre)
        assertEquals(ChargementLecture.TEXTE_RECUE, recue.partie.libelle)
        val lecteur = SessionLecture(rendu, this, rappels)
        lecteur.dimensionner(1280, 800)
        lecteur.ouvrir(recue)
        lecteur.attendre { it.position == 0 }
        lecteur.appliquer(Commande.Suivante)
        lecteur.attendre { it.position == 1 }
        assertTrue("une reçue n'écrit ni position ni ouverture", positions.isEmpty() && ouvertures.isEmpty())
        // En demi-page, sa coupure ne se déplace pas : il n'y a pas de Partie où l'enregistrer.
        lecteur.definirMode(ModePage(ModePage.DEMI_PAGE))
        lecteur.appliquer(Commande.Suivante)
        val demi = lecteur.attendre { it.ligneCoupure != null }
        assertFalse(demi.ligneCoupure!!.modifiable)
        lecteur.enregistrerCoupure()
        assertTrue(coupures.isEmpty())
        lecteur.fermer()
    }

    @Test
    fun `contraste eleve - un seuil d'Otsu par page avant d'afficher`() = runBlocking {
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        session.definirTheme(ThemeLecture.CONTRASTE)
        session.ouvrir(partie())
        val a = session.attendre { it.theme == ThemeLecture.CONTRASTE }
        val seuil = a.pages.single().seuil
        assertNotNull(seuil)
        assertTrue("seuil entre l'encre et le papier : $seuil", seuil!! in 0..254)
        session.definirTheme(ThemeLecture.ORIGINAL)
        val b = session.attendre { it.theme == ThemeLecture.ORIGINAL }
        assertNull(b.pages.single().seuil)
        session.fermer()
    }

    @Test
    fun `au plus deux PDF ouverts, le cache se vide sauf l'ecran`() = runBlocking {
        for (nom in listOf("partie-essai.pdf", "tailles-mixtes.pdf", "reperes.pdf")) {
            val f = essai.conteneur.dossiers.pdf(DonneesEssai.PDF.getValue(nom))
            assertTrue(rendu.tailles(f).isNotEmpty())
            assertTrue(rendu.documentsOuverts.size <= 2)
        }
        val session = SessionLecture(rendu, this, rappels)
        session.dimensionner(1280, 800)
        session.ouvrir(partie())
        val a = session.attendre { true }
        // Première page : la visible et la suivante (pas de précédente).
        attendreRendus(2)
        rendu.viderCache()
        val tuile = a.pages[0].tuiles[0]
        assertFalse(tuile.image.isRecycled)
        assertTrue("l'image affichée reste en cache", rendu.cache.nombre >= 1)
        session.fermer()
    }
}
