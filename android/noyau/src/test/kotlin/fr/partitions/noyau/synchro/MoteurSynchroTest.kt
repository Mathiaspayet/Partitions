package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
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

    /** Un faux NAS minimal : il applique tout, et sait refuser un lot trop gros ou un jeton. */
    private class FauxNas : ApiSynchro {
        var serveur = EtatServeur(version = "1", revision = 0, epoque = "e1")
        var erreur: Exception? = null
        var maxParLot = Int.MAX_VALUE
        var revision = 0L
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
            return ReponseTirage(revision = maxOf(depuis, revision), epoque = serveur.epoque, objets = objets.filter { it.revision > depuis })
        }

        override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
            erreur?.let { throw it }
            envois += requete
            if (requete.changements.size > maxParLot) throw ErreurApi(413, "requete_trop_grosse")
            return ReponseEnvoi(
                requete.changements.map {
                    revision++
                    ResultatChangement(it.uuid, it.idChangement, Statuts.APPLIQUE, revision = revision, objet = ObjetSynchro(it.type, it.uuid, revision, it.supprime, donnees = it.donnees))
                },
            )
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
        assertEquals("Tablette déconnectée du NAS : la ré-appairer.", bilan.message)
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
}
