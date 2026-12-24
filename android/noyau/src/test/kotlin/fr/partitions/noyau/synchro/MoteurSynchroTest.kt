package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.Decoupe
import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.ReglagePage
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.modeles.UtilisateurDistant
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/** Règles du moteur que les scénarios partagés ne couvrent pas (§12.3) : erreurs, lots, scène, verrou. */
class MoteurSynchroTest {
    private val horloges = object : Horloges {
        override fun maintenant(): Instant = Instant.parse("2026-12-21T10:00:00Z")
        override fun ecouleMs() = 5_000L
        override fun boot(): Long? = 1
    }

    /**
     * Un faux NAS minimal : il applique tout, et sait refuser un lot trop gros ou un jeton, avoir une
     * panne passagère sur un changement (« erreur_serveur ») et demander une réinitialisation.
     */
    private class FauxNas : ApiSynchro {
        var serveur = EtatServeur(version = "1", revision = 0, epoque = "e1")
        var erreur: Exception? = null
        var maxParLot = Int.MAX_VALUE
        var revision = 0L
        var pannes = 0 // changements refusés en « erreur_serveur »
        var reinitialiser = false // un tirage normal répond « reinitialiser » (seuil au-dessus du curseur)
        var motif: String? = null // pourquoi ; absent d'un NAS plus ancien
        var restauration: Long? = null // compteur de la sauvegarde restaurée (§6.5) ; null : pas publié
        var refus: String? = null // le prochain changement est refusé avec ce code
        val envois = mutableListOf<RequeteEnvoi>()
        val tirages = mutableListOf<Long>()
        val etats = mutableListOf<RequeteMoi>()
        var objets = listOf<ObjetSynchro>()

        override fun moi(): ReponseMoi {
            erreur?.let { throw it }
            return ReponseMoi(serveur = serveur.copy(revision = revision), adresses = listOf("http://192.168.1.2:8050"))
        }

        override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage {
            erreur?.let { throw it }
            tirages += depuis
            if (reinitialiser && !complet) return ReponseTirage(revision = 0, revisionServeur = revision, epoque = serveur.epoque, reinitialiser = true, motif = motif)
            return ReponseTirage(revision = maxOf(depuis, revision), epoque = serveur.epoque, objets = objets.filter { it.revision > depuis }, revisionRestauration = restauration)
        }

        override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
            erreur?.let { throw it }
            envois += requete
            if (requete.changements.size > maxParLot) throw ErreurApi(413, "requete_trop_grosse")
            return ReponseEnvoi(
                requete.changements.map {
                    refus?.let { code ->
                        refus = null
                        return@map ResultatChangement(it.uuid, it.idChangement, Statuts.REFUSE, erreur = code, message = "Refusé.")
                    }
                    if (pannes > 0) {
                        pannes--
                        return@map ResultatChangement(it.uuid, it.idChangement, Statuts.REFUSE, erreur = "erreur_serveur", message = "Le serveur n'a pas pu enregistrer cette modification. (détail n° 1A2B)")
                    }
                    revision++
                    ResultatChangement(it.uuid, it.idChangement, Statuts.APPLIQUE, revision = revision, objet = ObjetSynchro(it.type, it.uuid, revision, it.supprime, donnees = fusion(it)))
                },
            )
        }

        /** L'objet final, comme le NAS : la version connue, plus les champs reçus (pages page par page). */
        private fun fusion(changement: fr.partitions.noyau.modeles.Changement): JsonObject {
            val avant = objets.firstOrNull { it.uuid == changement.uuid }?.donnees ?: JsonObject(emptyMap())
            val resultat = LinkedHashMap(avant)
            for ((cle, valeur) in changement.donnees) {
                if (cle == "pages" && valeur is JsonObject) {
                    val pages = (avant["pages"] as? JsonArray)?.toMutableList() ?: mutableListOf()
                    for ((i, reglages) in valeur) pages[i.toInt()] = JsonObject((pages[i.toInt()] as JsonObject) + (reglages as JsonObject))
                    resultat["pages"] = JsonArray(pages)
                } else {
                    resultat[cle] = valeur
                }
            }
            return JsonObject(resultat)
        }

