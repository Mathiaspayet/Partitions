package fr.partitions.lecteur.imports

import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.lecteur.essai.PdfEssai
import fr.partitions.noyau.Contrats
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.IOException
import java.nio.file.Files

/** La réception d'une partition sur la tablette (§12.11) : copie, type, PDF d'affichage, EnvoiImport. */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ReceptionTest {
    private val essai = ConteneurEssai.creer()
    private val conteneur get() = essai.conteneur
    private val temporaire: File = Files.createTempDirectory("recues").toFile()

    @After
    fun fermer() {
        essai.fermer()
        temporaire.deleteRecursively()
    }

    /** Une image d'essai de src/test/resources/recues (fabriquées par generer_images.py). */
    private fun ressource(nom: String): File {
        val f = File(temporaire, nom)
        javaClass.getResourceAsStream("/recues/$nom")!!.use { entree -> f.outputStream().use { entree.copyTo(it) } }
        return f
    }

    private fun contrat(nom: String) = File(Contrats.dossier, "pdf/$nom")

    private fun recevoir(vararg sources: SourceRecue, decodeur: DecodeurImage = DecodeurImageAndroid) =
        runBlocking { Reception(conteneur, decodeur).recevoir(sources.toList()) }

    private fun fichier(chemin: String) = File(conteneur.dossiers.racine, chemin)

    private fun texte(f: File) = String(f.readBytes(), Charsets.ISO_8859_1)

    @Test
    fun `un PDF recu est copie tel quel, lisible tout de suite, et attend d'etre envoye`() {
        val source = contrat("partie-essai.pdf")
        val bilan = recevoir(SourceRecue.depuisFichier(source, "Marche de Radetzky - clarinette.pdf"))
        assertTrue(bilan.refus.isEmpty())
        val envoi = bilan.recues.single()
        assertEquals(envoi, conteneur.base.envois().parUuid(envoi.uuid))
        assertEquals("Marche de Radetzky - clarinette.pdf", envoi.nom)
        assertEquals("Marche de Radetzky - clarinette", envoi.titre)
        assertEquals("application/pdf", envoi.typeMime)
        assertEquals(EtatsEnvoi.A_ENVOYER, envoi.etat)
        assertEquals("envois/${envoi.uuid}.pdf", envoi.chemin)
        assertNull("un PDF s'affiche lui-même", envoi.cheminAffichage)
        assertEquals(PdfEssai.nbPages("partie-essai.pdf"), envoi.nbPages)
        assertEquals(source.length(), envoi.taille)
        assertEquals(MoteurPdfImages.empreinte(source), envoi.sha256)
        assertNotNull(envoi.uuidPartie)
        assertNotEquals(envoi.uuid, envoi.uuidPartie)
        assertEquals("2026-12-21T18:00:00Z", envoi.creeLe)
        assertArrayEquals("copie à l'identique", source.readBytes(), fichier(envoi.chemin).readBytes())
        assertTrue(envoi.lisibleSurTablette)
        assertEquals(fichier(envoi.chemin), Recues(conteneur).fichierAffichage(envoi))
        assertEquals("aucun fichier provisoire", listOf("${envoi.uuid}.pdf"), conteneur.dossiers.envois.list()!!.toList())
        // Elle apparaît aussitôt dans « Reçues ».
        assertEquals(listOf(envoi.uuid), runBlocking { conteneur.bibliotheque.recues().first() }.map { it.uuid })
    }

    @Test
    fun `une photo JPEG tournee par son EXIF garde son original et recoit un PDF d'affichage tourne`() {
        val photo = ressource("photo-exif6.jpg")
        val envoi = recevoir(SourceRecue.depuisFichier(photo, "Partition.jpg")).recues.single()
        assertEquals("image/jpeg", envoi.typeMime)
        assertEquals("envois/${envoi.uuid}.jpg", envoi.chemin)
        assertArrayEquals("l'original part au NAS sans changement", photo.readBytes(), fichier(envoi.chemin).readBytes())
        assertEquals("envois/${envoi.uuid}-affichage.pdf", envoi.cheminAffichage)
        assertEquals(1, envoi.nbPages)
        val pdf = texte(fichier(envoi.cheminAffichage!!))
        assertTrue(pdf.startsWith("%PDF-1.4"))
        assertTrue(pdf.trimEnd().endsWith("%%EOF"))
        // 160 x 100 pixels à 150 points par pouce = 76,8 x 48 points ; orientation EXIF 6 = /Rotate 90.
        assertTrue(pdf, "/MediaBox [0 0 76.8 48]" in pdf)
        assertTrue("/Rotate 90" in pdf)
        assertTrue("/Filter /DCTDecode" in pdf)
        assertTrue("/ColorSpace /DeviceRGB" in pdf)
        // Le JPEG est inséré tel quel (sans perte) dans le PDF d'affichage.
        assertTrue(texte(photo) in pdf)
        assertEquals(fichier(envoi.cheminAffichage!!), Recues(conteneur).fichierAffichage(envoi))
    }

    @Test
    fun `les orientations EXIF donnent la bonne rotation`() {
        assertEquals(listOf(0, 0, 0, 180, 180, 90, 90, 270, 270, 0), (0..9).map { PdfAffichage.rotationExif(it) })
        val infos = PdfAffichage.lireJpeg(ressource("photo-gris.jpg").inputStream())
        assertEquals(120, infos.largeur)
        assertEquals(90, infos.hauteur)
        assertEquals(1, infos.composantes)
    }

    @Test
    fun `une photo HEIC est gardee telle quelle et affichee par un PDF fabrique`() {
        val photo = ressource("photo.heic")
        val decodeur = DecodeurImage { f, type ->
            assertEquals(TypeRecu.HEIC, type)
            assertTrue(f.name.endsWith(".heic"))
            Bitmap.createBitmap(80, 120, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.GREEN) }
        }
        val envoi = recevoir(SourceRecue.depuisFichier(photo, "IMG_0042.HEIC"), decodeur = decodeur).recues.single()
        assertEquals("image/heic", envoi.typeMime)
        assertEquals("envois/${envoi.uuid}.heic", envoi.chemin)
        assertArrayEquals(photo.readBytes(), fichier(envoi.chemin).readBytes())
        val pdf = texte(fichier(envoi.cheminAffichage!!))
        assertTrue(pdf, "/MediaBox [0 0 60 90]" in pdf) // 80 x 120 pixels à 96 points par pouce
        assertFalse("déjà tournée au décodage", "/Rotate" in pdf)
        assertEquals(1, envoi.nbPages)
    }

    @Test
    fun `une photo que la tablette ne sait pas decoder est quand meme recue pour le NAS`() {
        val envoi = recevoir(SourceRecue.depuisFichier(ressource("photo.heic")), decodeur = { _, _ -> null }).recues.single()
        assertNull(envoi.cheminAffichage)
        assertEquals(0, envoi.nbPages)
        assertFalse(envoi.lisibleSurTablette)
        assertNull(Recues(conteneur).fichierAffichage(envoi))
        assertEquals(EtatsEnvoi.A_ENVOYER, envoi.etat)
    }

    @Test
    fun `une image PNG transparente est posee sur fond blanc`() {
        val envoi = recevoir(SourceRecue.depuisFichier(ressource("dessin.png"))).recues.single()
        assertEquals("image/png", envoi.typeMime)
        assertEquals("dessin.png", envoi.nom)
        val pdf = texte(fichier(envoi.cheminAffichage!!))
        assertTrue(pdf, "/MediaBox [0 0 67.5 45]" in pdf) // 90 x 60 pixels à 96 points par pouce
        assertTrue("/DCTDecode" in pdf)
    }

    @Test
    fun `les fichiers refuses ne laissent rien derriere eux`() {
        val vide = File(temporaire, "vide.pdf").apply { writeBytes(ByteArray(0)) }
        val texte = File(temporaire, "notes.txt").apply { writeText("Do ré mi") }
        val illisible = SourceRecue("perdu.pdf", "application/pdf") { throw IOException("autorisation perdue") }
        val bilan = recevoir(
            SourceRecue.depuisFichier(ressource("anime.gif")),
            SourceRecue.depuisFichier(vide),
            SourceRecue.depuisFichier(texte, typeAnnonce = "application/pdf"),
            illisible,
            SourceRecue.depuisFichier(contrat("partie-essai.pdf")),
        )
        assertEquals(
            listOf(
                BilanReception.Refus("anime.gif", MotifRefus.TYPE),
                BilanReception.Refus("vide.pdf", MotifRefus.VIDE),
                BilanReception.Refus("notes.txt", MotifRefus.TYPE),
                BilanReception.Refus("perdu.pdf", MotifRefus.ILLISIBLE),
            ),
            bilan.refus,
        )
        assertEquals("les autres fichiers passent quand même", 1, bilan.recues.size)
        assertEquals(1, conteneur.base.envois().tous().size)
        assertEquals(listOf("${bilan.recues.single().uuid}.pdf"), conteneur.dossiers.envois.list()!!.toList())
    }

    @Test
    fun `le meme fichier n'est pas recu deux fois, sauf apres suppression`() {
        val source = contrat("tailles-mixtes.pdf")
        val premier = recevoir(SourceRecue.depuisFichier(source)).recues.single()
        val second = recevoir(SourceRecue.depuisFichier(source, "copie.pdf"))
        assertEquals(listOf(BilanReception.Refus("copie.pdf", MotifRefus.DEJA_RECUE)), second.refus)
        runBlocking { Recues(conteneur).supprimer(premier.uuid) }
        assertEquals(1, recevoir(SourceRecue.depuisFichier(source)).recues.size)
    }

    @Test
    fun `le meme fichier qu'une recue deja rangee - refus qui parle de la bibliotheque, pas des partitions recues`() {
        // En janvier, la valse reçue (reperes.pdf) a été rangée dans l'œuvre « Marche de Radetzky » et a
        // quitté la liste. En mars, le chef renvoie le même PDF.
        DonneesEssai.remplir(conteneur)
        val recue = conteneur.base.envois().parUuid(DonneesEssai.RECUE)!!
        conteneur.base.envois().ecrire(
            recue.copy(etat = EtatsEnvoi.RANGEE, etatNas = "valide", oeuvres = "[\"${DonneesEssai.RADETZKY}\"]", parties = "[\"${recue.uuidPartie}\"]"),
        )
        assertTrue("elle n'est plus dans la liste", runBlocking { conteneur.bibliotheque.recues().first() }.isEmpty())

        val bilan = recevoir(SourceRecue.depuisFichier(contrat("reperes.pdf"), "Valse (renvoi du chef).pdf"))
        val refus = bilan.refus.single()
        assertEquals(MotifRefus.DEJA_RANGEE, refus.motif)
        assertEquals("Marche de Radetzky", refus.oeuvre)
        assertEquals(
            "« Valse (renvoi du chef).pdf » a déjà été reçue et rangée dans la bibliothèque : retrouvez-la dans l'œuvre « Marche de Radetzky ».",
            TextesRecues.refus(refus),
        )
        assertTrue(bilan.recues.isEmpty())
        assertTrue("aucune copie de plus", conteneur.dossiers.envois.list()!!.none { it.endsWith(".reception") })
    }

    @Test
    fun `textes des refus - deja recue, deja rangee avec ou sans oeuvre sur la tablette`() {
        assertEquals("« a.pdf » est déjà dans les partitions reçues.", TextesRecues.refus(BilanReception.Refus("a.pdf", MotifRefus.DEJA_RECUE)))
        assertEquals(
            "« a.pdf » a déjà été reçue et rangée dans la bibliothèque : retrouvez-la dans l'œuvre « Valse ».",
            TextesRecues.refus(BilanReception.Refus("a.pdf", MotifRefus.DEJA_RANGEE, "Valse")),
        )
        assertEquals(
            "« a.pdf » a déjà été reçue et rangée dans la bibliothèque : retrouvez-la dans la Bibliothèque.",
            TextesRecues.refus(BilanReception.Refus("a.pdf", MotifRefus.DEJA_RANGEE)),
        )
    }

    @Test
    fun `un PDF que la tablette ne sait pas ouvrir est garde pour le NAS`() {
        val abime = File(temporaire, "protege.pdf").apply { writeText("%PDF-1.7\n% chiffré\n%%EOF\n") }
        val envoi = recevoir(SourceRecue.depuisFichier(abime)).recues.single()
        assertEquals(0, envoi.nbPages)
        assertFalse(envoi.lisibleSurTablette)
        assertEquals(EtatsEnvoi.A_ENVOYER, envoi.etat)
    }

    @Test
    fun `noms nettoyes et adresse de fichier lue`() {
        assertEquals("x.pdf", Reception.nettoyerNom("../../dossier/x.pdf", TypeRecu.PDF))
        assertEquals("Partition reçue.pdf", Reception.nettoyerNom(null, TypeRecu.PDF))
        assertEquals("Partition reçue.jpg", Reception.nettoyerNom("  ", TypeRecu.JPEG))
        assertEquals("Valse", Reception.nettoyerNom("Val\u0000se", null))
        val source = SourceRecue.depuisUri(ApplicationProvider.getApplicationContext(), Uri.fromFile(contrat("reperes.pdf")))
        assertEquals("reperes.pdf", source.nom)
        // reperes.pdf est déjà la reçue des données d'essai.
        DonneesEssai.remplir(conteneur)
        assertEquals(MotifRefus.DEJA_RECUE, recevoir(source).refus.single().motif)
    }

    @Test
    fun `types reconnus aux premiers octets`() {
        fun type(vararg octets: Int) = TypeRecu.detecter(ByteArray(octets.size) { octets[it].toByte() }, octets.size)
        assertEquals(TypeRecu.JPEG, type(0xFF, 0xD8, 0xFF, 0xE0))
        assertEquals(TypeRecu.PNG, type(0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
        assertEquals(TypeRecu.PDF, TypeRecu.detecter("%PDF-1.4".toByteArray(), 8))
        assertEquals(TypeRecu.PDF, TypeRecu.detecter("\r\n%PDF-1.4".toByteArray(), 10))
        val heic = ByteArray(32).also { "ftypmif1".toByteArray().copyInto(it, 4) }
        assertEquals(TypeRecu.HEIC, TypeRecu.detecter(heic, 32))
        val mp4 = ByteArray(32).also { "ftypisom".toByteArray().copyInto(it, 4) }
        assertNull(TypeRecu.detecter(mp4, 32))
        assertNull(TypeRecu.detecter("GIF89a".toByteArray(), 6))
    }
}
