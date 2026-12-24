package fr.partitions.lecteur.imports

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RECUE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.noyau.modeles.ImportDistant
import fr.partitions.noyau.modeles.ReponseImport
import fr.partitions.noyau.modeles.ReponseImports
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.synchro.LigneLocale
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** L'envoi des reçues au NAS et leur suivi (§12.11), avec un NAS simulé. */
@RunWith(AndroidJUnit4::class)
class SuiviRecuesTest {
    private lateinit var essai: ConteneurEssai
    private val conteneur get() = essai.conteneur
    private val envois get() = conteneur.base.envois()
    private val nas = NasSimule()
    private val suivi by lazy { SuiviRecues(conteneur, nas) }
    private val partieRecue = uuid("partie:recue:valse")

    /** Le NAS : ce qu'il a reçu, ce qu'il répond. */
    class NasSimule : ApiImports {
        val recus = ArrayList<Triple<String, String, String?>>() // uuid, nom, uuid_partie
        val demandes = ArrayList<List<String>>()
        var erreur: Exception? = null
        val etats = LinkedHashMap<String, ImportDistant>()

        override fun envoyerImport(uuid: String, fichier: File, nom: String, typeMime: String, uuidPartie: String?): ReponseImport {
            erreur?.let { throw it }
            assertTrue("le fichier existe", fichier.isFile)
            recus += Triple(uuid, nom, uuidPartie)
            return ReponseImport(etats.getOrPut(uuid) { ImportDistant(uuid, "recu", nom) })
        }

        override fun imports(uuids: List<String>): ReponseImports {
            erreur?.let { throw it }
            demandes += uuids
            return ReponseImports(uuids.mapNotNull { etats[it] })
        }
    }

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun recue() = envois.parUuid(RECUE)!!

    private fun recues() = runBlocking { conteneur.bibliotheque.recues().first() }.map { it.uuid }

    /** Simule le tirage de la partie rangée (et, si `present`, le téléchargement de son PDF). */
    private fun tirerPartie(uuidPartie: String, present: Boolean) {
        val sha = DonneesEssai.PDF.getValue("reperes.pdf")
        val donnees = buildJsonObject {
            put("oeuvre", RADETZKY); put("type", "partie"); put("libelle", "Valse"); put("ordre", 99)
            put("fichier", buildJsonObject { put("sha256", sha); put("taille", 1000); put("nb_pages", 1) })
        }
        conteneur.depot.transaction { conteneur.depot.ecrire(LigneLocale(TypesObjet.PARTIE, uuidPartie, donnees, revisionBase = 999, donneesBase = donnees)) }
        if (!present) conteneur.base.fichiers().ecrire(FichierLocal(sha256 = sha, taille = 1000, etat = EtatsFichier.A_TELECHARGER))
    }

    @Test
    fun `une recue part au NAS avec son uuid et celui de sa partie`() {
        assertEquals(1, suivi.envoyer())
        assertEquals(listOf(Triple(RECUE, "Valse en la mineur.pdf", partieRecue)), nas.recus)
        val r = recue()
        assertEquals(EtatsEnvoi.ENVOYEE, r.etat)
        assertEquals("recu", r.etatNas)
        assertEquals("2026-12-21T18:00:00Z", r.envoyeLe)
        assertEquals("Envoyée au NAS, en cours d'analyse.", TextesRecues.etat(r).texte)
        assertEquals("rien à renvoyer", 0, suivi.envoyer())
        assertEquals(listOf(RECUE), recues())
    }

    @Test
    fun `NAS injoignable ou jeton refuse, rien ne bouge et on reessaiera`() {
        nas.erreur = NasInjoignable("Le NAS ne répond pas.")
        try {
            suivi.envoyer()
            fail("l'erreur doit arrêter la synchro")
        } catch (e: NasInjoignable) {
            // attendu
        }
        assertEquals(EtatsEnvoi.A_ENVOYER, recue().etat)
        assertEquals(1, recue().essais)
        assertTrue(TextesRecues.etat(recue()).texte.startsWith("Pas encore envoyée : le NAS n'a pas répondu"))
        nas.erreur = ErreurApi(401, "jeton_invalide")
        try {
            suivi.envoyer()
            fail()
        } catch (e: ErreurApi) {
            assertTrue(e.jetonRefuse)
        }
        assertEquals(EtatsEnvoi.A_ENVOYER, recue().etat)
        nas.erreur = null
        assertEquals(1, suivi.envoyer())
        assertEquals(EtatsEnvoi.ENVOYEE, recue().etat)
    }

