package fr.partitions.lecteur.donnees

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.Rejet
import fr.partitions.noyau.synchro.ServeurSimule
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant

/**
 * DepotRoom : chaque règle du dépôt (transactions, tirage, envoi, accusé, rebasage, ligne en attente
 * protégée, réinitialisation) avec le vrai moteur du noyau et le NAS simulé du noyau.
 */
@RunWith(AndroidJUnit4::class)
class DepotRoomTest {
    private lateinit var base: BaseLecteur
    private lateinit var depot: DepotRoom
    private val serveur = ServeurSimule(Instant.parse("2026-12-21T18:00:00Z"))
    private val profil = "11111111-1111-4111-8111-111111111111"
    private val oeuvre = "22222222-2222-4222-8222-222222222222"
    private val partie = "33333333-3333-4333-8333-333333333333"
    private val horloges = object : Horloges {
        override fun maintenant(): Instant = serveur.maintenant
        override fun ecouleMs() = 1_000L
        override fun boot(): Long? = 1
    }
    private lateinit var api: ApiServeurSimule
    private lateinit var moteur: MoteurSynchro
    private lateinit var ecritures: EcrituresLocales

    @Before
    fun preparer() {
        base = BaseLecteur.enMemoire(ApplicationProvider.getApplicationContext())
        depot = DepotRoom(base) { serveur.maintenant }
        depot.ecrireEtat(EtatSynchro(utilisateur = profil, epoque = serveur.epoque))
        serveur.creerObjet("utilisateur", profil, buildJsonObject { put("nom_affiche", "Camille"); put("couleur", "#1F4E79") })
        serveur.creerObjet("oeuvre", oeuvre, buildJsonObject { put("titre", "La Marche de Radetzky"); put("compositeur", "Johann Strauss père") })
        serveur.creerObjet("partie", partie, buildJsonObject {
            put("oeuvre", oeuvre); put("libelle", "Clarinette 1")
            put("fichier", buildJsonObject { put("sha256", "c197a4f2"); put("taille", 1000); put("nb_pages", 3) })
        })
        api = ApiServeurSimule(serveur, profil)
        moteur = MoteurSynchro(depot, api, horloges, limite = 2, verrou = Mutex())
        ecritures = EcrituresLocales(depot, horloges, Dispatchers.Unconfined)
    }

    @After
    fun fermer() = base.close()

    private fun annotation(page: Int = 0) = buildJsonObject {
        put("utilisateur", profil); put("partie", partie); put("page", page); put("type", "trait")
        put("donnees", buildJsonObject { put("couleur", "#000000") })
    }

    @Test
    fun `une ligne de chaque type fait l'aller-retour, colonnes recopiees comprises`() {
        for ((i, type) in TypesObjet.TOUS.withIndex()) {
            val ligne = LigneLocale(
                type = type, uuid = "uuid-$i", donnees = buildJsonObject { put("titre", "Titre $i"); put("page", i) },
                supprime = i % 2 == 0, revisionBase = i.toLong(), donneesBase = buildJsonObject { put("titre", "Base") },
                versionLocale = 3, versionEnvoyee = 2, auteur = profil, modifieLe = "2026-12-21T18:00:00Z", ecouleMs = 12, boot = 4,
                idChangement = "id-$i", idVersion = 3,
            )
            depot.ecrire(ligne)
            assertEquals(type, ligne, depot.ligne(ligne.uuid))
        }
        assertEquals(TypesObjet.TOUS.size, depot.lignes().size)
        assertEquals(TypesObjet.TOUS.size, depot.lignesEnAttente().size)
        assertEquals(TypesObjet.TOUS.size, base.objets().compter())
        // Colonnes recopiées pour les tris et recherches.
        assertEquals("Titre 4", base.oeuvres().parUuid("uuid-4")!!.titre)
        assertEquals(10, base.annotations().parUuid("uuid-10")!!.page)
    }

    @Test
    fun `retirer efface la ligne et son index, un uuid inconnu ne fait rien`() {
        depot.ecrire(LigneLocale(TypesObjet.FAVORI, "f1", buildJsonObject { put("oeuvre", oeuvre) }))
        depot.retirer("f1")
        depot.retirer("inconnu")
        assertNull(depot.ligne("f1"))
        assertEquals(0, base.objets().compter())
        assertEquals(0, base.favoris().compter())
    }

