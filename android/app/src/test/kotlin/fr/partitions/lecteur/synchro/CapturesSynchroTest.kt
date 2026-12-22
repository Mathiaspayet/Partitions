package fr.partitions.lecteur.synchro

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.appairage.EcranAppairage
import fr.partitions.lecteur.donnees.LigneJournal
import fr.partitions.lecteur.donnees.LigneRejet
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.HorlogesEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.maj.BandeauMiseAJour
import fr.partitions.lecteur.maj.ContenuMiseAJour
import fr.partitions.lecteur.maj.MiseAJour
import fr.partitions.lecteur.premierlancement.EcranPremierLancement
import fr.partitions.lecteur.premierlancement.EtapePremierLancement
import fr.partitions.lecteur.ui.etat.BandeauEtat
import fr.partitions.lecteur.ui.etat.ConfirmationEtat
import fr.partitions.lecteur.ui.etat.ContenuEtatSynchro
import fr.partitions.lecteur.ui.etat.DonneesEtatSynchro
import fr.partitions.lecteur.ui.etat.MessageEtat
import fr.partitions.lecteur.ui.etat.MessagesEtat
import fr.partitions.lecteur.ui.etat.ResumeFichiers
import fr.partitions.lecteur.ui.etat.SetlistAVenir
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.synchro.IssueSynchro
import org.junit.After
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/**
 * Captures du module synchro (tablette classique et liseuse e-ink) : appairage (vide, pré-rempli par
 * un lien, code refusé), chaque étape du premier lancement, la première synchronisation (en cours,
 * terminée, NAS éteint, tablette déconnectée), l'état de la synchronisation (avec rejets, avec la
 * tablette déconnectée, confirmation d'effacement), le bandeau 401, la mise à jour de l'appli.
 * Enregistrer : `:app:recordRoborazziDebug` ; puis REGARDER chaque PNG de src/test/screenshots/.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesSynchroTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()

        private val PARIS: ZoneId = ZoneId.of("Europe/Paris")
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val horloges = HorlogesEssai()
    private val essai = ConteneurEssai.creer(profil.profil, horloges = horloges)
    private val c get() = essai.conteneur
    private val maintenant: Instant = horloges.maintenant

    @After
    fun fermer() = essai.fermer()

    private fun avecConteneur(contenu: @Composable () -> Unit) = capture.afficher {
        CompositionLocalProvider(LocalConteneur provides c) { contenu() }
    }

    // --- Appairage ---

    @Test
    fun appairageVide() {
        avecConteneur { EcranAppairage(RouteAppairage(), NavigateurInerte) }
        capture.photographier("synchro-appairage")
    }

    @Test
    fun appairagePreRempli() {
        avecConteneur { EcranAppairage(RouteAppairage(Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050"))), NavigateurInerte) }
        capture.photographier("synchro-appairage-lien")
    }

    @Test
    fun appairagePreRempliHorsDeLaMaison() {
        val lien = Appairage.lienQr("ABCD2345", listOf("https://partitions.exemple.fr", "http://192.168.1.10:8050"), "ABCDEFGHJKMNPQRS")
        avecConteneur { EcranAppairage(RouteAppairage(lien), NavigateurInerte) }
        capture.photographier("synchro-appairage-lien-https")
    }

    @Test
    fun appairageLienIllisible() {
        // Le refus d'un code par le NAS est vérifié dans ServiceAppairageTest ; ici, le rendu d'un message.
        avecConteneur { EcranAppairage(RouteAppairage("partitions://appairer?v=9"), NavigateurInerte) }
        capture.photographier("synchro-appairage-lien-illisible")
    }

    // --- Premier lancement ---

    private fun etape(etape: EtapePremierLancement, nom: String) {
        avecConteneur { EcranPremierLancement(etape, {}, NavigateurInerte) }
        capture.photographier("premier-lancement-$nom")
    }

    @Test fun etapeBienvenue() = etape(EtapePremierLancement.BIENVENUE, "1-bienvenue")

    @Test fun etapeAppairage() = etape(EtapePremierLancement.APPAIRAGE, "2-appairage")

    @Test fun etapeLiseuse() = etape(EtapePremierLancement.LISEUSE, "3-liseuse")

    @Test
    fun etapePerimetre() {
        DonneesEssai.remplir(c)
        c.declencheursSynchro.placeLibre = { 21_400_000_000L }
        etape(EtapePremierLancement.PERIMETRE, "4-perimetre")
    }

    @Test fun etapeNePasDeranger() = etape(EtapePremierLancement.NE_PAS_DERANGER, "5-ne-pas-deranger")

    @Test fun etapeBatterie() = etape(EtapePremierLancement.BATTERIE, "6-batterie")

    @Test fun etapePedale() = etape(EtapePremierLancement.PEDALE, "7-pedale")

    // --- Première synchronisation ---

    private fun premiere(nom: String, resultat: ResultatSynchro?, progression: Progression = Progression()) =
        capture.capturer("synchro-premiere-$nom") { ContenuPremiereSynchro(resultat, progression, {}, {}, {}, {}) }

    @Test
    fun premiereEnCours() = premiere("en-cours", null, Progression(true, EtapeSynchro.FICHIERS, 12, 40))

    @Test
    fun premiereTerminee() = premiere("terminee", ResultatSynchro(IssueSynchro.TERMINEE, maintenant, fichiersManquants = 3))

    @Test
    fun premierePlaceInsuffisante() = premiere(
        "place",
        ResultatSynchro(
            IssueSynchro.TERMINEE, maintenant, placeManquante = 1_150_000_000,
            message = "Place insuffisante : il manque 1,2 Go. " + OrchestrateurSynchro.TEXTE_LIBERER,
        ),
    )

    @Test
    fun premiereNasEteint() = premiere("nas-eteint", ResultatSynchro(IssueSynchro.NAS_INJOIGNABLE, maintenant))

    @Test
    fun premiereDeconnectee() = premiere("deconnectee", ResultatSynchro(IssueSynchro.JETON_REFUSE, maintenant, OrchestrateurSynchro.TEXTE_JETON_REFUSE))

    // --- État de la synchronisation ---

    private fun rejet(id: Long, type: String, message: String, quand: String, vu: String? = null) = LigneRejet(
        id = id, uuid = "r$id", type = type, idChangement = "c$id", erreur = "conflit", message = message, changement = "{}", quand = quand, ecarteLe = vu,
    )

    private fun donnees(message: MessageEtat? = null) = DonneesEtatSynchro(
        message = message,
        maintenant = maintenant,
        zone = PARIS,
        derniereReussie = Instant.parse("2026-12-21T16:42:00Z"),
        enAttente = 3,
        enAttenteAutres = listOf("Sacha" to 2),
        recuesAEnvoyer = 1,
        rejets = listOf(
            rejet(3, "annotation", "Cette annotation porte sur une partie mise à la corbeille sur le site.", "2026-12-21T16:42:00Z"),
            rejet(2, "setlist", "Cette setlist a été modifiée sur le site en même temps : c'est la version du site qui a été gardée.", "2026-12-20T19:05:00Z"),
            rejet(1, "favori", "Ce favori existait déjà.", "2026-12-12T10:00:00Z", vu = "2026-12-12T11:00:00Z"),
        ),
        fichiers = ResumeFichiers(
            presents = 184, octets = 2_430_000_000, manquants = 2, placeLibre = 21_400_000_000,
            difficultes = listOf(SuiteAppli.TEXTE_INTROUVABLE to 1),
        ),
        setlists = listOf(
            SetlistAVenir("s1", "Concert de Noël", LocalDate.of(2026, 12, 21), 0),
            SetlistAVenir("s2", "Répétition du jeudi", LocalDate.of(2026, 12, 24), 2),
        ),
        journal = listOf(
            LigneJournal(4, "2026-12-21T16:42:00Z", "info", "Tablette synchronisée : 12 changements reçus."),
            LigneJournal(3, "2026-12-21T16:41:00Z", "attention", "Une modification refusée par le NAS : gardée sur la tablette."),
            LigneJournal(2, "2026-12-20T19:05:00Z", "info", "Partition reçue envoyée au NAS : Valse en la mineur.pdf"),
        ),
        versionNom = "1.4.0",
        versionCode = 14,
        nomTablette = "Tablette de Camille",
        compte = "Camille",
    )

    @Test
    fun etatAvecRejets() {
        val message = MessagesEtat.principal(
            fr.partitions.lecteur.ui.etat.SituationSynchro(fr.partitions.noyau.synchro.EtatSynchro(utilisateur = "c"), true, rejetsNonVus = 2),
        )
        capture.capturer("etat-synchro") { ContenuEtatSynchro(donnees(message)) }
    }

    @Test
    fun etatDeconnectee() = capture.capturer("etat-synchro-deconnectee") {
        ContenuEtatSynchro(donnees(MessageEtat(MessagesEtat.TEXTE_JETON_REFUSE, TonBandeau.ATTENTION, "Relier de nouveau", RouteAppairage())).copy(rejets = emptyList(), appairee = false))
    }

    @Test
    fun etatConfirmations() {
        capture.afficher {
            ContenuEtatSynchro(
                donnees().copy(rejets = emptyList(), setlists = emptyList(), journal = emptyList()),
                confirmation = ConfirmationEtat.Effacement(nonEnvoyes = 4),
            )
        }
        // La confirmation est en bas de l'écran : on la fait défiler jusqu'à elle, comme le ferait l'appui.
        capture.compose.onNodeWithTag("etat:confirmer-effacement").performScrollTo()
        capture.photographier("etat-synchro-confirmations")
    }

    @Test
    fun etatLiberation() {
        capture.afficher {
            ContenuEtatSynchro(
                donnees().copy(rejets = emptyList(), setlists = emptyList(), journal = emptyList()),
                confirmation = ConfirmationEtat.Liberation(RetraitFichiers.Bilan(7, 312_000_000, false)),
            )
        }
        capture.compose.onNodeWithTag("etat:confirmer-liberation").performScrollTo()
        capture.photographier("etat-synchro-liberer")
    }

    @Test
    fun bandeauDeconnectee() {
        // Tablette qui connaît son compte, mais le NAS a refusé le jeton (401).
        c.depot.ecrireEtat(fr.partitions.noyau.synchro.EtatSynchro(utilisateur = DonneesEssai.CAMILLE, jetonRefuse = true))
        c.coffre.enregistrer("jeton-essai")
        // Une mise à jour déjà téléchargée et vérifiée.
        File(c.dossiers.maj, "partitions-2.apk").writeBytes(ByteArray(100))
        File(c.dossiers.maj, "partitions-2.nom").writeText("1.5.0")
        c.declencheursSynchro.miseAJour.relire()
        avecConteneur {
            Column {
                BandeauEtat()
                BandeauMiseAJour()
            }
        }
        // La base répond sur un autre fil : on attend que le bandeau ait reçu l'état.
        capture.compose.waitUntil(5_000) {
            capture.compose.onAllNodesWithTag("bandeau:etat").fetchSemanticsNodes().isNotEmpty()
        }
        capture.compose.onNodeWithText(MessagesEtat.TEXTE_JETON_REFUSE).assertExists()
        capture.photographier("etat-bandeau-401")
    }

    // --- Mise à jour de l'appli ---

    @Test
    fun miseAJourPrete() = capture.capturer("maj-prete") {
        ContenuMiseAJour(
            versionInstallee = "1.4.0", codeInstalle = 14,
            version = MiseAJour.VersionPrete(15, "1.5.0", File("partitions-15.apk")),
            message = null, enScene = false, enCours = false, verifie = false,
            surInstaller = {}, surVerifier = {}, surRetour = {},
        )
    }

    @Test
    fun miseAJourAJour() = capture.capturer("maj-a-jour") {
        ContenuMiseAJour(
            versionInstallee = "1.4.0", codeInstalle = 14, version = null,
            message = null, enScene = false, enCours = false, verifie = true,
            surInstaller = {}, surVerifier = {}, surRetour = {},
        )
    }
}