    @Test
    fun `un fichier refuse par le NAS passe a revoir sans bloquer les autres`() {
        nas.erreur = ErreurApi(413, "fichier_trop_gros")
        assertEquals(0, suivi.envoyer())
        val r = recue()
        assertEquals(EtatsEnvoi.A_REVOIR, r.etat)
        assertTrue(r.message!!, r.message!!.startsWith("Le NAS a refusé ce fichier : "))
        assertTrue(TextesRecues.etat(r).aRegarder)
        assertEquals("elle reste dans Reçues", listOf(RECUE), recues())
    }

    @Test
    fun `en scene, l'envoi s'arrete avant le fichier suivant`() {
        assertEquals(0, suivi.envoyer { false })
        assertTrue(nas.recus.isEmpty())
    }

    @Test
    fun `une recue dont le fichier a disparu passe a revoir`() {
        File(conteneur.dossiers.racine, recue().chemin).delete()
        assertEquals(0, suivi.envoyer())
        assertEquals(EtatsEnvoi.A_REVOIR, recue().etat)
        assertTrue(recue().message!!.startsWith("Le fichier n'est plus sur la tablette"))
    }

    @Test
    fun `validee comme prevu, elle quitte Recues quand le PDF range est arrive`() {
        suivi.envoyer()
        nas.etats[RECUE] = ImportDistant(RECUE, "valide", oeuvres = listOf(RADETZKY), parties = listOf(partieRecue))
        suivi.suivre()
        assertEquals(EtatsEnvoi.ENVOYEE, recue().etat)
        assertEquals("valide", recue().etatNas)
        assertEquals(listOf(partieRecue), lireListe(recue().parties))
        assertTrue(TextesRecues.etat(recue()).texte.startsWith("Rangée sur le NAS"))
        // La partie est tirée, mais son PDF pas encore téléchargé : elle reste.
        tirerPartie(partieRecue, present = false)
        assertEquals(0, suivi.verifierRangees())
        assertEquals(listOf(RECUE), recues())
        // Le PDF arrive.
        val sha = DonneesEssai.PDF.getValue("reperes.pdf")
        conteneur.base.fichiers().ecrire(FichierLocal(sha256 = sha, taille = 1000, etat = EtatsFichier.PRESENT))
        assertEquals(1, suivi.verifierRangees())
        assertEquals(EtatsEnvoi.RANGEE, recue().etat)
        assertTrue(recues().isEmpty())
        assertTrue("plus suivie", suivi.partiesRecues().isEmpty())
    }

    @Test
    fun `rangee autrement, ecartee, doublon ou en erreur, elle reste avec un message`() {
        suivi.envoyer()
        val cas = listOf(
            ImportDistant(RECUE, "valide", parties = listOf(uuid("autre-1"), uuid("autre-2"))) to "Rangée sur le NAS en plusieurs parties",
            ImportDistant(RECUE, "ecarte", doublonParties = listOf(RADETZKY_CLARINETTE)) to "Déjà dans la bibliothèque",
            ImportDistant(RECUE, "ecarte") to "Écartée sur le NAS",
            ImportDistant(RECUE, "erreur") to "Le NAS n'a pas pu lire ce fichier",
        )
        for ((distant, debut) in cas) {
            nas.etats[RECUE] = distant
            suivi.suivre()
            val r = recue()
            assertEquals(distant.etat, EtatsEnvoi.A_REVOIR, r.etat)
            assertTrue(r.message!!, r.message!!.startsWith(debut))
            assertEquals(listOf(RECUE), recues())
        }
        // Le doublon mène à l'œuvre qui a déjà cette partition.
        nas.etats[RECUE] = ImportDistant(RECUE, "ecarte", doublonParties = listOf(RADETZKY_CLARINETTE))
        suivi.suivre()
        assertEquals(RADETZKY, runBlocking { Recues(conteneur).oeuvreDuDoublon(recue()) })
        // Un import repris puis validé normalement sur le NAS repart dans le bon sens.
        nas.etats[RECUE] = ImportDistant(RECUE, "a_verifier")
        suivi.suivre()
        assertEquals(EtatsEnvoi.ENVOYEE, recue().etat)
        assertNull(recue().message)
        assertEquals("Envoyée au NAS : elle attend d'être vérifiée sur la page Import du NAS.", TextesRecues.etat(recue()).texte)
    }