    @Test
    fun `une transaction est tout ou rien`() {
        try {
            depot.transaction {
                depot.ecrire(LigneLocale(TypesObjet.ANNOTATION, "a1", annotation()))
                depot.ecrireEtat(depot.etat().copy(curseur = 99))
                depot.ajouterVus(listOf("a1"))
                depot.ajouterRejet(Rejet("a1", TypesObjet.ANNOTATION, null, "proprietaire", "refusé", "{}", "2026-12-21T18:00:00Z"))
                error("coupure en pleine écriture")
            }
            fail("l'exception doit remonter")
        } catch (e: IllegalStateException) {
            assertEquals("coupure en pleine écriture", e.message)
        }
        assertNull(depot.ligne("a1"))
        assertEquals(0L, depot.etat().curseur)
        assertTrue(depot.vus().isEmpty())
        assertTrue(depot.rejets().isEmpty())
        // Une transaction réussie renvoie la valeur du bloc.
        assertEquals(42, depot.transaction { depot.ecrireEtat(depot.etat().copy(curseur = 7)); 42 })
        assertEquals(7L, depot.etat().curseur)
    }

    @Test
    fun `tirage, chaque page et son curseur sont ecrits ensemble`() {
        moteur.tirerSeulement()
        assertEquals(serveur.compteur, depot.etat().curseur)
        assertEquals("La Marche de Radetzky", base.oeuvres().parUuid(oeuvre)!!.titre)
        val p = base.parties().parUuid(partie)!!
        assertEquals("c197a4f2", p.sha256)
        assertEquals(3, p.nbPages)
        assertEquals(oeuvre, p.oeuvre)
        assertFalse(depot.ligne(partie)!!.enAttente)
    }

    @Test
    fun `envoi puis accuse, la ligne n'est plus en attente et garde sa revision`() {
        moteur.tirerSeulement()
        val creee = runBlocking { ecritures.creerAnnotation(partie, 1, "trait", buildJsonObject { put("couleur", "#000000") }) }
        assertTrue(depot.ligne(creee.uuid)!!.enAttente)
        assertEquals(profil, depot.ligne(creee.uuid)!!.auteur)
        val bilan = moteur.envoyer()
        assertEquals(mapOf("applique" to 1), bilan.statuts)
        val apres = depot.ligne(creee.uuid)!!
        assertFalse(apres.enAttente)
        assertEquals(serveur.objets[creee.uuid]!!.revision, apres.revisionBase)
        assertTrue(depot.lignesEnAttente().isEmpty())
    }

