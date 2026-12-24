package fr.partitions.lecteur.ui.reglages

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RECUE
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.tournepage.ActionPedale
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.time.LocalDate
import java.time.ZoneId

/** La logique des réglages : estimation du périmètre, place, « Libérer de la place », « Effacer les données », textes. */
@RunWith(AndroidJUnit4::class)
class GestionReglagesTest {
    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur
    private val gestion by lazy { GestionTablette(conteneur) }
    private val orphelin = "f".repeat(64)

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun modifier(t: (ReglagesAppareil) -> ReglagesAppareil) = runBlocking {
        conteneur.reglages.modifier(t)
        conteneur.reglages.flux.first { it == t(it) }
    }

    // --- Estimation du périmètre ---------------------------------------------------------------

    @Test
    fun `estimation de chaque perimetre par les regles du noyau`() = runBlocking {
        val e = EstimationPerimetre(conteneur).calculer(inclureAutreCompte = true)
        assertEquals(listOf(Perimetres.TOUT, Perimetres.MES_ENSEMBLES, Perimetres.MES_PARTIES, Perimetres.AUCUN), e.keys.toList())
        val tout = e.getValue(Perimetres.TOUT)
        // Trois PDF présents (partagés par plusieurs parties, comptés une fois) et un pas encore téléchargé.
        assertEquals(4, tout.fichiers)
        assertEquals(120_000L, tout.aTelecharger)
        assertTrue(tout.parties >= e.getValue(Perimetres.MES_ENSEMBLES).parties)
        assertTrue(e.getValue(Perimetres.MES_ENSEMBLES).parties >= e.getValue(Perimetres.MES_PARTIES).parties)
        assertTrue(e.getValue(Perimetres.MES_PARTIES).parties >= e.getValue(Perimetres.AUCUN).parties)
        // « Aucune » garde quand même les parties ouvertes ces 30 derniers jours.
        assertTrue(e.getValue(Perimetres.AUCUN).parties > 0)
        assertEquals(0L, e.getValue(Perimetres.AUCUN).aTelecharger)
    }

    @Test
    fun `pas d'estimation tant que la tablette n'est pas reliee`() = runBlocking {
        val vide = ConteneurEssai.creer()
        try {
            assertTrue(EstimationPerimetre(vide.conteneur).calculer(true).isEmpty())
        } finally {
            vide.fermer()
        }
    }

    // --- Place et « Libérer de la place » ------------------------------------------------------

    /** Un PDF qui ne sert plus à aucune partie, une reçue rangée, deux APK (dont un déjà installé). */
    private fun ajouterInutiles() {
        File(conteneur.dossiers.pdf(orphelin).path).writeBytes(ByteArray(40_000))
        conteneur.base.fichiers().ecrire(FichierLocal(sha256 = orphelin, taille = 40_000, etat = EtatsFichier.PRESENT, verifieLe = "2026-12-01T10:00:00Z"))
        File(conteneur.dossiers.miniature(orphelin).path).writeBytes(ByteArray(1_000))
        val recue = conteneur.base.envois().parUuid(RECUE)!!
        conteneur.base.envois().ecrire(recue.copy(etat = EtatsEnvoi.RANGEE, envoyeLe = "2026-12-20T22:00:00Z"))
        File(conteneur.dossiers.maj, "partitions-1.apk").writeBytes(ByteArray(5_000))
        File(conteneur.dossiers.maj, "partitions-2.apk").writeBytes(ByteArray(6_000))
    }

    @Test
    fun `place utilisee par l'appli`() = runBlocking {
        ajouterInutiles()
        val p = gestion.mesurer()
        assertTrue(p.partitions > 40_000)
        assertEquals(File(conteneur.dossiers.envois, "$RECUE.pdf").length(), p.recues)
        assertEquals(1_000L, p.miniatures)
        assertEquals(11_000L, p.miseAJour)
        assertEquals(p.partitions + p.recues + p.miniatures + p.miseAJour + p.donnees, p.total)
        assertTrue(p.libre > 0)
    }