    @Test
    fun `inconnue du NAS apres une sauvegarde restauree, elle est renvoyee`() {
        suivi.envoyer()
        nas.etats.clear()
        suivi.suivre()
        assertEquals(EtatsEnvoi.A_ENVOYER, recue().etat)
        nas.recus.clear()
        assertEquals(1, suivi.envoyer())
        assertEquals(RECUE, nas.recus.single().first)
    }

    @Test
    fun `les parties toujours gardees sont celles des recues encore dans la liste, rangees par le NAS comprises`() {
        val modele = recue()
        val autres = listOf(uuid("partie:rangee-a"), uuid("partie:rangee-b"))
        val cas = mapOf(
            EtatsEnvoi.A_ENVOYER to true, EtatsEnvoi.ENVOYEE to true, EtatsEnvoi.A_REVOIR to true,
            EtatsEnvoi.RANGEE to false, EtatsEnvoi.SUPPRIMEE to false,
        )
        val liste = cas.keys.mapIndexed { i, etat ->
            modele.copy(uuid = uuid("import:etat:$i"), uuidPartie = uuid("partie:etat:$i"), etat = etat, parties = if (i == 2) "[\"${autres[0]}\",\"${autres[1]}\"]" else "[]")
        }
        val gardees = SuiviRecues.partiesRecues(liste)
        cas.keys.forEachIndexed { i, etat -> assertEquals(etat, cas.getValue(etat), uuid("partie:etat:$i") in gardees) }
        // Rangée autrement sur le NAS (plusieurs parties) : ses parties sont gardées aussi.
        assertTrue(gardees.containsAll(autres))
        assertEquals(5, gardees.size)
        // La synchro et l'estimation des réglages suivent la même règle.
        liste.forEach { envois.ecrire(it) }
        envois.ecrire(modele.copy(etat = EtatsEnvoi.SUPPRIMEE))
        assertEquals(gardees, PerimetreLocal(conteneur.base, conteneur.depot).partiesRecues())
    }

    @Test
    fun `le suivi demande au plus 200 imports a la fois`() {
        val modele = recue()
        repeat(250) { i ->
            envois.ecrire(modele.copy(uuid = uuid("import:$i"), uuidPartie = uuid("partie:$i"), etat = EtatsEnvoi.ENVOYEE, etatNas = "recu"))
        }
        suivi.suivre()
        assertEquals(listOf(200, 50), nas.demandes.map { it.size })
    }