        override fun modifierMoi(requete: RequeteMoi): ReponseMoi {
            etats += requete
            return moi()
        }
    }

    private fun annotation(i: Int) = JsonObject(mapOf("utilisateur" to JsonPrimitive("U"), "partie" to JsonPrimitive("p1"), "page" to JsonPrimitive(i), "type" to JsonPrimitive("trait")))

    private fun moteur(depot: Depot, nas: ApiSynchro, scene: () -> Boolean = { false }, versionCode: Long? = null, verrou: Mutex = Mutex()) =
        MoteurSynchro(depot, nas, horloges, scene, versionCode = versionCode, verrou = verrou)

    private fun depot() = DepotMemoire().apply { ecrireEtat(etat().copy(utilisateur = "U", epoque = "e1")) }

    @Test
    fun `un 401 suspend la synchro sans rien effacer`() {
        val depot = depot()
        val nas = FauxNas()
        val m = moteur(depot, nas)
        repeat(3) { m.creer(TypesObjet.ANNOTATION, "a$it", annotation(it)) }
        nas.erreur = ErreurApi(401, "jeton_invalide")
        val bilan = m.synchroniser()
        assertEquals(IssueSynchro.JETON_REFUSE, bilan.issue)
        assertEquals("Tablette déconnectée du NAS : reliez-la de nouveau.", bilan.message)
        // Le journal s'affiche dans « Derniers événements » : une phrase claire, sans code ni jargon.
        assertTrue(depot.journal.toString(), depot.journal.contains(
            "avertissement : Le NAS ne reconnaît plus cette tablette : synchronisation suspendue, rien n'a été effacé. " +
                "Reliez-la de nouveau au NAS.",
        ))
        assertTrue(depot.journal.none { "401" in it || "jeton" in it.lowercase() })
        assertTrue(depot.etat().jetonRefuse)
        assertEquals(3, m.file().size)
        assertEquals(3, depot.lignes().size)
        // Tant que la tablette n'est pas ré-appairée, aucune requête ne part.
        nas.erreur = null
        assertEquals(IssueSynchro.JETON_REFUSE, m.synchroniser().issue)
        assertTrue(nas.envois.isEmpty())
        // Ré-appairage (même compte, même époque) : tout repart.
        m.apresAppairage("U", "e1")
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
        assertTrue(m.file().isEmpty())
        assertEquals(3, depot.lignes().size)
    }

    @Test
    fun `un 413 coupe le lot en deux jusqu'a passer`() {
        val depot = depot()
        val nas = FauxNas().apply { maxParLot = 3 }
        val m = moteur(depot, nas)
        repeat(10) { m.creer(TypesObjet.ANNOTATION, "a$it", annotation(it)) }
        val bilan = m.synchroniser()
        assertEquals(IssueSynchro.TERMINEE, bilan.issue)
        assertEquals(10, bilan.statuts[Statuts.APPLIQUE])
        assertTrue(m.file().isEmpty())
        assertEquals(listOf(10, 5, 2, 3, 5, 2, 3), nas.envois.map { it.changements.size })
        // Le même changement garde son id_changement d'un essai à l'autre (le NAS reconnaît un renvoi).
        val ids = nas.envois.flatMap { r -> r.changements.map { it.uuid to it.idChangement } }.groupBy({ it.first }, { it.second })
        assertTrue(ids.values.all { it.toSet().size == 1 })
    }

    @Test
    fun `un changement seul trop gros reste sur la tablette, note au journal`() {
        val depot = depot()
        val nas = FauxNas().apply { maxParLot = 0 }
        val m = moteur(depot, nas)
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
        assertEquals(1, m.file().size)
        assertTrue(depot.journal.any { "trop gros" in it })
    }

    @Test
    fun `mode scene, la synchro ne part pas, ou s'arrete proprement entre deux lots`() {
        val depot = depot()
        val nas = FauxNas()
        var scene = true
        val m = moteur(depot, nas, scene = { scene })
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        assertEquals(IssueSynchro.SCENE, m.synchroniser().issue)
        assertTrue(nas.envois.isEmpty() && nas.tirages.isEmpty())

        // Entrée en scène pendant la suite (téléchargements) : arrêt sans PATCH /moi.
        scene = false
        val avecSuite = MoteurSynchro(depot, nas, horloges, { scene }, suite = { continuer ->
            scene = true
            assertFalse(continuer())
            null
        }, verrou = Mutex())
        assertEquals(IssueSynchro.SCENE, avecSuite.synchroniser().issue)
        assertTrue(nas.etats.isEmpty())
        assertTrue("l'envoi fait avant reste acquis", avecSuite.file().isEmpty())
    }

    @Test
    fun `une seule synchro a la fois`() {
        val verrou = Mutex()
        val depot = depot()
        val nas = FauxNas()
        val m = moteur(depot, nas, verrou = verrou)
        assertTrue(verrou.tryLock())
        assertEquals(IssueSynchro.DEJA_EN_COURS, m.synchroniser().issue)
        assertTrue(nas.tirages.isEmpty())
        verrou.unlock()
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
    }

    @Test
    fun `sous la version minimale, la synchro attend la mise a jour`() {
        val depot = depot()
        val nas = FauxNas().apply { serveur = serveur.copy(versionAppMinimale = 12) }
        val m = moteur(depot, nas, versionCode = 11)
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        val bilan = m.synchroniser()
        assertEquals(IssueSynchro.MAJ_REQUISE, bilan.issue)
        assertTrue(depot.etat().majRequise)
        assertTrue(nas.envois.isEmpty())
        assertEquals(1, m.file().size)
        // Après la mise à jour :
        val apres = moteur(depot, nas, versionCode = 12)
        assertEquals(IssueSynchro.TERMINEE, apres.synchroniser().issue)
        assertFalse(depot.etat().majRequise)
        // 426 en cours de route : même effet.
        nas.erreur = ErreurApi(426, "version_trop_ancienne")
        assertEquals(IssueSynchro.MAJ_REQUISE, apres.synchroniser().issue)
    }

    @Test
    fun `NAS injoignable, rien ne change et le message rassure`() {
        val depot = depot()
        val nas = FauxNas().apply { erreur = NasInjoignable(NasInjoignable.TEXTE) }
        val m = moteur(depot, nas)
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        val bilan = m.synchroniser()
        assertEquals(IssueSynchro.NAS_INJOIGNABLE, bilan.issue)
        assertEquals("NAS éteint ou hors de portée : tout est disponible hors ligne.", bilan.message)
        assertEquals(1, m.file().size)
        assertFalse(depot.etat().jetonRefuse)
    }

    @Test
    fun `une synchro complete envoie l'etat de la tablette et retient les adresses`() {
        val depot = depot()
        val nas = FauxNas()
        val m = moteur(depot, nas)
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
        assertEquals(listOf("http://192.168.1.2:8050"), depot.etat().adresses)
        val etat = nas.etats.single().etat
        assertNotNull(etat)
        assertEquals(0, etat!!.enAttente)
        assertEquals("2026-12-21T10:00:00Z", depot.etat().derniereSynchro)
        // age_ms n'est envoyé que pour un changement fait depuis le même démarrage.
        assertEquals(0L, nas.envois.single().changements.single().ageMs)
    }

    @Test
    fun `un refus erreur_serveur garde le changement, le renvoie avec le meme id et survit a une reinitialisation`() {
        // Fiche noyau n° 2 : avant, le changement allait dans les rejets, ne repartait jamais, puis la
        // réinitialisation suivante effaçait l'annotation de la tablette.
        val depot = depot()
        val nas = FauxNas().apply { pannes = 2 }
        val m = moteur(depot, nas)
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(1))
        val bilan = m.synchroniser()
        assertEquals(mapOf(Statuts.REFUSE to 1), bilan.statuts)
        assertEquals("gardé en attente", 1, m.file().size)
        assertTrue("pas dans les rejets", depot.rejets().isEmpty())
        assertTrue(depot.journal.any { "renvoyé à la prochaine synchro" in it })
        // Le NAS demande une réinitialisation et refuse encore une fois : la ligne absente du NAS reste.
        nas.reinitialiser = true
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
        assertNotNull(depot.ligne("a1"))
        assertEquals(1, m.file().size)
        // NAS réparé : renvoyé, avec le même id_changement à chaque essai (le NAS reconnaît un renvoi).
        nas.reinitialiser = false
        assertEquals(mapOf(Statuts.APPLIQUE to 1), m.synchroniser().statuts)
        assertTrue(m.file().isEmpty())
        assertEquals(3, nas.envois.size)
        assertEquals(1, nas.envois.map { it.changements.single().idChangement }.toSet().size)
        assertTrue(depot.rejets().isEmpty())
    }

    private fun partie(i: Int, revision: Long = 10L + i) = ObjetSynchro(
        TypesObjet.PARTIE, "p$i", revision,
        donnees = JsonObject(mapOf("pages" to JsonArray(listOf(JsonObject(mapOf("rotation" to JsonPrimitive(0))))))),
    )

    @Test
    fun `garde-fou des 50 pour cent, la personne confirme et l'indicateur retombe`() {
        // Fiche noyau n° 4 : avant, rien ne permettait de confirmer et gardeFou restait levé pour toujours.
        val depot = depot()
        val nas = FauxNas().apply { objets = (1..4).map { partie(it) }; revision = 20 }
        val m = moteur(depot, nas)
        assertEquals("rien à confirmer", IssueSynchro.TERMINEE, m.confirmerRetrait().issue)
        assertTrue(nas.tirages.isEmpty())
        m.synchroniser()
        assertEquals(4, depot.lignes().size)
        // Le NAS n'a plus qu'une partie sur quatre et demande une réinitialisation.
        nas.objets = listOf(partie(1)); nas.revision = 40; nas.reinitialiser = true
        m.synchroniser()
        assertTrue(depot.etat().gardeFou)
        assertEquals(4, depot.lignes().size)
        nas.reinitialiser = false
        m.synchroniser()
        assertTrue("toujours levé après une synchro normale", depot.etat().gardeFou)
        assertEquals(MoteurSynchro.TEXTE_GARDE_FOU, "Le NAS a beaucoup moins de partitions que la tablette : rien n'a été retiré.")
        // Confirmation : tirage complet, retrait sans garde-fou, indicateur baissé.
        assertEquals(IssueSynchro.TERMINEE, m.confirmerRetrait().issue)
        assertFalse(depot.etat().gardeFou)
        assertEquals(listOf("p1"), depot.lignes().map { it.uuid })
        assertNull(depot.etat().modeComplet)
        assertEquals(40L, depot.etat().curseur)
    }

    @Test
    fun `une reinitialisation qui retire normalement baisse l'indicateur du garde-fou`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = (1..4).map { partie(it) }; revision = 20 }
        val m = moteur(depot, nas)
        m.synchroniser()
        depot.ecrireEtat(depot.etat().copy(gardeFou = true))
        nas.objets = (1..3).map { partie(it) }; nas.revision = 40; nas.reinitialiser = true
        m.synchroniser()
        assertFalse(depot.etat().gardeFou)
        assertEquals(3, depot.lignes().size)
    }

    @Test
    fun `motif droits, un groupe ferme par l'administrateur part sans attendre la confirmation du garde-fou`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = (1..4).map { partie(it) }; revision = 20 }
        val m = moteur(depot, nas)
        m.synchroniser()
        // Trois parties sur quatre ne sont plus visibles : plus de la moitié, mais c'est voulu.
        nas.objets = listOf(partie(1)); nas.revision = 40; nas.reinitialiser = true; nas.motif = "droits"
        assertEquals(IssueSynchro.TERMINEE, m.synchroniser().issue)
        assertFalse(depot.etat().gardeFou)
        assertNull(depot.etat().modeComplet)
        assertEquals(40L, depot.etat().curseur)
        assertEquals(listOf("p1"), depot.lignes().map { it.uuid })
        assertTrue(depot.journal.toString(), depot.journal.contains("info : ${MoteurSynchro.DROITS_CHANGES}"))
        assertTrue("personne n'a rien confirmé", depot.journal.none { "confirmé par la personne" in it })
    }

    @Test
    fun `motif inconnu ou absent, le garde-fou des 50 pour cent protege comme avant`() {
        for (motif in listOf(null, "autre")) {
            val depot = depot()
            val nas = FauxNas().apply { objets = (1..4).map { partie(it) }; revision = 20 }
            val m = moteur(depot, nas)
            m.synchroniser()
            nas.objets = listOf(partie(1)); nas.revision = 40; nas.reinitialiser = true; nas.motif = motif
            m.synchroniser()
            assertTrue("$motif", depot.etat().gardeFou)
            assertEquals(4, depot.lignes().size)
        }
    }

    @Test
    fun `motif droits, une annotation en attente reste et part, meme si sa partie n'est plus visible`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(partie(1), partie(2)); revision = 20 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(0))
        nas.pannes = 1 // l'envoi échoue juste avant la réinitialisation
        nas.objets = listOf(partie(2)); nas.revision = 40; nas.reinitialiser = true; nas.motif = "droits"
        m.synchroniser()
        assertNull(depot.ligne("p1"))
        assertEquals(listOf("a1"), m.file().map { it.uuid })
        nas.reinitialiser = false
        assertEquals(mapOf(Statuts.APPLIQUE to 1), m.synchroniser().statuts)
        assertTrue(depot.rejets().isEmpty())
    }

    @Test
    fun `reinitialisation, une rotation en attente ne repart pas comme la creation d'une partie`() {
        // Avant : la partie absente du tirage complet repartait avec base_revision null, une création que le NAS
        // refuse toujours (« objet_efface ») même quand il a encore la partie : la rotation était perdue.
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(partie(1), partie(2), partie(3)); revision = 20 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.creer(TypesObjet.ANNOTATION, "a1", annotation(0))
        m.synchroniser() // a1 acquittée
        m.modifier("p1", JsonObject(mapOf("pages" to JsonObject(mapOf("0" to JsonObject(mapOf("rotation" to JsonPrimitive(90))))))))
        m.modifier("a1", JsonObject(mapOf("page" to JsonPrimitive(1))))
        nas.pannes = 2
        nas.objets = listOf(partie(2), partie(3)); nas.reinitialiser = true
        m.synchroniser()
        val p1 = depot.ligne("p1")!!
        assertTrue(p1.enAttente)
        assertEquals("la partie garde sa base", 11L, p1.revisionBase)
        assertNotNull(p1.donneesBase)
        assertNull("une annotation effacée du NAS, elle, se recrée", depot.ligne("a1")!!.revisionBase)
        nas.reinitialiser = false
        nas.objets = listOf(partie(1), partie(2), partie(3)) // le NAS l'avait toujours, sans la montrer à ce compte
        m.synchroniser()
        val envoyes = nas.envois.last().changements.associateBy { it.uuid }
        assertEquals(11L, envoyes.getValue("p1").baseRevision)
        assertNull(envoyes.getValue("a1").baseRevision)
    }

    private fun setlist(titre: String, lieu: String) = JsonObject(mapOf("titre" to JsonPrimitive(titre), "lieu" to JsonPrimitive(lieu)))

    @Test
    fun `reconciliation, une version acquittee qui differe du NAS repart sans base et datee de sa modification`() {
        // Fiche noyau n° 1 : les numéros de révision sont redonnés après une restauration ; on compare les contenus.
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 5, donnees = setlist("Concert", "Salle A"))); revision = 5 }
        var maintenant = Instant.parse("2026-12-21T10:00:00Z")
        val h = object : Horloges {
            override fun maintenant(): Instant = maintenant
            override fun ecouleMs() = 5_000L
            override fun boot(): Long? = null
        }
        val m = MoteurSynchro(depot, nas, h, verrou = Mutex())
        m.synchroniser()
        m.modifier("s1", JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))))
        m.synchroniser() // acquitté en révision 6 : NAS = tablette = « Concert de Noël / Salle A »
        // Restauration (nouvelle époque), puis retouche du lieu sur le site, qui reçoit la révision 6.
        maintenant = Instant.parse("2026-12-21T11:00:00Z")
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 6, donnees = setlist("Concert", "Salle B")))
        nas.revision = 6
        m.synchroniser()
        val renvoi = nas.envois.last().changements.single()
        assertEquals(MoteurSynchro.REVISION_INCONNUE, renvoi.baseRevision)
        assertEquals(setlist("Concert de Noël", "Salle A"), renvoi.donnees)
        assertEquals("tous les champs partent sans base : le NAS tranche par la date", JsonObject(emptyMap()), renvoi.base)
        assertEquals("datée de la vraie modification", "2026-12-21T10:00:00Z", renvoi.modifieLe)
    }

    @Test
    fun `reconciliation, une version tiree d'un autre appareil prend celle du NAS sans rien renvoyer`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 7, donnees = setlist("Concert de Noël", "Salle A"))); revision = 7 }
        val m = moteur(depot, nas)
        m.synchroniser()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 6, donnees = setlist("Concert", "Salle A")))
        nas.revision = 6
        m.synchroniser()
        assertTrue(nas.envois.isEmpty())
        assertEquals(setlist("Concert", "Salle A"), depot.ligne("s1")!!.donnees)
    }

    @Test
    fun `reconciliation, une ligne en attente sur une base que le NAS n'a plus garde la base de ses champs modifies`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 7, donnees = setlist("Concert de Noël", "Salle A"))); revision = 7 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.modifier("s1", JsonObject(mapOf("lieu" to JsonPrimitive("Kiosque"))))
        // Restauration : le NAS a une autre version que la base de la ligne en attente.
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 6, donnees = setlist("Concert", "Salle A")))
        nas.revision = 6
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals(MoteurSynchro.REVISION_INCONNUE, renvoi.baseRevision)
        assertEquals(setlist("Concert de Noël", "Kiosque"), renvoi.donnees)
        assertEquals("le lieu, modifié sur la tablette, garde sa base", JsonObject(mapOf("lieu" to JsonPrimitive("Salle A"))), renvoi.base)
    }

    @Test
    fun `reconciliation, une ligne en attente dont le NAS a encore la base part comme d'habitude`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 7, donnees = setlist("Concert", "Salle A"))); revision = 7 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.modifier("s1", JsonObject(mapOf("lieu" to JsonPrimitive("Kiosque"))))
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 4, donnees = setlist("Concert", "Salle A")))
        nas.revision = 6
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals(7L, renvoi.baseRevision)
        assertEquals(JsonObject(mapOf("lieu" to JsonPrimitive("Kiosque"))), renvoi.donnees)
    }

    /** Tablette qui a fait acquitter « Concert de Noël / Salle A » en révision 6, puis restauration (époque e2). */
    private fun acquitteeEn6(depot: Depot, nas: FauxNas): MoteurSynchro {
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 5, donnees = setlist("Concert", "Salle A")))
        nas.revision = 5
        val m = moteur(depot, nas)
        m.synchroniser()
        m.modifier("s1", JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))))
        m.synchroniser()
        assertEquals(6L, depot.ligne("s1")!!.revisionBase)
        nas.envois.clear()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        return m
    }

    @Test
    fun `reconciliation avec le compteur publie, version perdue d'un objet pas retouche, renvoi sans conflit`() {
        // §6.5 : M = 5, compteur de la sauvegarde ; la révision 6 acquittée après a été perdue.
        val depot = depot()
        val nas = FauxNas()
        val m = acquitteeEn6(depot, nas)
        nas.restauration = 5
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 5, donnees = setlist("Concert", "Salle A")))
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals("base = la version reçue, appliqué sans conflit", 5L, renvoi.baseRevision)
        assertEquals(JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))), renvoi.donnees)
        assertEquals(JsonObject(mapOf("titre" to JsonPrimitive("Concert"))), renvoi.base)
    }

    @Test
    fun `reconciliation avec le compteur publie, version deja dans la sauvegarde, celle du NAS est prise`() {
        // b = 6 ≤ M = 8 : la sauvegarde contient la version de la tablette ou sa suite (ici retouchée ailleurs).
        val depot = depot()
        val nas = FauxNas()
        val m = acquitteeEn6(depot, nas)
        nas.restauration = 8
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 8, donnees = setlist("Concert de Noël", "Kiosque")))
        nas.revision = 8
        m.synchroniser()
        assertTrue(nas.envois.isEmpty())
        assertEquals(setlist("Concert de Noël", "Kiosque"), depot.ligne("s1")!!.donnees)
        assertEquals(8L, depot.ligne("s1")!!.revisionBase)
    }

    @Test
    fun `reconciliation avec le compteur publie, objet retouche depuis la restauration, le NAS tranche`() {
        val depot = depot()
        val nas = FauxNas()
        val m = acquitteeEn6(depot, nas)
        nas.restauration = 5
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 7, donnees = setlist("Concert", "Salle B"))) // retouché sur le site
        nas.revision = 7
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals(MoteurSynchro.REVISION_INCONNUE, renvoi.baseRevision)
        assertEquals(setlist("Concert de Noël", "Salle A"), renvoi.donnees)
        assertEquals(JsonObject(emptyMap()), renvoi.base)
    }

    @Test
    fun `reconciliation avec le compteur publie, ligne en attente sur une base perdue, rebasee sur la version recue`() {
        val depot = depot()
        val nas = FauxNas()
        val m = acquitteeEn6(depot, nas)
        m.modifier("s1", JsonObject(mapOf("lieu" to JsonPrimitive("Kiosque")))) // en attente, base 6
        nas.restauration = 5
        nas.objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 5, donnees = setlist("Concert", "Salle A")))
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals(5L, renvoi.baseRevision)
        assertEquals("le titre perdu et le lieu en attente repartent", setlist("Concert de Noël", "Kiosque"), renvoi.donnees)
        assertEquals(setlist("Concert", "Salle A"), renvoi.base)
    }

    @Test
    fun `reconciliation avec le compteur publie, un changement refuse ne repart pas avec la version perdue`() {
        val depot = depot()
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.SETLIST, "s1", 5, donnees = setlist("Concert", "Salle A"))); revision = 5 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.modifier("s1", JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))))
        m.synchroniser() // acquitté en 6
        nas.refus = "changement_invalide"
        m.modifier("s1", JsonObject(mapOf("lieu" to JsonPrimitive("Lune"))))
        m.synchroniser()
        assertEquals(1, depot.rejets().size)
        nas.envois.clear()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.restauration = 5
        m.synchroniser()
        val renvoi = nas.envois.single().changements.single()
        assertEquals(5L, renvoi.baseRevision)
        assertEquals("seule la version acquittée repart", JsonObject(mapOf("titre" to JsonPrimitive("Concert de Noël"))), renvoi.donnees)
        assertEquals(1, depot.rejets().size)
    }

    @Test
    fun `reconciliation d'une partie, les pages repartent page par page sans base`() {
        val depot = depot()
        val pages = { r: Int -> JsonArray(listOf(JsonObject(mapOf("rotation" to JsonPrimitive(0))), JsonObject(mapOf("rotation" to JsonPrimitive(r))))) }
        val nas = FauxNas().apply { objets = listOf(ObjetSynchro(TypesObjet.PARTIE, "p1", 3, donnees = JsonObject(mapOf("pages" to pages(0), "notes" to JsonPrimitive(""))))); revision = 3 }
        val m = moteur(depot, nas)
        m.synchroniser()
        m.modifier("p1", JsonObject(mapOf("pages" to JsonObject(mapOf("1" to JsonObject(mapOf("rotation" to JsonPrimitive(90))))))))
        m.synchroniser()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = listOf(ObjetSynchro(TypesObjet.PARTIE, "p1", 3, donnees = JsonObject(mapOf("pages" to pages(0), "notes" to JsonPrimitive("")))))
        nas.revision = 3
        m.synchroniser()
        val renvoi = nas.envois.last().changements.single()
        assertEquals(MoteurSynchro.REVISION_INCONNUE, renvoi.baseRevision)
        val page = { r: Int -> JsonObject(mapOf("rotation" to JsonPrimitive(r), "rognage" to JsonNull, "coupure" to JsonNull)) }
        assertEquals("seuls les champs que la tablette écrit, pages par numéro", JsonObject(mapOf("0" to page(0), "1" to page(90))), renvoi.donnees["pages"])
        assertFalse("notes" in renvoi.donnees)
        assertEquals(JsonObject(emptyMap()), renvoi.base)
    }

    @Test
    fun `partie coupee par le NAS - la decoupe n'est jamais envoyee ni perdue, meme pendant un envoi`() {
        val sacha = "c0000000-0000-4000-8000-000000000002"
        val p1 = "9a000000-0000-4000-8000-000000000001"
        val decoupe = { x: Double -> JsonObject(mapOf("page" to JsonPrimitive(0), "boite" to JsonArray(listOf(x, 0.0, x + 0.5, 1.0).map(::JsonPrimitive)))) }
        val nas = ServeurSimule(Instant.parse("2026-12-21T10:00:00Z"))
        nas.creerObjet("utilisateur", sacha, JsonObject(mapOf("nom_affiche" to JsonPrimitive("Sacha"))))
        nas.creerObjet(
            "partie", p1,
            JsonObject(mapOf(
                "fichier" to JsonObject(mapOf("nb_pages" to JsonPrimitive(2))),
                "pages" to JsonArray(listOf(0.0, 0.5).map { JsonObject(ServeurSimule.PAGE_VIERGE + ("decoupe" to decoupe(it))) }),
            )),
        )
        var pendant: (() -> Unit)? = null
        val envois = ArrayList<RequeteEnvoi>()
        val api = object : ApiSynchro {
            override fun moi() = ReponseMoi(utilisateur = UtilisateurDistant(sacha), serveur = EtatServeur(revision = nas.compteur, epoque = nas.epoque))
            override fun modifierMoi(requete: RequeteMoi) = moi()
            override fun tirer(depuis: Long, limite: Int, complet: Boolean) = nas.tirer(depuis, limite, complet)
            override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
                envois += requete
                val corps = JsonApi.encodeToJsonElement(RequeteEnvoi.serializer(), requete) as JsonObject
                val resultats = nas.appliquer((corps["changements"] as JsonArray).map { it as JsonObject }, sacha, "Téléphone", "tablette", null)
                pendant?.also { pendant = null }?.invoke()
                return JsonApi.decodeFromJsonElement(ReponseEnvoi.serializer(), JsonObject(mapOf("resultats" to JsonArray(resultats))))
            }
        }
        val depot = DepotMemoire().apply { ecrireEtat(etat().copy(utilisateur = sacha, epoque = nas.epoque)) }
        val m = moteur(depot, api)
        fun reglages(page: Int, champ: String, valeur: JsonElement) = JsonObject(mapOf("pages" to JsonObject(mapOf("$page" to JsonObject(mapOf(champ to valeur))))))
        fun page(d: JsonObject, i: Int) = (d["pages"] as JsonArray)[i] as JsonObject
        m.synchroniser()
        // La page est tournée ; pendant l'envoi, la coupure de l'autre page est changée (rebasage).
        m.modifier(p1, reglages(0, "rotation", JsonPrimitive(90)))
        pendant = { m.modifier(p1, reglages(1, "coupure", JsonPrimitive(0.4))) }
        m.synchroniser()
        m.synchroniser()
        assertTrue(m.file().isEmpty())
        assertEquals(2, envois.size)
        assertFalse("la tablette n'écrit pas la découpe", "decoupe" in JsonApi.encodeToString(RequeteEnvoi.serializer(), envois[0]) + JsonApi.encodeToString(RequeteEnvoi.serializer(), envois[1]))
        for (donnees in listOf(nas.objets.getValue(p1).donnees, depot.ligne(p1)!!.donnees)) {
            assertEquals(JsonPrimitive(90), page(donnees, 0)["rotation"])
            assertEquals(JsonPrimitive(0.4), page(donnees, 1)["coupure"])
            assertEquals(listOf(decoupe(0.0), decoupe(0.5)), listOf(0, 1).map { page(donnees, it)["decoupe"] })
            val lue = JsonApi.decodeFromJsonElement(ReglagePage.serializer(), page(donnees, 1))
            assertEquals(Decoupe(0, listOf(0.5, 0.0, 1.0, 1.0)), lue.decoupe)
        }
        // Page ordinaire (clé absente, ou null) : comme avant.
        assertNull(JsonApi.decodeFromString(ReglagePage.serializer(), "{}").decoupe)
        assertNull(JsonApi.decodeFromString(ReglagePage.serializer(), "{\"decoupe\": null}").decoupe)
    }

    // --- Restitution des objets d'un autre compte après une restauration (§12.3 règle 8 c, §6.5) ---

    private fun annotationDe(auteur: String, texte: String) = JsonObject(
        mapOf("utilisateur" to JsonPrimitive(auteur), "partie" to JsonPrimitive("p1"), "page" to JsonPrimitive(0), "type" to JsonPrimitive("texte"),
            "donnees" to JsonObject(mapOf("texte" to JsonPrimitive(texte)))),
    )

    /** La tablette (compte U) a tiré une annotation de V et en a créé une à elle ; puis le NAS perd les deux. */
    private fun avantRestauration(depot: Depot, nas: FauxNas): MoteurSynchro {
        nas.objets = listOf(ObjetSynchro(TypesObjet.ANNOTATION, "a-v", 3, donnees = annotationDe("V", "rit.")))
        nas.revision = 3
        val m = moteur(depot, nas)
        m.synchroniser()
        m.creer(TypesObjet.ANNOTATION, "a-u", annotationDe("U", "f"))
        m.synchroniser()
        nas.envois.clear()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.objets = emptyList()
        nas.revision = 2
        return m
    }

    @Test
    fun `reconciliation, la ligne d'un autre compte absente du NAS reste et lui est rendue, marquee restitution`() {
        val depot = depot()
        val nas = FauxNas()
        val m = avantRestauration(depot, nas)
        m.synchroniser()
        assertEquals("deux envois : la file, puis la restitution à part", 2, nas.envois.size)
        val propre = nas.envois[0]
        assertFalse(propre.restitution)
        assertEquals(listOf("a-u"), propre.changements.map { it.uuid })
        val restitution = nas.envois[1]
        assertTrue(restitution.restitution)
        val changement = restitution.changements.single()
        assertEquals("a-v", changement.uuid)
        assertNull("une création", changement.baseRevision)
        assertFalse(changement.supprime)
        assertEquals(annotationDe("V", "rit."), changement.donnees)
        val ligne = depot.ligne("a-v")
        assertNotNull("règle d'or n° 5 : jamais retirée de la tablette", ligne)
        assertEquals("V", ligne!!.auteur)
        assertFalse(ligne.enAttente)
        assertEquals("acquittée par le NAS", nas.revision, ligne.revisionBase)
        assertTrue(depot.rejets().isEmpty())
        assertEquals("e2", depot.etat().epoque)
        // La synchro suivante ne renvoie plus rien.
        nas.objets = listOf(ObjetSynchro(TypesObjet.ANNOTATION, "a-v", ligne.revisionBase!!, donnees = annotationDe("V", "rit.")))
        nas.envois.clear()
        m.synchroniser()
        assertTrue(nas.envois.isEmpty())
    }

    @Test
    fun `restitution en panne passagere, la ligne reste et la reconciliation reprend a la synchro suivante`() {
        val depot = depot()
        val nas = FauxNas()
        avantRestauration(depot, nas)
        var pannesDeRestitution = 1
        val nasEnPanne = object : ApiSynchro by nas {
            override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
                if (requete.restitution && pannesDeRestitution > 0) {
                    pannesDeRestitution--
                    nas.pannes = 1
                }
                return nas.envoyer(requete)
            }
        }
        val m = moteur(depot, nasEnPanne)
        m.synchroniser()
        assertNotNull("gardée sur la tablette", depot.ligne("a-v"))
        assertTrue(depot.rejets().isEmpty())
        assertEquals("la réconciliation reste à refaire : l'époque ne change pas", "e1", depot.etat().epoque)
        assertTrue(depot.journal.toString(), depot.journal.any { it.contains("a-v") && it.contains("prochaine synchro") })
        m.synchroniser()
        assertEquals("rendue cette fois", 2, nas.envois.count { it.restitution })
        assertFalse(depot.ligne("a-v")!!.enAttente)
        assertEquals("V", depot.ligne("a-v")!!.auteur)
        assertEquals("e2", depot.etat().epoque)
    }

    @Test
    fun `restitution refusee sans version du NAS, la ligne reste avec un rejet et ne repart plus`() {
        val depot = depot()
        val nas = FauxNas()
        avantRestauration(depot, nas)
        val bavard = object : ApiSynchro by nas {
            override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
                if (requete.restitution) nas.refus = "parent_efface"
                return nas.envoyer(requete)
            }
        }
        val mr = moteur(depot, bavard)
        mr.synchroniser()
        assertNotNull("règle d'or n° 5 : gardée sur la tablette", depot.ligne("a-v"))
        assertEquals(listOf("a-v"), depot.rejets().map { it.uuid })
        assertEquals("e2", depot.etat().epoque)
        nas.envois.clear()
        mr.synchroniser()
        assertTrue("un rejet attend une action humaine : rien ne repart", nas.envois.none { it.restitution })
    }

    @Test
    fun `restitution refusee parent efface, une autre sauvegarde ramene le parent et la ligne est rendue`() {
        // La mauvaise sauvegarde d'abord (la partie n'y est pas), puis la bonne : l'annotation de V doit revenir.
        val depot = depot()
        val nas = FauxNas()
        avantRestauration(depot, nas)
        var sansLaPartie = true
        val bavard = object : ApiSynchro by nas {
            override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
                if (requete.restitution && sansLaPartie) nas.refus = "parent_efface"
                return nas.envoyer(requete)
            }
        }
        val m = moteur(depot, bavard)
        m.synchroniser()
        nas.serveur = nas.serveur.copy(epoque = "e3") // encore une mauvaise sauvegarde
        m.synchroniser()
        assertEquals("renvoyée une fois par restauration", 2, nas.envois.count { it.restitution })
        assertEquals("le même refus n'est pas noté deux fois", listOf("a-v"), depot.rejets().map { it.uuid })
        sansLaPartie = false
        nas.serveur = nas.serveur.copy(epoque = "e4") // la bonne : la partie est revenue
        nas.envois.clear()
        val bilan = m.synchroniser()
        assertEquals("a-v", nas.envois.single { it.restitution }.changements.single().uuid)
        assertEquals(Statuts.APPLIQUE, bilan.resultats.last { it.uuid == "a-v" }.statut)
        assertEquals("acquittée", nas.revision, depot.ligne("a-v")!!.revisionBase)
        assertEquals("e4", depot.etat().epoque)
    }

    // --- Dates données par le NAS (§6.4.4, §12.3 règles 3 et 8 b) ---

    private fun annotationDatee(revision: Long, auteur: String, texte: String, date: String?) =
        ObjetSynchro(TypesObjet.ANNOTATION, "a1", revision, modifieLeContenu = date, donnees = annotationDe(auteur, texte))

    /** La tablette a tiré `a1` (révision 6, datée) ; puis le NAS est restauré (M = 3) et envoie `ensuite`. */
    private fun tireePuisRestauration(depot: Depot, nas: FauxNas, auteur: String, ensuite: List<ObjetSynchro>): MoteurSynchro {
        nas.objets = listOf(annotationDatee(6, auteur, "rit. molto", "2026-12-21T09:00:00Z"))
        nas.revision = 6
        val m = moteur(depot, nas)
        m.synchroniser()
        nas.serveur = nas.serveur.copy(epoque = "e2")
        nas.restauration = 3
        nas.objets = ensuite
        nas.revision = 8
        return m
    }

    @Test
    fun `restitution datee de la date du NAS, sans horloge de la tablette`() {
        val depot = depot()
        val nas = FauxNas()
        tireePuisRestauration(depot, nas, auteur = "V", ensuite = emptyList()).synchroniser()
        val envoi = nas.envois.single()
        assertTrue(envoi.restitution)
        assertNull("date prise telle quelle par le NAS", envoi.horlogeEnvoi)
        assertEquals("2026-12-21T09:00:00Z", envoi.changements.single().modifieLe)
        assertNull(envoi.changements.single().ageMs)
    }

    @Test
    fun `reconciliation, une version recue plus recente que la copie perimee rendue par une autre tablette repart`() {
        // U a corrigé sur l'iPad, sa tablette l'a tiré ; la tablette de V vient de rendre l'ancienne version.
        for (date in listOf("2026-12-21T08:00:00Z", null)) { // null : rendue par une tablette qui n'avait pas la date
            val depot = depot()
            val nas = FauxNas()
            tireePuisRestauration(depot, nas, auteur = "U", ensuite = listOf(annotationDatee(8, "U", "rit.", date))).synchroniser()
            val envoi = nas.envois.single()
            val renvoi = envoi.changements.single()
            assertFalse(envoi.restitution)
            assertNull("date du NAS, sans horloge : pas de décalage", envoi.horlogeEnvoi)
            assertEquals("2026-12-21T09:00:00Z", renvoi.modifieLe)
            assertNull(renvoi.ageMs)
            assertEquals(MoteurSynchro.REVISION_INCONNUE, renvoi.baseRevision)
            assertEquals(annotationDe("U", "rit. molto"), renvoi.donnees)
        }
    }

    @Test
    fun `reconciliation, une version recue plus ancienne que celle du NAS ne repart pas`() {
        val depot = depot()
        val nas = FauxNas()
        tireePuisRestauration(depot, nas, auteur = "U", ensuite = listOf(annotationDatee(8, "U", "accel.", "2026-12-21T09:30:00Z"))).synchroniser()
        assertTrue(nas.envois.isEmpty())
        assertEquals(annotationDe("U", "accel."), depot.ligne("a1")!!.donnees)
    }

    @Test
    fun `une modification de la tablette et une version datee par le NAS partent dans deux requetes`() {
        val depot = depot()
        val nas = FauxNas()
        val m = tireePuisRestauration(depot, nas, auteur = "U", ensuite = listOf(annotationDatee(8, "U", "rit.", "2026-12-21T08:00:00Z")))
        m.creer(TypesObjet.ANNOTATION, "a2", annotationDe("U", "f"))
        m.synchroniser()
        assertEquals(listOf(listOf("a2"), listOf("a1")), nas.envois.map { e -> e.changements.map { it.uuid } })
        assertEquals(listOf("2026-12-21T10:00:00Z", null), nas.envois.map { it.horlogeEnvoi })
        assertEquals("datée par la tablette", 0L, nas.envois.first().changements.single().ageMs)
    }
}