    @Test
    fun `liberer de la place retire seulement l'inutile`() = runBlocking {
        ajouterInutiles()
        val copieRecue = File(conteneur.dossiers.envois, "$RECUE.pdf")
        val attendu = 40_000L + copieRecue.length() + 5_000L

        // L'aperçu ne touche à rien.
        val apercu = gestion.apercu()
        assertEquals(Liberation(attendu, partitions = 1, recues = 1, miseAJour = 1), apercu)
        assertTrue(conteneur.dossiers.pdf(orphelin).isFile)
        assertTrue(copieRecue.isFile)

        val fait = gestion.liberer()
        assertEquals(apercu, fait)
        assertFalse(conteneur.dossiers.pdf(orphelin).exists())
        // La vignette est un petit cache : elle reste (comme pour le retrait fait par la synchro).
        assertTrue(conteneur.dossiers.miniature(orphelin).exists())
        assertEquals(EtatsFichier.RETIRE, conteneur.base.fichiers().parSha(orphelin)!!.etat)
        assertFalse(copieRecue.exists())
        assertFalse(File(conteneur.dossiers.maj, "partitions-1.apk").exists())
        assertTrue("la mise à jour pas encore installée reste", File(conteneur.dossiers.maj, "partitions-2.apk").isFile)
        // Les partitions qui servent (favoris, setlist à venir, ouvertes récemment) restent.
        for (sha in DonneesEssai.PDF.values) assertTrue(conteneur.dossiers.pdf(sha).isFile)

        // Plus rien à libérer.
        assertTrue(gestion.apercu().vide)
    }

    @Test
    fun `rien n'est libere pendant une synchronisation`() = runBlocking {
        ajouterInutiles()
        assertTrue(MoteurSynchro.VERROU_GLOBAL.tryLock())
        try {
            gestion.liberer()
            fail("la synchronisation en cours aurait dû bloquer")
        } catch (e: SynchroEnCours) {
            assertEquals("Une synchronisation est en cours. Réessayez dans un instant.", e.message)
        } finally {
            MoteurSynchro.VERROU_GLOBAL.unlock()
        }
        assertTrue(conteneur.dossiers.pdf(orphelin).isFile)
    }

    // --- « Effacer les données de la tablette » ------------------------------------------------

    @Test
    fun `ce qui serait perdu est annonce avant d'effacer`() = runBlocking {
        val p = gestion.pertes()
        assertEquals(1, p.recuesNonEnvoyees)
        assertTrue(p.modifications >= 1)
        assertEquals(0, p.rejets)
        val texte = TextesTablette.pertes(p)
        assertTrue(texte, texte.contains("1 partition reçue n'a pas encore été envoyée au NAS : elle sera perdue."))
        assertTrue(texte, texte.endsWith("Synchronisez d'abord la tablette si vous le pouvez."))
        assertEquals(
            "Partitions, annotations et setlists seront effacées de la tablette ; il faudra la relier à nouveau. Ce qui est sur le NAS n'est pas touché.",
            TextesTablette.pertes(Pertes(0, 0, 0)),
        )
    }

    @Test
    fun `effacer les donnees vide la tablette mais garde les reglages de l'appareil`() = runBlocking {
        conteneur.coffre.enregistrer("jeton-essai")
        modifier { it.copy(profilEcran = ProfilEcran.EINK, profilEcranChoisi = true, perimetre = Perimetres.TOUT, styletSeulement = true, premierLancementTermine = true) }

        gestion.effacerTout()

        assertTrue(conteneur.depot.lignes().isEmpty())
        assertNull(conteneur.depot.etat().utilisateur)
        assertTrue(conteneur.base.envois().tous().isEmpty())
        assertTrue(conteneur.base.fichiers().tous().isEmpty())
        for (d in listOf(conteneur.dossiers.fichiers, conteneur.dossiers.envois, conteneur.dossiers.miniatures, conteneur.dossiers.maj)) {
            assertTrue(d.path, d.isDirectory && d.listFiles().isNullOrEmpty())
        }
        assertNull(conteneur.coffre.jeton())
        // Le premier lancement recommence ; les réglages propres à l'appareil restent (§12.3 règle 9).
        val r = conteneur.reglages.flux.first { !it.premierLancementTermine }
        assertEquals(ProfilEcran.EINK, r.profilEcran)
        assertTrue(r.profilEcranChoisi)
        assertEquals(Perimetres.TOUT, r.perimetre)
        assertTrue(r.styletSeulement)
        assertNull(r.appareilUuid)
    }

    // --- Textes --------------------------------------------------------------------------------