    @Test
    fun `les annotations d'une recue attendent que sa partie existe sur la tablette`() {
        val annotation = runBlocking {
            conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Doux") })
        }
        assertTrue(suivi.enSuspens(annotation))
        assertEquals(setOf(partieRecue), suivi.partiesRecues())
        val ailleurs = runBlocking {
            conteneur.ecritures.creerAnnotation(RADETZKY_CLARINETTE, 0, "texte", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Fort") })
        }
        assertFalse(suivi.enSuspens(ailleurs))
        assertFalse("une suppression part toujours", suivi.enSuspens(annotation.copy(supprime = true)))
        tirerPartie(partieRecue, present = false)
        assertFalse("la partie est tirée : elle part", suivi.enSuspens(annotation))
    }

    @Test
    fun `supprimer une recue efface ses annotations, la retire des setlists et ne l'envoie plus`() {
        val gestion = Recues(conteneur)
        runBlocking {
            conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.1); put("y", 0.1); put("texte", "Respirer") })
            conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.2); put("y", 0.2); put("texte", "Lent") })
        }
        val r = recue()
        assertEquals(2, runBlocking { gestion.nombreAnnotations(r) })
        assertEquals("le concert du jour la contient", listOf(DonneesEssai.CONCERT_DU_JOUR), runBlocking { gestion.setlistsAvec(r) })
        assertEquals(
            "Vos 2 annotations sur cette partition seront effacées.\nElle sera retirée de la setlist où vous l'aviez ajoutée.\n" +
                "Elle n'a pas encore été envoyée au NAS : elle ne le sera pas. Le fichier reste sur la tablette jusqu'à « Libérer de la place » (Plus, Tablette).",
            TextesRecues.confirmation(r, 2, 1),
        )
        assertEquals(2, runBlocking { gestion.supprimer(RECUE) })
        assertEquals(EtatsEnvoi.SUPPRIMEE, recue().etat)
        assertTrue(recues().isEmpty())
        assertEquals(0, runBlocking { gestion.nombreAnnotations(r) })
        assertTrue(runBlocking { gestion.setlistsAvec(r) }.isEmpty())
        val setlist = runBlocking { conteneur.bibliotheque.setlist(DonneesEssai.CONCERT_DU_JOUR).first() }!!
        assertTrue(setlist.elements.none { it.import == RECUE })
        // Les suppressions des annotations partent au NAS (elles ne sont pas en suspens).
        val file = conteneur.depot.lignesEnAttente().filter { it.type == TypesObjet.ANNOTATION && it.supprime }
        assertEquals(2, file.size)
        assertTrue(file.none { suivi.enSuspens(it) })
        // Jamais envoyée : son fichier reste jusqu'à « Libérer de la place ».
        assertTrue(File(conteneur.dossiers.racine, r.chemin).isFile)
        assertEquals(0, suivi.envoyer())
        assertTrue(nas.recus.isEmpty())
    }

    @Test
    fun `supprimer une recue rangee sur le NAS dont le PDF n'est pas encore arrive garde ses annotations`() {
        val gestion = Recues(conteneur)
        val mes = runBlocking {
            listOf(
                conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.1); put("y", 0.1); put("texte", "Respirer") }),
                conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.2); put("y", 0.2); put("texte", "Lent") }),
            )
        }
        // Le NAS la range comme prévu ; la synchro tire la partie (même uuid) et envoie les annotations,
        // mais le PDF rangé n'arrive pas (tablette pleine, NAS éteint à 20 h…).
        suivi.envoyer()
        nas.etats[RECUE] = ImportDistant(RECUE, "valide", oeuvres = listOf(RADETZKY), parties = listOf(partieRecue))
        suivi.suivre()
        tirerPartie(partieRecue, present = false)
        assertEquals(0, suivi.verifierRangees())
        conteneur.depot.transaction {
            mes.forEachIndexed { i, a ->
                val l = conteneur.depot.ligne(a.uuid)!!
                conteneur.depot.ecrire(l.copy(revisionBase = 7000L + i, donneesBase = l.donnees, versionEnvoyee = l.versionLocale))
            }
        }
        assertTrue("les annotations sont parties au NAS", conteneur.depot.lignesEnAttente().none { l -> mes.any { it.uuid == l.uuid } })
        val r = recue()
        assertTrue(TextesRecues.etat(r).texte.startsWith("Rangée sur le NAS"))
        assertEquals(listOf(RECUE), recues())
        assertTrue(rangeeSurNas(r))

        assertEquals("rien ne sera effacé", 0, runBlocking { gestion.nombreAnnotations(r) })
        val texte = TextesRecues.confirmation(r, 0, 0)
        assertEquals(
            "Vos annotations restent sur la partition rangée dans la bibliothèque.\nLe fichier reste gardé sur le NAS.",
            texte,
        )
        assertEquals(0, runBlocking { gestion.supprimer(RECUE) })
        assertEquals(EtatsEnvoi.SUPPRIMEE, recue().etat)
        assertTrue(recues().isEmpty())
        // Les annotations restent sur la partie rangée ; aucune suppression ne part au NAS.
        assertEquals(2, runBlocking { conteneur.bibliotheque.annotations(partieRecue).first() }.size)
        assertTrue(conteneur.depot.lignesEnAttente().none { it.type == TypesObjet.ANNOTATION && it.supprime })
        assertTrue(mes.all { conteneur.depot.ligne(it.uuid)?.supprime == false })
    }

    @Test
    fun `l'annotation d'un autre compte n'est ni comptee ni supprimee avec la recue`() {
        val gestion = Recues(conteneur)
        runBlocking {
            conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.1); put("y", 0.1); put("texte", "Respirer") })
            conteneur.ecritures.creerAnnotation(partieRecue, 0, "texte", buildJsonObject { put("x", 0.2); put("y", 0.2); put("texte", "Lent") })
        }
        val autre = fr.partitions.lecteur.annotations.EssaiAnnotations.annotationRecue(
            conteneur, "sacha-recue", DonneesEssai.SACHA, partieRecue, 0, "texte",
            buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Sacha") },
        )
        val r = recue()
        assertFalse(rangeeSurNas(r))
        assertEquals("seulement les miennes", 2, runBlocking { gestion.nombreAnnotations(r) })
        assertEquals(2, runBlocking { gestion.supprimer(RECUE) })
        val ligne = conteneur.depot.ligne(autre)!!
        assertFalse("celle de l'autre compte n'est pas touchée", ligne.supprime)
        assertFalse(ligne.enAttente)
        assertEquals(2, conteneur.depot.lignesEnAttente().count { it.type == TypesObjet.ANNOTATION && it.supprime })
    }

    @Test
    fun `une recue rangee, ou validee avec sa partie, est rangee sur le NAS, pas une rangee autrement`() {
        val r = recue()
        val parties = "[\"$partieRecue\"]"
        assertFalse(rangeeSurNas(r))
        assertTrue(rangeeSurNas(r.copy(etat = EtatsEnvoi.RANGEE)))
        assertTrue(rangeeSurNas(r.copy(etat = EtatsEnvoi.ENVOYEE, etatNas = "valide", parties = parties)))
        assertFalse(rangeeSurNas(r.copy(etat = EtatsEnvoi.ENVOYEE, etatNas = "a_verifier", parties = parties)))
        assertFalse("rangée autrement", rangeeSurNas(r.copy(etat = EtatsEnvoi.A_REVOIR, etatNas = "valide", parties = "[\"${uuid("autre-1")}\"]")))
        assertEquals(
            "Vos annotations restent sur la partition rangée dans la bibliothèque.\nElle sera retirée de la setlist où vous l'aviez ajoutée.\nLe fichier reste gardé sur le NAS.",
            TextesRecues.confirmation(r.copy(etat = EtatsEnvoi.ENVOYEE, etatNas = "valide", parties = parties, envoyeLe = "2026-12-21T18:00:00Z"), 0, 1),
        )
    }

    @Test
    fun `supprimer une recue deja envoyee efface sa copie`() {
        suivi.envoyer()
        val r = recue()
        assertEquals(0, runBlocking { Recues(conteneur).supprimer(RECUE) })
        assertFalse(File(conteneur.dossiers.racine, r.chemin).exists())
        assertEquals(
            "Vous n'avez fait aucune annotation sur cette partition.\nLe fichier reste gardé sur le NAS.",
            TextesRecues.confirmation(r, 0, 0),
        )
    }

    @Test
    fun `ajouter une recue a une setlist, une seule fois`() {
        val gestion = Recues(conteneur)
        val fete = uuid("setlist:fete-musique")
        assertTrue(runBlocking { gestion.ajouterASetlist(recue(), fete) })
        assertFalse("déjà dedans", runBlocking { gestion.ajouterASetlist(recue(), fete) })
        val setlist = runBlocking { conteneur.bibliotheque.setlist(fete).first() }!!
        val element = setlist.elements.last()
        assertEquals("fichier", element.type)
        assertEquals(RECUE, element.import)
        assertEquals("Valse en la mineur (reçue)", element.titre)
        assertEquals("e4", element.cle)
        assertNotNull("la modification attend d'être envoyée", conteneur.depot.lignesEnAttente().singleOrNull { it.uuid == fete })
    }

    @Test
    fun `cles d'element et tailles lisibles`() {
        fun e(cle: String) = fr.partitions.noyau.modeles.ElementSetlist(cle, "pause")
        assertEquals("e1", nouvelleCle(emptyList()))
        assertEquals("e3", nouvelleCle(listOf(e("e1"), e("e2"))))
        assertEquals("e8", nouvelleCle(listOf(e("x"), e("e7"))))
        assertEquals("850 ko", TextesRecues.taille(850_000))
        assertEquals("2,4 Mo", TextesRecues.taille(2_400_000))
        assertEquals("412 Mo", TextesRecues.taille(412_300_000))
        assertEquals("12 octets", TextesRecues.taille(12))
    }

    @Test
    fun `etats d'une recue en mots`() {
        val base = EnvoiImport(uuid = "u", uuidPartie = "p", nom = "a.pdf", typeMime = "application/pdf", taille = 1, sha256 = "s", chemin = "envois/u.pdf", creeLe = "2026-12-21T18:00:00Z")
        assertEquals("Pas encore envoyée au NAS : elle partira à la prochaine synchronisation.", TextesRecues.etat(base).texte)
        assertFalse(TextesRecues.etat(base).aRegarder)
        assertEquals("Rangée dans la bibliothèque.", TextesRecues.etat(base.copy(etat = EtatsEnvoi.RANGEE)).texte)
        assertEquals("Écartée.", TextesRecues.etat(base.copy(etat = EtatsEnvoi.A_REVOIR, message = "Écartée.")).texte)
        assertEquals("a", base.titre)
        assertEquals("Concerto op.3", base.copy(nom = "Concerto op.3").titre)
        assertEquals("IMG_0042", base.copy(nom = "IMG_0042.HEIC").titre)
    }
}