    @Test
    fun `rebasage, une modification faite pendant l'envoi reste en attente`() {
        moteur.tirerSeulement()
        val creee = runBlocking { ecritures.creerAnnotation(partie, 0, "trait", buildJsonObject { put("couleur", "#000000") }) }
        api.pendant = {
            api.pendant = null
            runBlocking { ecritures.modifierAnnotation(creee.uuid, buildJsonObject { put("couleur", "#C00000") }) }
        }
        moteur.envoyer()
        val apres = depot.ligne(creee.uuid)!!
        assertTrue("la modification faite pendant l'envoi n'est pas perdue", apres.enAttente)
        assertEquals("#C00000", (apres.donnees["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)
        assertEquals(serveur.objets[creee.uuid]!!.revision, apres.revisionBase)
        moteur.envoyer()
        assertFalse(depot.ligne(creee.uuid)!!.enAttente)
        assertEquals("#C00000", (serveur.objets[creee.uuid]!!.donnees["donnees"] as JsonObject)["couleur"]!!.jsonPrimitive.content)
    }

    @Test
    fun `une ligne en attente n'est jamais ecrasee par le tirage`() {
        moteur.tirerSeulement()
        runBlocking { ecritures.modifierPages(partie, mapOf(1 to buildJsonObject { put("rotation", 90) })) }
        // Le NAS change la même partie (libellé) entre-temps.
        serveur.creerObjet("partie", partie, buildJsonObject {
            put("oeuvre", oeuvre); put("libelle", "Clarinette 1 (nouvelle édition)")
            put("fichier", buildJsonObject { put("sha256", "c197a4f2"); put("taille", 1000); put("nb_pages", 3) })
        })
        moteur.tirerSeulement()
        val locale = depot.ligne(partie)!!
        assertTrue(locale.enAttente)
        assertEquals("Clarinette 1", locale.donnees["libelle"]!!.jsonPrimitive.content)
        assertEquals(90, (locale.donnees["pages"] as kotlinx.serialization.json.JsonArray)[1].let { it as JsonObject }["rotation"]!!.jsonPrimitive.int)
        assertEquals(serveur.compteur, depot.etat().curseur)
    }

    @Test
    fun `reinitialisation, les lignes absentes du NAS partent sauf celles en attente`() {
        moteur.tirerSeulement()
        val gardee = runBlocking { ecritures.creerAnnotation(partie, 2, "trait", buildJsonObject { put("couleur", "#000000") }) }
        // Une partie que le NAS a oubliée (purge) et un seuil passé au-dessus du curseur : réinitialisation.
        depot.ecrire(LigneLocale(TypesObjet.OEUVRE, "oubliee", buildJsonObject { put("titre", "Oubliée") }, revisionBase = 1, versionLocale = 0))
        serveur.seuil = serveur.compteur + 1
        serveur.creerObjet("oeuvre", "44444444-4444-4444-8444-444444444444", buildJsonObject { put("titre", "Greensleeves") })
        moteur.tirerSeulement()
        assertNull("absente du NAS : retirée", depot.ligne("oubliee"))
        assertTrue("en attente : gardée", depot.ligne(gardee.uuid)!!.enAttente)
        assertEquals("Greensleeves", base.oeuvres().parUuid("44444444-4444-4444-8444-444444444444")!!.titre)
        assertNull(depot.etat().modeComplet)
        assertTrue(depot.vus().isEmpty())
    }

    @Test
    fun `etat de synchro, vus et rejets sont gardes`() {
        val etat = EtatSynchro(
            utilisateur = profil, curseur = 12, seuil = 3, epoque = "e1", adresses = listOf("http://192.168.1.20:8050", "https://exemple.invalid"),
            jetonRefuse = true, majRequise = true, modeComplet = "reinitialisation", depuisComplet = 5, seuilComplet = 2, epoqueCible = "e2",
            derniereSynchro = "2026-12-21T18:00:00Z", gardeFou = true,
        )
        depot.ecrireEtat(etat)
        assertEquals(etat, depot.etat())
        depot.ajouterVus((1..1200).map { "v$it" })
        depot.ajouterVus(listOf("v1"))
        assertEquals(1200, depot.vus().size)
        depot.viderVus()
        assertTrue(depot.vus().isEmpty())
        val rejet = Rejet("a1", TypesObjet.ANNOTATION, "c1", "proprietaire", "Ce n'est pas votre annotation.", "{}", "2026-12-21T18:00:00Z")
        depot.ajouterRejet(rejet)
        assertEquals(listOf(rejet), depot.rejets())
    }

    @Test
    fun `le journal est borne et ses niveaux sont ceux de l'API`() {
        depot.journal("avertissement", "garde-fou")
        assertEquals(NiveauxJournal.ATTENTION, base.journal().aEnvoyer(10).single().niveau)
        repeat(DepotRoom.LIGNES_JOURNAL + 300) { depot.journal("info", "ligne $it") }
        assertTrue(base.journal().compter() <= DepotRoom.LIGNES_JOURNAL + 100)
    }

    @Test
    fun `une annotation sans appairage est refusee clairement`() {
        depot.ecrireEtat(EtatSynchro())
        try {
            runBlocking { ecritures.creerAnnotation(partie, 0, "trait", JsonObject(emptyMap())) }
            fail("doit refuser")
        } catch (e: TabletteNonAppairee) {
            assertTrue(e.message!!.contains("pas encore reliée"))
        }
        assertTrue(depot.lignes().isEmpty())
    }

    @Test
    fun `favori, choix de partie et lecture ont des uuid deterministes et se modifient`() = runBlocking {
        moteur.tirerSeulement()
        val favori = ecritures.definirFavori(oeuvre, true)!!
        assertEquals(fr.partitions.noyau.regles.Identifiants.favori(profil, oeuvre), favori.uuid)
        assertTrue(ecritures.definirFavori(oeuvre, false)!!.supprime)
        // Remis en favori avant l'envoi : la même ligne « ressuscite », la version monte.
        val remis = ecritures.definirFavori(oeuvre, true)!!
        assertFalse(remis.supprime)
        assertEquals(3L, remis.versionLocale)
        assertNull("retirer un favori qui n'existe pas ne crée rien", ecritures.definirFavori(java.util.UUID.randomUUID().toString(), false))

        val choix = ecritures.choisirPartie(oeuvre, null, partie)
        assertEquals(partie, choix.donnees["partie"]!!.jsonPrimitive.content)
        val tacet = ecritures.choisirPartie(oeuvre, null, null)
        assertEquals(choix.uuid, tacet.uuid)
        assertEquals(kotlinx.serialization.json.JsonNull, tacet.donnees["partie"])

        val lecture = ecritures.enregistrerLecture(partie, 2)
        val encore = ecritures.enregistrerLecture(partie, 5)
        assertEquals(lecture.uuid, encore.uuid)
        assertEquals(5, base.lectures().parUuid(lecture.uuid)!!.dernierePosition)

        // Tout part et tout est accepté par le NAS simulé (mêmes règles que le serveur).
        val bilan = moteur.envoyer()
        assertEquals(mapOf("applique" to 3), bilan.statuts)
        assertTrue(depot.lignesEnAttente().isEmpty())
        Unit
    }

    @Test
    fun `morceau archive, remis en cours, archive a nouveau - une seule ligne, envoyee au NAS`() = runBlocking {
        val (formation, autreFormation) = List(2) { java.util.UUID.randomUUID().toString() }
        for (f in listOf(formation, autreFormation)) serveur.creerObjet("ensemble", f, buildJsonObject { put("nom", "Harmonie") })
        moteur.tirerSeulement()
        assertNull("remettre en cours un morceau qui l'est déjà ne crée rien", ecritures.definirArchive(formation, oeuvre, false))
        val archive = ecritures.definirArchive(formation, oeuvre, true)!!
        assertEquals(fr.partitions.noyau.regles.Identifiants.morceauArchive(profil, formation, oeuvre), archive.uuid)
        val ligne = base.morceauxArchives().parUuid(archive.uuid)!!
        assertEquals(listOf(profil, formation, oeuvre), listOf(ligne.utilisateur, ligne.ensemble, ligne.oeuvre))
        assertEquals("deux touchers : rien de plus à envoyer", 1L, ecritures.definirArchive(formation, oeuvre, true)!!.versionLocale)
        assertTrue(ecritures.definirArchive(formation, oeuvre, false)!!.supprime)
        val encore = ecritures.definirArchive(formation, oeuvre, true)!!
        assertEquals(archive.uuid, encore.uuid)
        assertFalse(encore.supprime)
        // Une autre formation : un autre objet (« pour moi, dans cette formation »).
        assertTrue(ecritures.definirArchive(autreFormation, oeuvre, true)!!.uuid != archive.uuid)
        assertEquals(mapOf("applique" to 2), moteur.envoyer().statuts)
        assertTrue(depot.lignesEnAttente().isEmpty())
        Unit
    }

    @Test
    fun `setlist creee puis modifiee depuis la tablette`() = runBlocking {
        moteur.tirerSeulement()
        val creee = ecritures.creerSetlist(
            fr.partitions.noyau.modeles.DonneesSetlist(
                titre = "Concert de printemps", type = "concert", date = "2027-04-10", lieu = "Salle des fêtes",
                elements = listOf(fr.partitions.noyau.modeles.ElementSetlist(cle = "e1", type = "oeuvre", oeuvre = oeuvre)),
            ),
        )
        assertEquals("", creee.donnees["notes"]!!.jsonPrimitive.content) // création complète, champs par défaut compris
        assertEquals("2027-04-10", base.setlists().parUuid(creee.uuid)!!.date)
        assertEquals(mapOf("applique" to 1), moteur.envoyer().statuts)
        assertTrue(ecritures.changerSetlist(creee.uuid) { it.copy(date = "2027-04-11") })
        assertEquals(mapOf("applique" to 1), moteur.envoyer().statuts)
        assertEquals("2027-04-11", serveur.objets[creee.uuid]!!.donnees["date"]!!.jsonPrimitive.content)
        Unit
    }

    @Test
    fun `une setlist changee de plusieurs cotes au meme instant garde tout`() = runBlocking {
        moteur.tirerSeulement()
        val setlist = ecritures.creerSetlist(fr.partitions.noyau.modeles.DonneesSetlist(titre = "Concert de printemps")).uuid
        val enParallele = EcrituresLocales(depot, horloges, Dispatchers.IO)
        coroutineScope {
            repeat(30) { n ->
                launch {
                    enParallele.changerSetlist(setlist) {
                        it.copy(elements = it.elements + fr.partitions.noyau.modeles.ElementSetlist(cle = "e$n", type = "oeuvre", oeuvre = oeuvre))
                    }
                }
            }
        }
        assertEquals(30, (depot.ligne(setlist)!!.donnees["elements"] as JsonArray).size)
        val version = depot.ligne(setlist)!!.versionLocale
        assertTrue(ecritures.changerSetlist(setlist) { null })
        assertTrue(ecritures.changerSetlist(setlist) { it.copy() })
        assertEquals("rien de changé : rien de plus à envoyer", version, depot.ligne(setlist)!!.versionLocale)
        ecritures.supprimer(setlist)
        assertFalse("une setlist supprimée ne se change plus", ecritures.changerSetlist(setlist) { it.copy(titre = "Autre") })
        assertFalse(ecritures.changerSetlist("99999999-9999-4999-8999-999999999999") { it.copy(titre = "Autre") })
        Unit
    }

    @Test
    fun `ordre de lecture et rognage independant d'une partie`() = runBlocking {
        moteur.tirerSeulement()
        ecritures.modifierOrdreLecture(partie, listOf(0, 1, 0, 1, 2))
        ecritures.modifierRognageIndependant(partie, true)
        assertEquals(mapOf("applique" to 1), moteur.envoyer().statuts)
        assertEquals(JsonPrimitive(true), serveur.objets[partie]!!.donnees["rognage_independant"])
        ecritures.modifierOrdreLecture(partie, null)
        assertEquals(kotlinx.serialization.json.JsonNull, depot.ligne(partie)!!.donnees["ordre_lecture"])
        Unit
    }
}