    @Test
    fun `textes du perimetre`() {
        assertEquals("Mes parties", TextesPerimetre.libelle(Perimetres.MES_PARTIES))
        assertEquals("Toute la bibliothèque", TextesPerimetre.libelle(Perimetres.TOUT))
        assertEquals("3 partitions · 2,5 Mo, dont 1,2 Mo à télécharger", TextesPerimetre.estimation(Estimation(5, 3, 2_500_000, 1_200_000)))
        assertEquals("1 partition · 850 ko", TextesPerimetre.estimation(Estimation(2, 1, 850_000, 0)))
        assertEquals("Aucune partition", TextesPerimetre.estimation(Estimation(0, 0, 0, 0)))
        assertEquals("Tous les instruments · 2,5 Mo", TextesPerimetre.detail(Perimetres.MES_ENSEMBLES, Estimation(5, 3, 2_500_000, 0)))
        assertNull("rien à préciser, rien de compté", TextesPerimetre.detail(Perimetres.TOUT, null))
        assertTrue(TextesPerimetre.placeInsuffisante(Estimation(1, 1, 0, 100_000_000), libre = 550_000_000))
        assertFalse(TextesPerimetre.placeInsuffisante(Estimation(1, 1, 0, 100_000_000), libre = 700_000_000))
    }

    @Test
    fun `textes de la liberation`() {
        assertEquals("Rien à retirer : tout ce qui est sur la tablette sert encore.", TextesTablette.liberation(Liberation()))
        assertTrue(TextesTablette.liberation(Liberation(gardeFou = true)).startsWith("Rien n'a été retiré : il faudrait retirer plus de la moitié"))
        assertEquals(
            // La taille est sur le bouton (« Libérer 1,3 Mo »).
            "2 partitions qui ne sont plus gardées, la copie d'1 partition reçue déjà rangée ou supprimée, l'ancienne mise à jour de l'appli. Vos annotations restent.",
            TextesTablette.liberation(Liberation(1_300_000, partitions = 2, recues = 1, miseAJour = 1)),
        )
    }

    @Test
    fun `valeur de chaque rubrique`() {
        val r = ReglagesAppareil(modePage = ModePage(ModePage.DEUX_PAGES), styletSeulement = true)
        fun valeur(rubrique: Rubrique, reglages: ReglagesAppareil = r) = valeurRubrique(rubrique, reglages, "1.0", octets = 412_000_000, libre = 12_500_000_000)
        assertEquals("Deux pages côte à côte", valeur(Rubrique.LECTURE))
        assertEquals("Stylet seulement", valeur(Rubrique.ANNOTATIONS))
        assertEquals("Doigt et stylet", valeur(Rubrique.ANNOTATIONS, r.copy(styletSeulement = false)))
        assertEquals("Ne pas déranger activé", valeur(Rubrique.SCENE))
        assertEquals("Comme l'appareil", valeur(Rubrique.APPARENCE))
        assertEquals("Liseuse", valeur(Rubrique.APPARENCE, r.copy(profilEcran = ProfilEcran.EINK)))
        assertEquals("Mes parties · 412 Mo", valeur(Rubrique.PERIMETRE))
        assertEquals("rien de reçu, rien à dire", "Mes parties", valeurRubrique(Rubrique.PERIMETRE, r, "1.0", octets = 0))
        assertEquals("12,5 Go libres", valeur(Rubrique.TABLETTE))
        assertEquals("Version 1.0", valeur(Rubrique.A_PROPOS))
        // La base les connaît, pas les réglages.
        assertNull(valeur(Rubrique.SYNCHRONISATION))
        assertNull(valeur(Rubrique.RECUES))
    }

    @Test
    fun `valeur du tourne-page - les gestes actives`() {
        fun valeur(r: ReglagesAppareil) = valeurRubrique(Rubrique.TOURNE_PAGE, r, "1.0")
        val r = ReglagesAppareil()
        val apprise = r.pedale.copy(affectations = mapOf(22 to ActionPedale.SUIVANTE))
        val sansToucher = r.copy(zones = r.zones.copy(actives = false))
        assertEquals("Toucher seulement", valeur(r))
        assertEquals("Toucher et pédale", valeur(r.copy(pedale = apprise)))
        assertEquals("Toucher, pédale et volume", valeur(r.copy(pedale = apprise.copy(volume = true))))
        assertEquals("Avec la pédale", valeur(sansToucher.copy(pedale = apprise)))
        assertEquals("Avec le volume", valeur(sansToucher.copy(pedale = r.pedale.copy(volume = true))))
        assertEquals("Aucun geste", valeur(sansToucher))
    }
}
