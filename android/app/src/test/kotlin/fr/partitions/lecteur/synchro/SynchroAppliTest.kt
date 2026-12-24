package fr.partitions.lecteur.synchro

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.appairage.ServiceAppairage
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.OuverturePartie
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.ui.etat.MessagesEtat
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.OutilsJson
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
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.time.Duration
import java.time.LocalDate
import java.time.ZoneId

/**
 * La synchro de l'appli de bout en bout, contre un faux NAS HTTP (MockWebServer + NAS simulé du noyau)
 * et la vraie base Room (DepotRoom) : appairage, synchro complète, reprise d'un téléchargement coupé,
 * 401 (rien n'est effacé), 426, place insuffisante, retrait avec ses protections, « Libérer de la
 * place », partitions reçues, mise à jour de l'appli, effacement des données, mode scène.
 */
@RunWith(AndroidJUnit4::class)
class SynchroAppliTest {
    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(horloges = horloges)
    private val c get() = essai.conteneur
    private val nas = FauxNas(horloges.maintenant)
    private val aujourdHui: LocalDate = LocalDate.ofInstant(horloges.maintenant, ZoneId.systemDefault())
    private val orchestrateur get() = c.declencheursSynchro.orchestrateur

    @Before
    fun brancher() = nas.brancher(c)

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    private fun appairer(adresse: String = nas.adresse(), code: String = "abcd-2345") =
        runBlocking { c.declencheursSynchro.appairage.appairer(adresse, code) }

    private fun synchroniser(): ResultatSynchro = runBlocking { orchestrateur.synchroniser() }

    private fun regler(perimetre: String, inclure: Boolean = true) =
        runBlocking { c.reglages.modifier { it.copy(perimetre = perimetre, inclureAutreCompte = inclure) } }

    /** L'empreinte du PDF d'une partie, d'après la base de la tablette. */
    private fun shaDe(partie: String): String {
        val fichier = c.depot.ligne(partie)!!.donnees["fichier"] as kotlinx.serialization.json.JsonObject
        return (fichier["sha256"] as kotlinx.serialization.json.JsonPrimitive).content
    }

    private fun present(partie: String): Boolean {
        val sha = shaDe(partie)
        val f = c.dossiers.pdf(sha)
        return f.isFile && FauxNas.sha256(f) == sha && c.base.fichiers().parSha(sha)?.etat == EtatsFichier.PRESENT
    }

    private fun dessin() = buildJsonObject { put("x", 0.5); put("y", 0.2); put("texte", "Respirer ici"); put("taille", 0.025); put("couleur", "#000000") }

