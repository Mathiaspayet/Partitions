package fr.partitions.noyau.integration

import fr.partitions.noyau.annotations.Encre
import fr.partitions.noyau.annotations.PointEncre
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.regles.Identifiants
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.DepotMemoire
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonPrimitive
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.BeforeClass
import org.junit.Test
import java.io.File
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.time.Instant
import java.time.ZoneId
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * Essai d'intégration contre un VRAI serveur Django (architecture §12.2), lancé par
 * `ci/serveur_de_test.sh` sur une base neuve avec les données de démonstration. Seulement avec
 * `./gradlew :noyau:test -Pintegration` (et `-Ppython=…` pour l'interpréteur du serveur,
 * `-Pserveur=…` pour un autre dossier serveur/). Si le serveur ne démarre pas, l'essai échoue.
 *
 * Parcours : appairage, synchro complète, périmètre et téléchargements, annotation créée hors ligne
 * puis envoyée, conflit entre deux tablettes, révocation (rien n'est effacé), ré-appairage. Second
 * essai : réglages de pages pendant un envoi, puis vraie sauvegarde et vraie restauration de la base
 * (§10.3, §12.3 règle 8) sans rien perdre de ce que les tablettes avaient écrit. La restauration est
 * celle du vrai `sauvegardes.restaurer()` : le compteur ne recule pas et M (`revision_restauration`)
 * est publié ; l'essai vérifie que les tablettes le lisent et s'en servent (§6.5). Dernier essai : un
 * groupe retiré puis rendu à un simple utilisateur qui annotait hors ligne (§4.7).
 */
class ServeurReelTest {
    companion object {
        private val CODES = listOf("ABCD-EFGH", "JKMN-PQRS", "TVWX-YZ23", "KMNP-QRST", "VWXY-Z234")
        private lateinit var dossier: File
        private lateinit var serveur: Process
        private var port = 0
        private val adresse get() = "http://127.0.0.1:$port"
        private val depot = File(System.getProperty("partitions.depot") ?: error("propriété partitions.depot absente"))
        private val script get() = File(depot, "ci/serveur_de_test.sh")
        private val python = System.getProperty("partitions.python") ?: "python3"

        private fun environnement(pb: ProcessBuilder) = pb.apply {
            environment()["DOSSIER"] = File(dossier, "serveur").absolutePath
            environment()["PYTHON"] = python
            System.getProperty("partitions.serveur")?.let { environment()["SERVEUR"] = it }
        }

        @JvmStatic
        @BeforeClass
        fun demarrer() {
            dossier = Files.createTempDirectory("partitions-integration").toFile()
            File(dossier, "serveur").mkdirs()
            port = ServerSocket(0).use { it.localPort }
            val journal = File(dossier, "serveur.log")
            serveur = environnement(ProcessBuilder(listOf("bash", script.absolutePath, port.toString()) + CODES))
                .redirectErrorStream(true).redirectOutput(journal).start()
            val limite = System.nanoTime() + TimeUnit.SECONDS.toNanos(120)
            while (true) {
                val pret = runCatching { Socket().use { it.connect(InetSocketAddress("127.0.0.1", port), 500) } }.isSuccess
                if (pret) break
                if (!serveur.isAlive || System.nanoTime() > limite) {
                    serveur.destroy()
                    throw AssertionError("Le serveur de test n'a pas démarré :\n" + journal.readText().takeLast(4000))
                }
                Thread.sleep(250)
            }
        }

        @JvmStatic
        @AfterClass
        fun arreter() {
            if (::serveur.isInitialized) {
                serveur.destroy()
                if (!serveur.waitFor(10, TimeUnit.SECONDS)) serveur.destroyForcibly()
            }
            if (::dossier.isInitialized) dossier.deleteRecursively() // dossier jetable de l'essai
        }

        /** Du code Python dans la base du serveur (révocation, vérifications de l'historique). */
        fun python(code: String): String {
            val p = environnement(ProcessBuilder("bash", script.absolutePath, "--python", code)).redirectErrorStream(true).start()
            val sortie = p.inputStream.bufferedReader().readText()
            assertTrue("python a échoué : $sortie", p.waitFor(60, TimeUnit.SECONDS) && p.exitValue() == 0)
            return sortie.trim()
        }
    }

    /** Horloges d'une tablette : on peut vieillir ses modifications (age_ms) pour départager un conflit. */
    private class HorlogesReglables : Horloges {
        var avance = 0L
        override fun maintenant(): Instant = Instant.now()
        override fun ecouleMs() = System.nanoTime() / 1_000_000 + avance
        override fun boot(): Long? = 1
    }

    /** Une tablette : dépôt en mémoire, client réel, moteur réel. */
    private inner class Tablette(val nom: String) {
        val depot = DepotMemoire()
        val horloges = HorlogesReglables()
        var jeton: String? = null
        var appareil: String? = null
        var horsLigne = false
        val fichiers = File(dossier, "fichiers-$nom").apply { mkdirs() }
        private val eteint = "http://127.0.0.1:" + ServerSocket(0).use { it.localPort } // port fermé : NAS « éteint »
        var client = nouveauClient()
        val api = DelegationApi { client }
        val moteur = MoteurSynchro(depot, api, horloges, versionCode = 1, verrou = Mutex())

        fun nouveauClient() = ClientApi({ listOf(if (horsLigne) eteint else adresse) }, { jeton }, { appareil }, choix = ChoixAdresse(permise = { true }))

        val profil: String get() = depot.etat().utilisateur!!

        fun appairer(code: String) {
            val r = nouveauClient().appairer(adresse, RequeteAppairage(code, "Tablette $nom", "JVM", "essai"))
            jeton = r.jeton
            appareil = r.appareil.uuid
            moteur.apresAppairage(r.utilisateur.uuid, r.epoque)
        }

        fun synchroniser(): BilanSynchro = moteur.synchroniser()

        fun donnees(uuid: String): JsonObject = depot.ligne(uuid)!!.donnees
    }

    /** Le moteur garde la même API ; on change seulement le client derrière (nouveau client = cache vide). */
    private class DelegationApi(val client: () -> ClientApi) : fr.partitions.noyau.synchro.ApiSynchro {
        /** Geste de la personne pendant l'aller-retour du prochain envoi (après la réponse du NAS). */
        var pendant: (() -> Unit)? = null
        /** Les `revision_restauration` publiées par les tirages (null : champ absent). */
        val restaurations = ArrayList<Long?>()
        override fun moi() = client().moi()
        override fun tirer(depuis: Long, limite: Int, complet: Boolean) =
            client().tirer(depuis, limite, complet).also { restaurations += it.revisionRestauration }
        override fun envoyer(requete: fr.partitions.noyau.modeles.RequeteEnvoi) =
            client().envoyer(requete).also { pendant?.invoke(); pendant = null }
        override fun modifierMoi(requete: fr.partitions.noyau.modeles.RequeteMoi) = client().modifierMoi(requete)
    }

    /** Un code d'appairage de plus, pour ce compte de la démonstration. */
    private fun nouveauCode(code: String, compte: String): String {
        python(
            "from datetime import timedelta; from django.contrib.auth import get_user_model; from django.utils import timezone; " +
                "from bibliotheque import appairage; from synchro.models import CodeAppairage; " +
                "CodeAppairage.objects.create(code_empreinte=appairage.empreinte(appairage.normaliser_code('$code')), " +
                "utilisateur=get_user_model().objects.get(username='$compte'), expire_le=timezone.now() + timedelta(hours=1))",
        )
        return code
    }

    private fun trait(couleur: String) = Encre.donneesTrait(listOf(PointEncre(0.1, 0.1), PointEncre(0.3, 0.2), PointEncre(0.5, 0.4)), couleur, 0.003)

    @Test
    fun `parcours complet d'une tablette contre le vrai serveur`() {
        // 1. Appairage et première synchro complète.
        val a = Tablette("A")
        a.appairer(CODES[0])
        val premier = a.synchroniser()
        assertEquals(premier.message, IssueSynchro.TERMINEE, premier.issue)
        val lignes = a.depot.lignes()
        assertTrue("des œuvres sont arrivées", lignes.count { it.type == TypesObjet.OEUVRE } >= 5)
        assertTrue("des parties sont arrivées", lignes.count { it.type == TypesObjet.PARTIE } >= 10)
        assertNotNull(a.depot.etat().epoque)

        // 2. Périmètre « mes parties » et téléchargements vérifiés (SHA-256).
        val donnees = LignesPerimetre.depuis(a.depot.lignes())
        val aujourdHui = Instant.now().atZone(ZoneId.systemDefault()).toLocalDate()
        val ctx = Perimetre.Contexte(a.profil, Perimetres.MES_PARTIES, true, aujourdHui, Instant.now())
        val aTelecharger = Perimetre.aTelecharger(donnees, ctx)
        assertTrue("le périmètre contient des PDF", aTelecharger.isNotEmpty())
        assertTrue("le périmètre « mes parties » est plus petit que « tout »", aTelecharger.size < Perimetre.aTelecharger(donnees, ctx.copy(perimetre = Perimetres.TOUT)).size)
        val telechargeur = Telechargeur(a.fichiers, a.client, { Long.MAX_VALUE / 4 })
        val passe = telechargeur.telechargerTout(aTelecharger.take(3).map { Telechargeur.AFaire(it.sha256, it.taille) })
        assertEquals(passe.issues.toString(), 3, passe.prets)
        aTelecharger.take(3).forEach { assertEquals(it.sha256, Telechargeur.sha256(telechargeur.fichier(it.sha256))) }
        // Une miniature, pour finir.
        a.client.ouvrir(a.client.cheminMiniature(aTelecharger[0].sha256, 0, 200)).use { assertEquals(200, it.code) }

        // 3. Annotation créée hors ligne, envoyée au retour du réseau.
        val partie = donnees.fichiers.entries.first { it.value.sha256 == aTelecharger[0].sha256 }.key
        val annotation = UUID.randomUUID().toString()
        a.horsLigne = true
        a.client = a.nouveauClient()
        a.moteur.creer(
            TypesObjet.ANNOTATION,
            annotation,
            JsonObject(
                mapOf(
                    "utilisateur" to JsonPrimitive(a.profil), "partie" to JsonPrimitive(partie), "page" to JsonPrimitive(0),
                    "type" to JsonPrimitive("trait"), "donnees" to trait("#000000"),
                ),
            ),
        )
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, a.synchroniser().issue)
        assertEquals(1, a.moteur.file().size)
        a.horsLigne = false
        a.client = a.nouveauClient()
        val envoi = a.synchroniser()
        assertEquals(envoi.message, IssueSynchro.TERMINEE, envoi.issue)
        assertEquals(mapOf(Statuts.APPLIQUE to 1), envoi.statuts)
        assertTrue(a.moteur.file().isEmpty())

        // 4. Une deuxième tablette du même compte reçoit l'annotation.
        val b = Tablette("B")
        b.appairer(CODES[1])
        assertEquals(IssueSynchro.TERMINEE, b.synchroniser().issue)
        assertEquals("#000000", (b.donnees(annotation)["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)

        // 5. Conflit : les deux modifient la même annotation ; celle de B est la plus ancienne et perd.
        a.moteur.modifier(annotation, JsonObject(mapOf("donnees" to trait("#C00000"))))
        a.horloges.avance += 60_000 // modifiée il y a une minute
        b.moteur.modifier(annotation, JsonObject(mapOf("donnees" to trait("#0000C0"))))
        b.horloges.avance += 600_000 // modifiée il y a dix minutes
        assertEquals(mapOf(Statuts.APPLIQUE to 1), a.synchroniser().statuts)
        val conflit = b.synchroniser()
        assertEquals(mapOf(Statuts.CONFLIT to 1), conflit.statuts)
        assertEquals(IssueSynchro.TERMINEE, a.synchroniser().issue)
        for (t in listOf(a, b)) {
            assertEquals("#C00000", (t.donnees(annotation)["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)
            assertTrue(t.moteur.file().isEmpty())
        }
        val traces = python(
            "from bibliotheque.models import Historique; " +
                "print(Historique.objects.filter(action='conflit', objet_uuid='$annotation').count())",
        )
        assertEquals("le perdant est noté dans l'historique", "1", traces.lines().last())

        // 6. Révocation de A : la synchro s'arrête, rien n'est effacé.
        val avant = a.depot.lignes().size
        python(
            "from synchro.models import Appareil; from synchro import services; " +
                "a = Appareil.objects.get(uuid='${a.appareil}'); services.revoquer(a, par=a.utilisateur)",
        )
        val revoquee = a.synchroniser()
        assertEquals(IssueSynchro.JETON_REFUSE, revoquee.issue)
        assertTrue(a.depot.etat().jetonRefuse)
        assertEquals(avant, a.depot.lignes().size)
        aTelecharger.take(3).forEach { assertTrue(telechargeur.present(it.sha256)) }
        // On continue d'annoter hors synchro : rien ne se perd.
        val apres = UUID.randomUUID().toString()
        a.moteur.creer(
            TypesObjet.ANNOTATION,
            apres,
            JsonObject(
                mapOf(
                    "utilisateur" to JsonPrimitive(a.profil), "partie" to JsonPrimitive(partie), "page" to JsonPrimitive(1),
                    "type" to JsonPrimitive("trait"), "donnees" to trait("#008000"),
                ),
            ),
        )
        // Un client neuf (sans preuve d'identité en cache) ne donne jamais son jeton : le NAS dit ne
        // plus connaître l'appareil, l'adresse est écartée.
        a.client = a.nouveauClient()
        assertEquals(IssueSynchro.JETON_REFUSE, a.synchroniser().issue) // l'état « jeton refusé » est gardé
        assertEquals(1, a.moteur.file().size)
        val sansCache = runCatching { a.client.moi() }.exceptionOrNull()
        assertTrue("sans preuve d'identité, NAS jugé injoignable : $sansCache", sansCache is fr.partitions.noyau.reseau.NasInjoignable)

        // 7. Ré-appairage avec un nouveau code : tout repart, l'annotation en attente est envoyée.
        a.appairer(CODES[2])
        a.client = a.nouveauClient()
        val reprise = a.synchroniser()
        assertEquals(reprise.message, IssueSynchro.TERMINEE, reprise.issue)
        assertEquals(mapOf(Statuts.APPLIQUE to 1), reprise.statuts)
        assertFalse(a.depot.etat().jetonRefuse)
        assertTrue(a.moteur.file().isEmpty())
        assertTrue(a.depot.lignes().size > avant)
    }

    private fun pages(index: String, vararg reglages: Pair<String, JsonElement>) =
        JsonObject(mapOf("pages" to JsonObject(mapOf(index to JsonObject(reglages.toMap())))))

    private fun texte(t: Tablette, uuid: String, champ: String) = t.donnees(uuid)[champ]!!.jsonPrimitive.content

    @Test
    fun `reglages de pages pendant un envoi puis restauration de la base, rien ne se perd`() {
        val c = Tablette("C")
        c.appairer(CODES[3])
        assertEquals(IssueSynchro.TERMINEE, c.synchroniser().issue)
        val d = Tablette("D")
        d.appairer(CODES[4])
        assertEquals(IssueSynchro.TERMINEE, d.synchroniser().issue)

        // 1. Réglages de pages (§12.3 règle 4) : D rogne la page 2 ; C, sans l'avoir tiré, tourne la page 1
        //    et, pendant l'aller-retour, déplace la coupure de la page 3. Rien ne doit être défait.
        val partie = c.depot.lignes().first {
            it.type == TypesObjet.PARTIE && ((it.donnees["fichier"] as? JsonObject)?.get("nb_pages")?.jsonPrimitive?.content?.toIntOrNull() ?: 0) >= 3
        }.uuid
        val rognage = JsonArray(listOf(0.1, 0.1, 0.9, 0.9).map { JsonPrimitive(it) })
        d.moteur.modifier(partie, pages("1", "rognage" to rognage))
        assertEquals(IssueSynchro.TERMINEE, d.synchroniser().issue)
        c.moteur.modifier(partie, pages("0", "rotation" to JsonPrimitive(90)))
        c.api.pendant = { c.moteur.modifier(partie, pages("2", "coupure" to JsonPrimitive(0.4))) }
        assertEquals(IssueSynchro.TERMINEE, c.synchroniser().issue)
        assertEquals(IssueSynchro.TERMINEE, c.synchroniser().issue)
        assertTrue(c.moteur.file().isEmpty())
        val reglages = python(
            "import json; from bibliotheque.models import Partie; p = Partie.objects.get(uuid='$partie'); " +
                "print(json.dumps([p.pages[0].get('rotation'), p.pages[1].get('rognage'), p.pages[2].get('coupure')]))",
        ).lines().last()
        assertEquals("le rognage de D, la rotation et la coupure de C sont sur le NAS", "[90, [0.1, 0.1, 0.9, 0.9], 0.4]", reglages)
        assertEquals(IssueSynchro.TERMINEE, d.synchroniser().issue)
        for (t in listOf(c, d)) {
            val sesPages = t.donnees(partie)["pages"] as JsonArray
            assertEquals(rognage, (sesPages[1] as JsonObject)["rognage"])
            assertEquals("0.4", (sesPages[2] as JsonObject)["coupure"]!!.jsonPrimitive.content)
        }

        // 2. Sauvegarde du NAS ; ensuite C fait acquitter un nouveau titre (que la restauration va perdre)
        //    et D, hors ligne, écrit des notes sur cette version (base que la restauration va perdre aussi).
        //    C fait aussi acquitter une rotation de la page 1 de la partie, que personne ne retouchera.
        val setlist = c.depot.lignes().first { it.type == TypesObjet.SETLIST && !it.supprime }.uuid
        val titreAvant = texte(c, setlist, "titre")
        val sauvegarde = python("from exploitation import sauvegardes; print(sauvegardes.sauvegarder(raison='essai')['fichier'])").lines().last()
        c.moteur.modifier(setlist, JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))))
        c.moteur.modifier(partie, pages("0", "rotation" to JsonPrimitive(180)))
        assertEquals(mapOf(Statuts.APPLIQUE to 2), c.synchroniser().statuts)
        val revisionTitre = c.depot.ligne(setlist)!!.revisionBase!! // b : révision acquittée que la restauration va perdre
        assertEquals(IssueSynchro.TERMINEE, d.synchroniser().issue)
        assertEquals("Concert de Noël", texte(d, setlist, "titre"))
        d.horsLigne = true
        d.client = d.nouveauClient()
        d.moteur.modifier(setlist, JsonObject(mapOf("notes" to JsonPrimitive("Apporter les pupitres"))))

        // 3. Vraie restauration de la sauvegarde (nouvelle époque, §10.3), puis le lieu est retouché sur le
        //    site avant que les tablettes se synchronisent (le NAS redonne alors des numéros déjà vus).
        val compteurAvant = python("from bibliotheque import revisions; print(revisions.valeur_actuelle())").lines().last().toLong()
        val epoque = python("from exploitation import sauvegardes; print(sauvegardes.restaurer('$sauvegarde', sortie=lambda *a: None)['epoque'])").lines().last()
        // Le vrai restaurer() publie M (compteur de la sauvegarde) et ne fait jamais reculer le compteur (§6.5).
        val (m, compteurApres, conflitsPartieAvant) = (
            Json.parseToJsonElement(
                python(
                    "import json; from bibliotheque import revisions; from bibliotheque.models import Reglage, Historique; " +
                        "print(json.dumps([Reglage.lire('revision_restauration'), revisions.valeur_actuelle(), " +
                        "Historique.objects.filter(action='conflit', objet_uuid='$partie').count()]))",
                ).lines().last(),
            ) as JsonArray
            ).map { it.jsonPrimitive.content.toLong() }
        assertTrue("M publié après la restauration : $m", m > 0 && m < revisionTitre)
        assertTrue("le compteur ne recule pas : $compteurAvant puis $compteurApres", compteurApres >= compteurAvant)
        python(
            "from django.contrib.auth import get_user_model; from bibliotheque import setlists; " +
                "setlists.enregistrer_setlist({'uuid': '$setlist', 'lieu': 'Salle B'}, par=get_user_model().objects.get(username='camille'), via='web')",
        )
        val revisionRetouche = python("from bibliotheque.models import Setlist; print(Setlist.objects.get(uuid='$setlist').revision)").lines().last().toLong()
        assertTrue("la retouche reçoit un numéro jamais donné ($revisionRetouche > $revisionTitre)", revisionRetouche > revisionTitre)

        // 4. Les deux tablettes se réconcilient. Le lieu du site, plus récent, l'emporte sur les versions
        //    perdues ; le titre de C perd donc, mais il est gardé dans une copie « (version de …) » et le
        //    conflit est tracé (règle d'or 5) ; les notes de D, que personne d'autre n'a touchées, passent.
        d.horsLigne = false
        d.client = d.nouveauClient()
        c.api.restaurations.clear()
        for (t in listOf(c, d, c, d)) {
            val bilan = t.synchroniser()
            assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
        }
        assertTrue("C a lu M dans ses tirages : ${c.api.restaurations}", c.api.restaurations.isNotEmpty() && c.api.restaurations.all { it == m })
        val nas = python(
            "import json; from bibliotheque.models import Setlist, Historique; s = Setlist.objects.get(uuid='$setlist'); " +
                "print(json.dumps([s.titre, s.lieu, s.notes, " +
                "Historique.objects.filter(action='conflit', objet_uuid='$setlist').count(), " +
                "Setlist.objects.filter(titre__startswith='Concert de Noël (version de', supprime=False).count()]))",
        ).lines().last()
        val (titre, lieu, notes, conflits, copies) = (Json.parseToJsonElement(nas) as JsonArray).map { it.jsonPrimitive.content }
        // La partie n'a pas été retouchée depuis la restauration (b > M, r ≤ M) : C renvoie sa rotation avec pour
        // base la version reçue, appliquée SANS faux conflit (c'est M qui le permet ; sans M, conflit tracé).
        val (rotation, conflitsPartie) = (
            Json.parseToJsonElement(
                python(
                    "import json; from bibliotheque.models import Partie, Historique; p = Partie.objects.get(uuid='$partie'); " +
                        "print(json.dumps([p.pages[0].get('rotation'), Historique.objects.filter(action='conflit', objet_uuid='$partie').count()]))",
                ).lines().last(),
            ) as JsonArray
            ).map { it.jsonPrimitive.content.toLong() }
        assertEquals("la rotation acquittée puis perdue revient sur le NAS", 180L, rotation)
        assertEquals("aucun faux conflit sur la partie pas retouchée", conflitsPartieAvant, conflitsPartie)
        for (t in listOf(c, d)) assertEquals("180", ((t.donnees(partie)["pages"] as JsonArray)[0] as JsonObject)["rotation"]!!.jsonPrimitive.content)
        assertEquals(titreAvant, titre)
        assertEquals("Salle B", lieu)
        assertEquals("Apporter les pupitres", notes)
        assertTrue("conflit tracé dans l'historique : $nas", conflits.toInt() >= 1)
        assertTrue("le titre de C est gardé dans une copie : $nas", copies.toInt() >= 1)
        for (t in listOf(c, d)) {
            assertEquals(epoque, t.depot.etat().epoque)
            assertEquals(titreAvant, texte(t, setlist, "titre"))
            assertEquals("Salle B", texte(t, setlist, "lieu"))
            assertEquals("Apporter les pupitres", texte(t, setlist, "notes"))
            assertTrue(t.moteur.file().isEmpty())
            assertTrue("aucun rejet : ${t.depot.rejets()}", t.depot.rejets().isEmpty())
        }
    }

    /** Archiver est personnel, marche sans réseau, et le même uuid sert aux deux tablettes et au site (§4.1, §6.7). */
    @Test
    fun `un morceau archive hors ligne arrive au NAS et sur l'autre tablette, puis revient en cours`() {
        val e = Tablette("E")
        e.appairer(nouveauCode("QRST-VWXY", "camille"))
        assertEquals(IssueSynchro.TERMINEE, e.synchroniser().issue)
        val ligne = e.depot.lignes().first { it.type == TypesObjet.REPERTOIRE && !it.supprime }.donnees
        val (ensemble, oeuvre) = listOf("ensemble", "oeuvre").map { ligne[it]!!.jsonPrimitive.content }
        val uuid = Identifiants.morceauArchive(e.profil, ensemble, oeuvre)
        val donnees = JsonObject(mapOf("utilisateur" to e.profil, "ensemble" to ensemble, "oeuvre" to oeuvre).mapValues { JsonPrimitive(it.value) })
        fun surLeNas() = python(
            "from bibliotheque.models import MorceauArchive; print([(m.utilisateur.username, m.supprime) for m in MorceauArchive.objects.filter(uuid='$uuid')])",
        ).lines().last()

        e.horsLigne = true
        e.client = e.nouveauClient()
        e.moteur.creer(TypesObjet.MORCEAU_ARCHIVE, uuid, donnees)
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, e.synchroniser().issue)
        assertEquals("[]", surLeNas())
        e.horsLigne = false
        e.client = e.nouveauClient()
        assertEquals(mapOf(Statuts.APPLIQUE to 1), e.synchroniser().statuts)
        assertEquals("[('camille', False)]", surLeNas())

        val f = Tablette("F")
        f.appairer(nouveauCode("RSTV-WXYZ", "camille"))
        assertEquals(IssueSynchro.TERMINEE, f.synchroniser().issue)
        assertEquals("l'autre tablette du compte le sait", donnees, f.donnees(uuid))
        assertTrue("le répertoire de la formation n'a pas bougé", f.depot.lignes().any { it.type == TypesObjet.REPERTOIRE && !it.supprime && it.donnees["oeuvre"] == donnees["oeuvre"] })

        f.moteur.supprimer(uuid)
        assertEquals(mapOf(Statuts.APPLIQUE to 1), f.synchroniser().statuts)
        assertEquals("[('camille', True)]", surLeNas())
        assertEquals(IssueSynchro.TERMINEE, e.synchroniser().issue)
        assertTrue("de nouveau en cours sur la première", e.depot.ligne(uuid)?.supprime ?: true)
        assertTrue(e.depot.rejets().isEmpty() && f.depot.rejets().isEmpty())
    }

    /**
     * Constat SC-01 (règle d'or n° 5, §12.3 règle 8 c, §6.5) : Camille annote sur le lecteur web après la
     * sauvegarde ; seule la tablette de Sacha a tiré l'annotation ; le NAS est restauré. La tablette de Sacha
     * ne la retire pas et la rend au vrai serveur (envoi marqué « restitution »), qui l'accepte pour Camille
     * et le trace.
     */
    @Test
    fun `restauration, la tablette de l'autre compte rend l'annotation dont elle a la seule copie`() {
        val s = Tablette("S")
        s.appairer(nouveauCode("MNPQ-RSTV", "sacha"))
        assertEquals(IssueSynchro.TERMINEE, s.synchroniser().issue)
        val partie = s.depot.lignes().first { it.type == TypesObjet.PARTIE && !it.supprime }.uuid
        val sauvegarde = python("from exploitation import sauvegardes; print(sauvegardes.sauvegarder(raison='essai')['fichier'])").lines().last()

        val x = UUID.randomUUID().toString()
        val statut = python(
            "import uuid; from django.contrib.auth import get_user_model; from bibliotheque import echanges; " +
                "camille = get_user_model().objects.get(username='camille'); " +
                "r = echanges.appliquer_changements([{'type': 'annotation', 'uuid': '$x', 'id_changement': str(uuid.uuid4()), " +
                "'supprime': False, 'base_revision': None, 'modifie_le': None, 'age_ms': None, 'donnees': {'utilisateur': " +
                "str(camille.profil.uuid), 'partie': '$partie', 'page': 0, 'type': 'texte', 'donnees': {'texte': 'rit.'}}}], " +
                "utilisateur=camille, appareil=None, via='web', horloge_envoi=None); print(r['resultats'][0]['statut'])",
        ).lines().last()
        assertEquals("applique", statut)
        assertEquals(IssueSynchro.TERMINEE, s.synchroniser().issue)
        val camille = s.depot.ligne(x)?.auteur
        assertNotNull("la tablette de Sacha a tiré l'annotation de Camille", camille)
        assertTrue(camille != s.profil)

        python("from exploitation import sauvegardes; sauvegardes.restaurer('$sauvegarde', sortie=lambda *a: None)")
        assertEquals("perdue par la restauration", "0", python("from bibliotheque.models import Annotation; print(Annotation.objects.filter(uuid='$x').count())").lines().last())

        val bilan = s.synchroniser()
        assertEquals(bilan.message, IssueSynchro.TERMINEE, bilan.issue)
        assertEquals("jamais retirée de la tablette", camille, s.depot.ligne(x)?.auteur)
        assertTrue("aucun rejet : ${s.depot.rejets()}", s.depot.rejets().isEmpty())
        val nas = python(
            "import json; from bibliotheque.models import Annotation, Historique; a = Annotation.objects.get(uuid='$x'); " +
                "h = Historique.objects.get(action='creer', objet_uuid='$x'); " +
                "print(json.dumps([a.utilisateur.username, a.supprime, a.donnees.get('texte'), h.details.get('restitution'), " +
                "h.details.get('restituee_par'), h.utilisateur.username]))",
        ).lines().last()
        assertEquals("[\"camille\", false, \"rit.\", true, \"Tablette S\", \"sacha\"]", nas)
        assertEquals("la synchro suivante n'envoie plus rien", 0, s.synchroniser().resultats.size)
    }

    /**
     * Accès à un groupe retiré puis rendu (§4.7, §6.4.1) : Noa, simple utilisateur, annote hors ligne pendant que
     * l'administrateur lui ferme le « Groupe pop ». Ses changements passent quand même, le groupe quitte la tablette
     * sans emporter une seule de ses annotations, et tout revient avec lui.
     */
    @Test
    fun `accès retiré puis rendu, rien ne se perd de ce qui a été annoté hors ligne`() {
        val code = "NPRT-VXZ3" // jamais utilisé par un autre essai : une seule base pour tous
        python(
            """
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from bibliotheque import appairage
from bibliotheque.models import Ensemble
from comptes.services import changer_compte
from synchro.models import CodeAppairage
comptes = get_user_model().objects
noa = comptes.create_user('noa', password='essai-noa-123')
changer_compte(noa, par=None, administrateur=False, formations=Ensemble.objets_actifs.exclude(nom='Big band du jeudi'),
               partage_avec=[comptes.get(username='camille')], via='systeme')
CodeAppairage.objects.create(code_empreinte=appairage.empreinte(appairage.normaliser_code('$code')),
                             utilisateur=noa, expire_le=timezone.now() + timedelta(hours=1))
            """.trimIndent(),
        )
        val n = Tablette("N")
        n.appairer(code)
        assertEquals(IssueSynchro.TERMINEE, n.synchroniser().issue)
        fun formations() = n.depot.lignes().filter { it.type == TypesObjet.ENSEMBLE && !it.supprime }.map { texte(n, it.uuid, "nom") }.toSet()
        assertEquals("le big band n'arrive jamais", setOf("Harmonie de démonstration", "Groupe pop"), formations())
        fun oeuvre(titre: String) = n.depot.lignes().firstOrNull { it.type == TypesObjet.OEUVRE && !it.supprime && texte(n, it.uuid, "titre") == titre }?.uuid
        assertEquals(null, oeuvre("Maple Leaf Rag"))
        val pop = oeuvre("Greensleeves")!!
        fun parties(oeuvre: String) = n.depot.lignes().filter { it.type == TypesObjet.PARTIE && !it.supprime && texte(n, it.uuid, "oeuvre") == oeuvre }
        val partiePop = parties(pop).first().uuid
        val partieHarmonie = parties(oeuvre("Carmen, prélude")!!).first().uuid
        val sha = ((n.donnees(partiePop)["fichier"] as JsonObject)["sha256"])!!.jsonPrimitive.content
        fun codeFichier() = n.client.ouvrir(n.client.cheminMiniature(sha, 0, 200)).use { it.code }
        assertEquals(200, codeFichier())

        fun annoter(partie: String, couleur: String) = UUID.randomUUID().toString().also {
            n.moteur.creer(
                TypesObjet.ANNOTATION, it,
                JsonObject(
                    mapOf(
                        "utilisateur" to JsonPrimitive(n.profil), "partie" to JsonPrimitive(partie), "page" to JsonPrimitive(0),
                        "type" to JsonPrimitive("trait"), "donnees" to trait(couleur),
                    ),
                ),
            )
        }
        fun retoucher(annotation: String, couleur: String) = n.moteur.modifier(annotation, JsonObject(mapOf("donnees" to trait(couleur))))

        /** Les annotations de Noa et celle de Camille, telles que la tablette ou le NAS les a : uuid → couleur. */
        fun surLaTablette() = n.depot.lignes().filter { it.type == TypesObjet.ANNOTATION && !it.supprime }
            .associate { it.uuid to (it.donnees["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content }
        fun surLeNas() = (
            Json.parseToJsonElement(
                python(
                    "import json; from bibliotheque.models import Annotation; print(json.dumps({str(a.uuid): a.donnees['couleur'] " +
                        "for a in Annotation.objets_actifs.filter(utilisateur__username__in=['noa', 'camille'], type='trait')}))",
                ).lines().last(),
            ) as JsonObject
            ).mapValues { it.value.jsonPrimitive.content }
        fun acces(verbe: String) = python(
            "from django.contrib.auth import get_user_model; from bibliotheque import droits; from bibliotheque.models import Ensemble; " +
                "print(droits.$verbe(get_user_model().objects.get(username='noa'), Ensemble.objects.get(nom='Groupe pop')))",
        ).lines().last().let { assertEquals("True", it) }
        fun horsLigne(oui: Boolean) {
            n.horsLigne = oui
            n.client = n.nouveauClient()
        }

        // 1. Deux annotations, un favori et une setlist à elle, acquittés ; une annotation de Camille, du même cercle.
        val retouchee = annoter(partiePop, "#000000")
        val gommee = annoter(partiePop, "#0000C0")
        val favori = Identifiants.favori(n.profil, pop)
        n.moteur.creer(TypesObjet.FAVORI, favori, JsonObject(mapOf("utilisateur" to JsonPrimitive(n.profil), "oeuvre" to JsonPrimitive(pop))))
        val setlist = UUID.randomUUID().toString()
        n.moteur.creer(
            TypesObjet.SETLIST, setlist,
            JsonObject(
                mapOf(
                    "titre" to JsonPrimitive("Travail de Noa"), "type" to JsonPrimitive("autre"),
                    "elements" to JsonArray(
                        listOf(JsonObject(mapOf("cle" to JsonPrimitive("e1"), "type" to JsonPrimitive("oeuvre"), "oeuvre" to JsonPrimitive(pop)))),
                    ),
                ),
            ),
        )
        val debut = n.synchroniser()
        assertEquals(debut.resultats.toString(), mapOf(Statuts.APPLIQUE to 4), debut.statuts)
        val deCamille = python(
            "from django.contrib.auth import get_user_model; from bibliotheque.models import Annotation, Partie; " +
                "print(Annotation.objects.create(utilisateur=get_user_model().objects.get(username='camille'), " +
                "partie=Partie.objects.get(uuid='$partiePop'), page=0, type='trait', donnees={'couleur': '#C00000', 'epaisseur': 0.003, " +
                "'points': [[0.1, 0.1, 0.5], [0.2, 0.2, 0.5]]}).uuid)",
        ).lines().last()
        assertEquals(IssueSynchro.TERMINEE, n.synchroniser().issue)
        assertEquals("#C00000", surLaTablette()[deCamille])

        // 2. Hors ligne : une annotation nouvelle, une retouchée, une gommée sur le morceau du groupe, une autre sur
        //    l'harmonie, et le lieu de sa setlist. Pendant ce temps, l'administrateur lui retire le groupe.
        horsLigne(true)
        val nouvelle = annoter(partiePop, "#008000")
        retoucher(retouchee, "#C00000")
        n.moteur.supprimer(gommee)
        val ailleurs = annoter(partieHarmonie, "#000000")
        n.moteur.modifier(setlist, JsonObject(mapOf("lieu" to JsonPrimitive("Maison"))))
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, n.synchroniser().issue)
        acces("fermer_formation")

        // 3. Retour du réseau : tout est accepté, puis le groupe quitte la tablette. Les annotations de Noa restent.
        horsLigne(false)
        val retrait = n.synchroniser()
        assertEquals(retrait.message, IssueSynchro.TERMINEE, retrait.issue)
        assertEquals(mapOf(Statuts.APPLIQUE to 5), retrait.statuts)
        assertEquals(setOf("Harmonie de démonstration"), formations())
        assertEquals(null, oeuvre("Greensleeves"))
        assertTrue("les parties du groupe sont parties", parties(pop).isEmpty())
        assertEquals("son PDF n'est plus donné", 404, codeFichier())
        val siennes = mapOf(retouchee to "#C00000", nouvelle to "#008000", ailleurs to "#000000")
        assertEquals(siennes, surLaTablette())
        assertEquals(siennes + (deCamille to "#C00000"), surLeNas().filterKeys { it in siennes || it == deCamille || it == gommee })
        assertFalse("pas de garde-fou", n.depot.etat().gardeFou)

        // 4. Synchro suivante : rien à renvoyer, rien à retirer.
        assertTrue(n.synchroniser().resultats.isEmpty())
        assertEquals(siennes, surLaTablette())

        // 5. Accès rendu : le groupe revient avec toutes les annotations, même celle de Camille.
        acces("ouvrir_formation")
        assertEquals(IssueSynchro.TERMINEE, n.synchroniser().issue)
        assertEquals(setOf("Harmonie de démonstration", "Groupe pop"), formations())
        assertEquals(pop, oeuvre("Greensleeves"))
        assertTrue(parties(pop).any { it.uuid == partiePop })
        assertEquals(200, codeFichier())
        assertEquals(siennes + (deCamille to "#C00000"), surLaTablette())
        assertEquals("Maison", texte(n, setlist, "lieu"))
        assertFalse(n.depot.ligne(favori)!!.supprime)

        // 6. Retiré puis rendu sans que la tablette, éteinte, l'apprenne : ses retouches passent aussi.
        horsLigne(true)
        retoucher(nouvelle, "#0000C0")
        val derniere = annoter(partiePop, "#808080")
        acces("fermer_formation")
        acces("ouvrir_formation")
        horsLigne(false)
        assertEquals(mapOf(Statuts.APPLIQUE to 2), n.synchroniser().statuts)
        val finales = siennes + mapOf(nouvelle to "#0000C0", derniere to "#808080", deCamille to "#C00000")
        assertEquals(finales, surLaTablette())
        assertEquals(finales, surLeNas().filterKeys { it in finales || it == gommee })
        assertTrue(n.moteur.file().isEmpty())
        assertTrue("aucun rejet : ${n.depot.rejets()}", n.depot.rejets().isEmpty())
        assertEquals(
            "aucun conflit", "0",
            python("from bibliotheque.models import Historique; print(Historique.objects.filter(action__in=['conflit', 'rejet'], utilisateur__username='noa').count())").lines().last(),
        )
    }
}
