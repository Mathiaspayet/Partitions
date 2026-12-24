package fr.partitions.lecteur.ui.etat

import fr.partitions.lecteur.synchro.AttenteWifi
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RouteRubrique
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

/** Le message principal de l'état de la synchro (ordre de priorité, textes) et les mises en forme. */
class MessagesEtatTest {
    private val relie = EtatSynchro(utilisateur = "camille")
    private val maintenant = Instant.parse("2026-12-21T18:00:00Z")

    private fun principal(etat: EtatSynchro = relie, jeton: Boolean = true, dernier: ResultatSynchro? = null, rejets: Int = 0, anciennes: Int = 0, place: Long? = null) =
        MessagesEtat.principal(SituationSynchro(etat, jeton, dernier, rejets, anciennes, place))

    @Test
    fun `tout va bien, aucun message`() = assertNull(principal())

    @Test
    fun `la bibliotheque a ses propres bandeaux annotations et NAS, jamais repetes`() {
        val nas = ResultatSynchro(IssueSynchro.NAS_INJOIGNABLE, maintenant)
        val situation = SituationSynchro(relie, true, nas, 0, 2, null)
        assertEquals("2 annotations pas encore envoyées au NAS.", MessagesEtat.principal(situation)!!.texte)
        assertNull(MessagesEtat.principal(situation, annotationsEtNas = false))
        // Les autres messages restent (ici : des modifications refusées).
        assertEquals(RouteEtatSynchro, MessagesEtat.principal(situation.copy(rejetsNonVus = 1), annotationsEtNas = false)!!.route)
    }

    @Test
    fun `jeton refuse ou cle perdue, relier de nouveau, avant tout le reste`() {
        val m = principal(relie.copy(jetonRefuse = true, majRequise = true), rejets = 3)!!
        assertEquals("Tablette déconnectée du NAS : reliez-la de nouveau.", m.texte)
        assertEquals(TonBandeau.ATTENTION, m.ton)
        assertEquals(RouteAppairage(), m.route)
        // Jeton illisible (clé du Keystore perdue) alors que la tablette connaît son compte : pareil.
        assertEquals(m.texte, principal(jeton = false)!!.texte)
    }

    @Test
    fun `jamais reliee, relier`() {
        val m = principal(EtatSynchro(), jeton = false)!!
        assertEquals(MessagesEtat.TEXTE_PAS_APPAIREE, m.texte)
        assertEquals("Relier", m.action)
    }

    @Test
    fun `ordre, mise a jour, place, rejets, annotations anciennes, garde-fou, NAS eteint`() {
        assertEquals(RouteMiseAJour, principal(relie.copy(majRequise = true), place = 10)!!.route)
        assertEquals("Place insuffisante : il manque 1,2 Go. Libérez de la place sur la tablette ou gardez moins de partitions.", principal(place = 1_150_000_000, rejets = 2)!!.texte)
        assertEquals("là où la place se libère", RouteRubrique("TABLETTE"), principal(place = 10)!!.route)
        assertEquals("2 modifications refusées par le NAS : elles restent gardées sur la tablette.", principal(rejets = 2, anciennes = 1)!!.texte)
        assertEquals("1 modification refusée par le NAS : elle reste gardée sur la tablette.", principal(rejets = 1)!!.texte)
        assertEquals("3 annotations pas encore envoyées au NAS.", principal(anciennes = 3)!!.texte)
        assertEquals(MessagesEtat.TEXTE_GARDE_FOU, principal(relie.copy(gardeFou = true))!!.texte)
        val eteint = principal(dernier = ResultatSynchro(IssueSynchro.NAS_INJOIGNABLE, maintenant))!!
        assertEquals("NAS éteint ou hors de portée : tout est disponible hors ligne.", eteint.texte)
        assertEquals(TonBandeau.INFO, eteint.ton)
        assertNull(eteint.action)
    }

    @Test
    fun `donnees mobiles, ce qui attend le Wi-Fi, apres tout le reste`() {
        val dernier = ResultatSynchro(IssueSynchro.TERMINEE, maintenant, attenteWifi = AttenteWifi(128, 312_000_000))
        val m = principal(dernier = dernier)!!
        assertEquals("Données mobiles : 128 partitions (312 Mo) attendent le Wi-Fi.", m.texte)
        assertEquals(TonBandeau.INFO, m.ton)
        assertEquals(RouteEtatSynchro, m.route)
        assertEquals("Données mobiles : 1 partition (2 Mo) attend le Wi-Fi.", MessagesEtat.attenteWifi(AttenteWifi(1, 2_000_000)))
        assertEquals("1 modification refusée par le NAS : elle reste gardée sur la tablette.", principal(dernier = dernier, rejets = 1)!!.texte)
    }

    @Test
    fun `textes de la file d attente`() {
        // Sous le titre « À envoyer » ; pour l'autre compte, la ligne grise ajoute « À envoyer avec le compte de Sacha ».
        assertEquals("Tout est envoyé au NAS", MessagesEtat.enAttente(0))
        assertEquals("1 modification", MessagesEtat.enAttente(1))
        assertEquals("4 modifications", MessagesEtat.enAttente(4))
        assertEquals("2 annotations de Sacha", MessagesEtat.enAttenteDe(2, "Sacha"))
        assertEquals("1 annotation de Sacha", MessagesEtat.enAttenteDe(1, "Sacha"))
        assertEquals("Annotation", MessagesEtat.libelleType("annotation"))
        assertEquals("Morceau archivé", MessagesEtat.libelleType("morceau_archive"))
        assertEquals("Modification", MessagesEtat.libelleType("inconnu"))
    }

    @Test
    fun `mises en forme`() {
        val paris = ZoneId.of("Europe/Paris")
        assertEquals("aujourd'hui à 19 h 00", Formats.moment(maintenant, maintenant, paris))
        assertEquals("hier à 9 h 05", Formats.moment(Instant.parse("2026-12-20T08:05:00Z"), maintenant, paris))
        assertEquals("le 12 décembre à 21 h 30", Formats.moment(Instant.parse("2026-12-12T20:30:00Z"), maintenant, paris))
        // Une synchronisation de l'été dernier porte son année, pour ne pas la croire récente.
        assertEquals("le 1er décembre à 9 h 05", Formats.moment(Instant.parse("2026-12-01T08:05:00Z"), maintenant, paris))
        assertEquals("le 14 juillet 2025 à 22 h 00", Formats.moment(Instant.parse("2025-07-14T20:00:00Z"), maintenant, paris))
        assertEquals("850 Mo", Formats.taille(850_000_000))
        assertEquals("1 Mo", Formats.taille(1))
        assertEquals("1,3 Go", Formats.taille(1_300_000_000))
        assertEquals("2 Go", Formats.taille(2_000_000_000))
        assertEquals("0 Mo", Formats.taille(0))
        assertEquals("1 partition", Formats.nombre(1, "partition"))
        assertEquals("3 partitions", Formats.nombre(3, "partition"))
    }
}