    @Test
    fun `appairage puis synchronisation complete`() {
        nas.remplir(aujourdHui)
        val r = appairer(nas.adresse().removePrefix("http://"))
        assertEquals(ServiceAppairage.Resultat.Reussi("Camille", "Tablette de Camille"), r)
        assertEquals(nas.jeton, c.coffre.jeton())
        assertEquals(FauxNas.UTILISATEUR, c.depot.etat().utilisateur)
        assertTrue(nas.adresse() in c.depot.etat().adresses)
        assertEquals(nas.appareil, runBlocking { c.reglages.actuels().appareilUuid })

        val resultat = synchroniser()
        assertEquals(IssueSynchro.TERMINEE, resultat.issue)
        assertEquals(0, resultat.fichiersManquants)
        assertNotNull(c.depot.etat().derniereSynchro)
        // Mes parties + celles de l'autre compte (réglage par défaut) : les 10 PDF, vérifiés.
        for (n in 1..5) for (instrument in listOf("clarinette", "trompette")) {
            assertTrue("partie $n $instrument", present(FauxNas.partie(n, instrument)))
            assertTrue(c.dossiers.miniatureTitre(shaDe(FauxNas.partie(n, instrument))).isFile)
        }
        // L'état de la tablette est parti au NAS (PATCH /moi), le journal aussi.
        val moi = nas.modificationsMoi.last()
        assertEquals("1", moi.versionApp)
        assertEquals(0, moi.etat!!.fichiersManquants)
        assertEquals(listOf(FauxNas.SETLIST), moi.etat!!.setlists.map { it.uuid })
        assertTrue(nas.journaux.flatMap { it.evenements }.any { it.message.startsWith("Tablette reliée au NAS") })
        assertTrue(c.base.journal().aEnvoyer(10).isEmpty())
        // Le jeton ne part qu'après la preuve d'identité du NAS (adresse http).
        assertEquals("/identite", nas.chemins().first { it != "/appairage" })

        // Une annotation faite sur la tablette part à la synchro suivante.
        val annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin()) }
        assertEquals(1, runBlocking { orchestrateur.enAttente() }.file)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertTrue(annotation.uuid in nas.serveur.objets)
        assertFalse(c.depot.ligne(annotation.uuid)!!.enAttente)
        assertEquals(0, runBlocking { orchestrateur.enAttente() }.file)
    }

    @Test
    fun `miniatures - le haut de la premiere page montree, redemande seulement si ce reglage change`() {
        nas.remplir(aujourdHui)
        appairer()
        fun demandees(synchro: () -> Unit): List<String> {
            val avant = nas.requetes.size
            synchro()
            return nas.requetes.drop(avant).map { it.url }.filter { "/pages/" in it.encodedPath }.map { it.encodedPath.substringAfter("/fichiers/") + "?" + it.query }
        }
        val partie = FauxNas.partie(1, "clarinette")
        val premiere = demandees { synchroniser() }
        val sha = shaDe(partie)
        assertEquals("une par PDF, jamais la page entière", 10, premiere.size)
        assertTrue(premiere.toString(), "$sha/pages/0.jpg?cadre=titre" in premiere && premiere.all { it.endsWith("?cadre=titre") })
        assertEquals("les écrans ouverts se redessinent", 1, c.dossiers.miniaturesPosees.value)
        assertEquals(emptyList<String>(), demandees { synchroniser() })

        // Tournée d'un quart de tour, puis une autre page en premier : l'image de cette partie seule est refaite.
        runBlocking { c.ecritures.modifierPages(partie, mapOf(0 to buildJsonObject { put("rotation", 90) })) }
        assertEquals(listOf("$sha/pages/0.jpg?cadre=titre&rotation=90"), demandees { synchroniser() })
        assertEquals(emptyList<String>(), demandees { synchroniser() })

        // Le NAS n'arrive pas à la faire : l'ancienne reste à l'écran, et on redemande la fois suivante.
        nas.sansMiniatures = true
        runBlocking { c.ecritures.modifierPages(partie, mapOf(0 to buildJsonObject { put("rotation", 0) })) }
        assertEquals(1, demandees { assertEquals(IssueSynchro.TERMINEE, synchroniser().issue) }.size)
        assertTrue(c.dossiers.miniatureTitre(sha).isFile)
        nas.sansMiniatures = false
        assertEquals(listOf("$sha/pages/0.jpg?cadre=titre"), demandees { synchroniser() })
        assertEquals("ni reste ni fichier à moitié écrit", emptyList<String>(), c.dossiers.miniatures.list().orEmpty().filter { it.endsWith(".partiel") })
    }

    @Test
    fun `relie hors de la maison, la premiere synchro passe par https puis l adresse de la maison revient`() {
        nas.remplir(aujourdHui)
        val https = "https://partitions.exemple.fr"
        nas.adresseHttps = https
        nas.codeDistant = "ABCDEFGHJKMNPQRS"
        nas.maisonHorsDePortee = true
        assertTrue(appairer(https, "ABCD-EFGH-JKMN-PQRS") is ServiceAppairage.Resultat.Reussi)
        assertEquals("une seule adresse après l'appairage", listOf(https), c.depot.etat().adresses)

        // Première synchro, PDF compris, par la seule adresse https : aucune preuve d'identité à demander.
        val premiere = synchroniser()
        assertEquals(premiere.message, IssueSynchro.TERMINEE, premiere.issue)
        assertEquals(0, premiere.fichiersManquants)
        for (n in 1..5) assertTrue(present(FauxNas.partie(n, "clarinette")))
        assertEquals(setOf("https://partitions.exemple.fr:443"), nas.essais.toSet())
        assertFalse("/identite" in nas.chemins())
        assertEquals("GET /moi a rendu l'adresse de la maison", listOf(nas.adresse(), https), c.depot.etat().adresses)

        // De retour à la maison (un quart d'heure plus tard, ou sur un autre réseau) : l'adresse locale sert la première,
        // après la preuve d'identité du NAS.
        nas.maisonHorsDePortee = false
        nas.brancher(c) // client neuf : comme après un changement de réseau, plus d'adresse active
        val avant = nas.essais.size
        val demandes = nas.requetes.size
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertEquals(setOf(nas.adresse()), nas.essais.drop(avant).toSet())
        assertEquals("/api/v1/identite", nas.requetes[demandes].url.encodedPath)

        // Et de nouveau dehors : l'adresse locale ne répond plus, l'https prend le relais.
        nas.maisonHorsDePortee = true
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
    }

    @Test
    fun `une panne imprevue ne ferme pas l appli - notee au NAS, dite a l ecran, reprise ensuite`() {
        nas.remplir(aujourdHui)
        appairer()
        val placeLibre = c.declencheursSynchro.placeLibre
        // Une fonction absente de cette version d'Android, au milieu de la synchro.
        c.declencheursSynchro.placeLibre = { throw NoSuchMethodError("fonction absente") }
        val r = synchroniser()
        assertEquals(IssueSynchro.ERREUR, r.issue)
        assertEquals(OrchestrateurSynchro.TEXTE_PANNE, r.message)
        assertEquals(r, orchestrateur.dernier.value)
        assertFalse("le verrou est rendu", orchestrateur.occupee)
        assertFalse(orchestrateur.progression.value.enCours)
        val note = nas.journaux.flatMap { it.evenements }.single { it.niveau == "erreur" }
        assertTrue(note.message, note.message.startsWith("Synchronisation : panne imprévue") && "NoSuchMethodError (fonction absente)" in note.message)

        // La vérification de la mise à jour, après la synchro : pareil.
        c.declencheursSynchro.placeLibre = placeLibre
        orchestrateur.apresSynchro = { throw NoSuchMethodError("autre fonction absente") }
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        orchestrateur.apresSynchro = null
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertTrue(nas.journaux.flatMap { it.evenements }.any { it.message.startsWith("Vérification de la mise à jour : panne imprévue") })
        assertTrue("rien n'a été perdu : les PDF arrivent à la synchro suivante", present(FauxNas.partie(1, "clarinette")))
    }

    @Test
    fun `un telechargement coupe reprend la ou il s est arrete`() {
        nas.remplir(aujourdHui)
        appairer()
        // On récupère l'empreinte côté NAS (la tablette ne connaît pas encore les parties).
        val sha = nas.serveur.objets.getValue(FauxNas.partie(1, "clarinette")).donnees["fichier"]!!
            .let { (it as kotlinx.serialization.json.JsonObject)["sha256"] as kotlinx.serialization.json.JsonPrimitive }.content
        nas.coupures[sha] = 10_000

        val premier = synchroniser()
        assertEquals(IssueSynchro.TERMINEE, premier.issue)
        assertTrue(premier.fichiersManquants > 0)
        val partiel = File(c.dossiers.fichiers, "$sha.partiel")
        assertEquals(10_000L, partiel.length())
        assertFalse(c.dossiers.pdf(sha).exists())
        assertTrue(nas.journaux.flatMap { it.evenements }.any { it.message.startsWith("Téléchargement interrompu") })

        nas.requetes.clear()
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        val reprise = nas.requetes.first { it.url.encodedPath == "/api/v1/fichiers/$sha" }
        assertEquals("bytes=10000-", reprise.headers["Range"])
        assertEquals("\"$sha\"", reprise.headers["If-Range"])
        assertTrue(present(FauxNas.partie(1, "clarinette")))
        assertFalse(partiel.exists())
    }

    @Test
    fun `un 401 n efface rien et un nouvel appairage reprend tout`() {
        nas.remplir(aujourdHui)
        appairer()
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        val annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(2, "clarinette"), 1, "texte", dessin()) }
        val lignesAvant = c.depot.lignes().size
        val fichiersAvant = c.dossiers.fichiers.listFiles()!!.map { it.name }.toSet()

        nas.jetonRefuse = true
        val r = synchroniser()
        assertEquals(IssueSynchro.JETON_REFUSE, r.issue)
        assertEquals(OrchestrateurSynchro.TEXTE_JETON_REFUSE, r.message)
        // Rien n'est effacé : lignes, annotation en attente, PDF, jeton.
        assertEquals(lignesAvant, c.depot.lignes().size)
        assertTrue(c.depot.ligne(annotation.uuid)!!.enAttente)
        assertEquals(fichiersAvant, c.dossiers.fichiers.listFiles()!!.map { it.name }.toSet())
        assertNotNull(c.coffre.jeton())
        assertTrue(c.depot.etat().jetonRefuse)
        val message = MessagesEtat.principal(SituationSynchro(c.depot.etat(), jetonPresent = true))
        assertEquals("Tablette déconnectée du NAS : reliez-la de nouveau.", message!!.texte)
        assertEquals("Relier de nouveau", message.action)

        // Ré-appairage (nouveau jeton) : tout est gardé, l'annotation part.
        nas.jetonRefuse = false
        nas.jeton = "nouveau-jeton-" + "fedcba9876543210".repeat(2)
        assertTrue(appairer() is ServiceAppairage.Resultat.Reussi)
        assertFalse(c.depot.etat().jetonRefuse)
        assertTrue(c.depot.ligne(annotation.uuid)!!.enAttente)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertTrue(annotation.uuid in nas.serveur.objets)
        assertEquals(fichiersAvant, c.dossiers.fichiers.listFiles()!!.map { it.name }.toSet())
    }

    @Test
    fun `une version trop ancienne suspend la synchro sans rien effacer`() {
        nas.remplir(aujourdHui)
        appairer()
        nas.versionMinimale = 5
        val r = synchroniser()
        assertEquals(IssueSynchro.MAJ_REQUISE, r.issue)
        assertTrue(c.depot.etat().majRequise)
        assertTrue(nas.chemins().none { it == "/synchro" })
        // Le journal, lui, part quand même (autorisé avec une vieille version).
        assertTrue("/journal" in nas.chemins())
        assertEquals(MessagesEtat.TEXTE_MAJ_REQUISE, MessagesEtat.principal(SituationSynchro(c.depot.etat(), jetonPresent = true))!!.texte)

        nas.versionMinimale = null
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertFalse(c.depot.etat().majRequise)
    }

    @Test
    fun `place insuffisante, puis de la place`() {
        nas.remplir(aujourdHui)
        appairer()
        c.declencheursSynchro.placeLibre = { 100_000_000L } // sous la marge de 500 Mo
        val r = synchroniser()
        assertEquals(IssueSynchro.TERMINEE, r.issue)
        assertNotNull(r.placeManquante)
        assertTrue(r.message!!.startsWith("Place insuffisante : il manque "))
        assertTrue(r.message!!.endsWith(OrchestrateurSynchro.TEXTE_LIBERER))
        assertEquals(r.placeManquante.toString(), runBlocking { c.reglages.fluxModule(OrchestrateurSynchro.CLE_PLACE_MANQUANTE, "").first() })
        assertTrue(c.dossiers.fichiers.listFiles()!!.none { it.name.endsWith(".pdf") })
        assertTrue(MessagesEtat.principal(SituationSynchro(c.depot.etat(), true, placeManquante = r.placeManquante))!!.texte.startsWith("Place insuffisante"))

        c.declencheursSynchro.placeLibre = { 50_000_000_000L }
        val ensuite = synchroniser()
        assertNull(ensuite.placeManquante)
        assertEquals("", runBlocking { c.reglages.fluxModule(OrchestrateurSynchro.CLE_PLACE_MANQUANTE, "").first() })
        assertTrue(present(FauxNas.partie(1, "clarinette")))
    }

    /** Tout télécharger, puis ne garder que mes parties : les trompettes sortent du périmètre. */
    private fun preparerRetrait() {
        nas.remplir(aujourdHui)
        appairer()
        regler(Perimetres.TOUT)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        // Protections : partie ouverte en ce moment, ouverte il y a 2 jours ; (setlist à venir : œuvre 2 ; favori : œuvre 3).
        orchestrateur.partiesOuvertes = { setOf(FauxNas.partie(1, "trompette")) }
        c.base.ouvertures().ecrire(OuverturePartie(FauxNas.partie(4, "trompette"), OutilsJson.texteDate(horloges.maintenant.minus(Duration.ofDays(2)))))
        regler(Perimetres.MES_PARTIES, inclure = false)
    }

    @Test
    fun `retrait apres 7 jours, avec les protections`() {
        preparerRetrait()
        val annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(5, "trompette"), 0, "texte", dessin()) }
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        // Sortis du périmètre aujourd'hui : rien n'est retiré avant 7 jours.
        for (n in 1..5) assertTrue(present(FauxNas.partie(n, "trompette")))
        for (n in listOf(1, 2, 3, 5)) assertNotNull("trompette $n", c.base.fichiers().parSha(shaDe(FauxNas.partie(n, "trompette")))!!.horsPerimetreDepuis)
        assertNull(c.base.fichiers().parSha(shaDe(FauxNas.partie(4, "trompette")))!!.horsPerimetreDepuis)

        horloges.maintenant = horloges.maintenant.plus(Duration.ofDays(8))
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        val sha5 = shaDe(FauxNas.partie(5, "trompette"))
        assertFalse(c.dossiers.pdf(sha5).exists())
        assertEquals(EtatsFichier.RETIRE, c.base.fichiers().parSha(sha5)!!.etat)
        // Protégés : partie ouverte, setlist à venir, favori, ouverte récemment ; et toutes mes parties.
        for (n in 1..4) assertTrue("trompette $n", present(FauxNas.partie(n, "trompette")))
        for (n in 1..5) assertTrue(present(FauxNas.partie(n, "clarinette")))
        // Les annotations ne sont jamais touchées par le retrait.
        assertNotNull(c.depot.ligne(annotation.uuid))
    }

    @Test
    fun `le garde-fou des 50 pour cent bloque une passe trop large`() {
        nas.remplir(aujourdHui, protections = false)
        appairer()
        regler(Perimetres.TOUT)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        regler(Perimetres.AUCUN)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        horloges.maintenant = horloges.maintenant.plus(Duration.ofDays(8))
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        for (n in 1..5) assertTrue(present(FauxNas.partie(n, "clarinette")))
        assertTrue(nas.journaux.flatMap { it.evenements }.any { it.message == Perimetre.JOURNAL_GARDE_FOU })
    }

    @Test
    fun `liberer de la place retire tout de suite ce qui n est plus garde, sauf les protections`() {
        preparerRetrait()
        val apercu = runBlocking { orchestrateur.apercuLiberation() }!!
        assertEquals(1, apercu.nombre)
        assertEquals(40_000L, apercu.octets)
        // Rien n'a encore bougé : l'aperçu ne retire rien.
        assertTrue(present(FauxNas.partie(5, "trompette")))

        val bilan = runBlocking { orchestrateur.libererPlace() }!!
        assertEquals(1, bilan.nombre)
        assertFalse(c.dossiers.pdf(shaDe(FauxNas.partie(5, "trompette"))).exists())
        for (n in 1..4) assertTrue(present(FauxNas.partie(n, "trompette")))
    }

    @Test
    fun `une partition recue part au NAS, puis disparait des recues une fois rangee`() {
        nas.remplir(aujourdHui)
        appairer()
        val uuid = FauxNas.uuid("import:valse")
        val uuidPartie = FauxNas.uuid("partie:recue:valse")
        val octets = ByteArray(25_000) { (it % 97).toByte() }
        val fichier = File(c.dossiers.envois, "$uuid.pdf").apply { writeBytes(octets) }
        c.base.envois().ecrire(
            EnvoiImport(
                uuid = uuid, uuidPartie = uuidPartie, nom = "Valse.pdf", typeMime = "application/pdf", taille = octets.size.toLong(),
                sha256 = FauxNas.sha256(octets), chemin = "envois/${fichier.name}", creeLe = OutilsJson.texteDate(horloges.maintenant),
            ),
        )
        // Une annotation sur la reçue attend que sa partie existe sur le NAS (§12.11).
        val annotation = runBlocking { c.ecritures.creerAnnotation(uuidPartie, 0, "texte", dessin()) }
        assertEquals(1, runBlocking { orchestrateur.enAttente() }.recues)

        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertTrue(nas.imports.containsKey(uuid))
        assertEquals(EtatsEnvoi.ENVOYEE, c.base.envois().parUuid(uuid)!!.etat)
        assertEquals("recu", c.base.envois().parUuid(uuid)!!.etatNas)
        assertFalse(annotation.uuid in nas.serveur.objets)
        assertTrue(c.depot.ligne(annotation.uuid)!!.enAttente)

        nas.validerImport(uuid, uuidPartie, octets)
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertEquals(EtatsEnvoi.RANGEE, c.base.envois().parUuid(uuid)!!.etat)
        assertTrue(present(uuidPartie))
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertTrue(annotation.uuid in nas.serveur.objets)
    }

    @Test
    fun `mise a jour de l appli telechargee et verifiee`() {
        nas.remplir(aujourdHui)
        appairer()
        nas.proposerApk(2, "1.1")
        val maj = c.declencheursSynchro.miseAJour
        runBlocking { maj.verifier() }
        val prete = maj.disponible.value!!
        assertEquals(2L, prete.versionCode)
        assertEquals("1.1", prete.versionNom)
        assertEquals(File(c.dossiers.maj, "partitions-2.apk"), prete.fichier)
        assertEquals(nas.apk!!.first.sha256, FauxNas.sha256(prete.fichier))

        // Un vieil APK (version installée ou plus ancienne) est retiré ; le bon reste.
        val vieux = File(c.dossiers.maj, "partitions-1.apk").apply { writeBytes(ByteArray(10)) }
        maj.relire()
        assertFalse(vieux.exists())
        assertTrue(prete.fichier.isFile)
        assertEquals(2L, maj.disponible.value!!.versionCode)
    }

    @Test
    fun `pas de mise a jour quand le NAS n en propose pas`() {
        nas.remplir(aujourdHui)
        appairer()
        runBlocking { c.declencheursSynchro.miseAJour.verifier() }
        assertNull(c.declencheursSynchro.miseAJour.disponible.value)
    }

    @Test
    fun `effacer les donnees de la tablette`() {
        nas.remplir(aujourdHui)
        appairer()
        runBlocking { c.reglages.modifier { it.copy(premierLancementTermine = true) } }
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin()) }
        val effacement = c.declencheursSynchro.effacement
        assertEquals(1, runBlocking { effacement.nonEnvoyes() })

        runBlocking { effacement.effacer() }
        assertTrue(c.depot.lignes().isEmpty())
        assertNull(c.depot.etat().utilisateur)
        assertTrue(c.dossiers.fichiers.listFiles().isNullOrEmpty())
        assertTrue(c.dossiers.miniatures.listFiles().isNullOrEmpty())
        assertNull(c.coffre.jeton())
        val reglages = runBlocking { c.reglages.actuels() }
        assertFalse(reglages.premierLancementTermine)
        assertNull(reglages.appareilUuid)
        assertFalse(orchestrateur.estAppairee())
        assertEquals(IssueSynchro.ERREUR, synchroniser().issue)
    }

    @Test
    fun `en scene, aucune synchro ne part`() {
        nas.remplir(aujourdHui)
        appairer()
        runBlocking { c.reglages.modifier { it.copy(premierLancementTermine = true) } }
        assertTrue(runBlocking { c.declencheursSynchro.permise() })
        runBlocking { c.etatScene.entrer() }
        nas.requetes.clear()
        assertEquals(IssueSynchro.SCENE, synchroniser().issue)
        assertFalse(runBlocking { c.declencheursSynchro.permise() })
        assertEquals(IssueSynchro.SCENE, runBlocking { orchestrateur.envoyerFile() }.issue)
        assertTrue(nas.requetes.isEmpty())
        runBlocking { c.etatScene.sortir() }
        assertTrue(runBlocking { c.declencheursSynchro.permise() })
    }

    @Test
    fun `la sortie de scene lance la synchro qui attendait`() {
        nas.remplir(aujourdHui)
        appairer()
        runBlocking { c.reglages.modifier { it.copy(premierLancementTermine = true) } }
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        c.declencheursSynchro.demarrer()
        runBlocking { c.scene.entrer() }
        // Ce qui attendait la fin du concert : une annotation écrite en scène n'est pas envoyée.
        runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin()) }
        attendreQue("plus de synchro en cours") { !orchestrateur.occupee }
        nas.requetes.clear()
        runBlocking { c.scene.sortir() }
        // Sortie de scène : la mémoire change d'abord, les réglages juste après. La synchro promise
        // part quand même (elle ne se croit pas encore en scène).
        attendreQue("synchro à la sortie de scène") { nas.requetes.isNotEmpty() && !orchestrateur.occupee }
        assertEquals(IssueSynchro.TERMINEE, orchestrateur.dernier.value?.issue)
        assertEquals(0, runBlocking { orchestrateur.enAttente() }.file)
    }

    private fun attendreQue(quoi: String, condition: () -> Boolean) {
        val fin = System.currentTimeMillis() + 10_000
        while (!condition()) {
            check(System.currentTimeMillis() < fin) { "Délai dépassé : $quoi" }
            org.robolectric.shadows.ShadowLooper.idleMainLooper()
            Thread.sleep(20)
        }
    }

    @Test
    fun `pas de synchro automatique avant la fin du premier lancement ni sans appairage`() {
        assertFalse(runBlocking { c.declencheursSynchro.permise() })
        val r = synchroniser()
        assertFalse(r.appairee)
        assertEquals(OrchestrateurSynchro.TEXTE_PAS_APPAIREE, r.message)
        nas.remplir(aujourdHui)
        appairer()
        assertFalse(runBlocking { c.declencheursSynchro.permise() })
        runBlocking { c.reglages.modifier { it.copy(premierLancementTermine = true) } }
        assertTrue(runBlocking { c.declencheursSynchro.permise() })
    }

    @Test
    fun `NAS eteint, message neutre, rien n est perdu`() {
        nas.remplir(aujourdHui)
        appairer()
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        val annotation = runBlocking { c.ecritures.creerAnnotation(FauxNas.partie(1, "clarinette"), 0, "texte", dessin()) }
        nas.close()
        val r = synchroniser()
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, r.issue)
        assertTrue(c.depot.ligne(annotation.uuid)!!.enAttente)
        val m = MessagesEtat.principal(SituationSynchro(c.depot.etat(), true, dernier = r))!!
        assertEquals("NAS éteint ou hors de portée : tout est disponible hors ligne.", m.texte)
        assertNull(m.action)
    }

    @Test
    fun `un NAS occupe pour les recues n empeche pas le reste de la synchro`() {
        nas.remplir(aujourdHui)
        appairer()
        val uuid = FauxNas.uuid("import:occupe")
        val octets = ByteArray(5_000) { (it % 31).toByte() }
        val fichier = File(c.dossiers.envois, "$uuid.pdf").apply { writeBytes(octets) }
        c.base.envois().ecrire(
            EnvoiImport(
                uuid = uuid, uuidPartie = FauxNas.uuid("partie:recue:occupe"), nom = "Gavotte.pdf", typeMime = "application/pdf",
                taille = octets.size.toLong(), sha256 = FauxNas.sha256(octets), chemin = "envois/${fichier.name}",
                creeLe = OutilsJson.texteDate(horloges.maintenant),
            ),
        )
        nas.importsOccupes = true
        // Les reçues sont celles du module imports (SuiviRecues) : l'échec passager est noté sur la
        // reçue, la synchro continue (données et PDF), et l'envoi sera retenté la fois suivante.
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        val apres = c.base.envois().parUuid(uuid)!!
        assertEquals(EtatsEnvoi.A_ENVOYER, apres.etat)
        assertEquals(1, apres.essais)
        assertTrue(present(FauxNas.partie(1, "clarinette")))
        nas.importsOccupes = false
        assertEquals(IssueSynchro.TERMINEE, synchroniser().issue)
        assertEquals(EtatsEnvoi.ENVOYEE, c.base.envois().parUuid(uuid)!!.etat)
    }

    @Test
    fun `tout telecharger une setlist met ses PDF en tete des telechargements`() {
        nas.remplir(aujourdHui, protections = false)
        // Une setlist passée (donc pas prioritaire dans l'ordre du noyau) avec la dernière œuvre.
        val passee = FauxNas.uuid("setlist:passee")
        nas.serveur.creerObjet("setlist", passee, buildJsonObject {
            put("titre", "Répétition"); put("ensemble", FauxNas.HARMONIE); put("type", "repetition"); put("date", aujourdHui.minusDays(10).toString())
            put("heure", ""); put("lieu", ""); put("notes", ""); put("proprietaire", kotlinx.serialization.json.JsonNull)
            put("elements", kotlinx.serialization.json.buildJsonArray {
                add(buildJsonObject { put("cle", "e1"); put("type", "oeuvre"); put("oeuvre", FauxNas.oeuvre(5)); put("note", ""); put("enchainer", false) })
            })
        })
        regler(Perimetres.TOUT)
        appairer()
        nas.requetes.clear()
        assertEquals(IssueSynchro.TERMINEE, runBlocking { orchestrateur.synchroniser(setlistPrioritaire = passee) }.issue)
        val telecharges = nas.chemins().filter { it.startsWith("/fichiers/") && !it.contains("/pages/") }.map { it.removePrefix("/fichiers/") }.distinct()
        // Ma partie (clarinette) de l'œuvre de la setlist d'abord, puis l'autre partie de cette œuvre.
        assertEquals(listOf(shaDe(FauxNas.partie(5, "clarinette")), shaDe(FauxNas.partie(5, "trompette"))), telecharges.take(2))
        assertEquals(10, telecharges.size)
    }

    @Test
    fun `service de la bibliotheque, NAS eteint et tout telecharger refuse quand il ne peut pas partir`() {
        val service = c.declencheursSynchro.bibliotheque
        assertFalse(runBlocking { service.nasInjoignable.first() })
        // Avant la fin du premier lancement (et sans appairage) : refusé, l'écran le dit.
        assertFalse(service.toutTelecharger(FauxNas.SETLIST))
        nas.remplir(aujourdHui)
        appairer()
        nas.close()
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, synchroniser().issue)
        assertTrue(runBlocking { service.nasInjoignable.first() })
        // Branché au démarrage pour les écrans de la bibliothèque.
        c.declencheursSynchro.demarrer()
        assertTrue(fr.partitions.lecteur.ui.bibliotheque.ServicesBibliotheque.synchro(c) === service)
    }
}
