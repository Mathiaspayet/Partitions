package fr.partitions.lecteur.integration

import android.app.Activity
import android.os.Looper
import android.os.SystemClock
import android.view.InputDevice
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.ViewGroup
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.click
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.RoborazziTaskType
import com.github.takahirom.roborazzi.captureRoboImage
import fr.partitions.lecteur.ActivitePrincipale
import fr.partitions.lecteur.AppliPartitions
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.EnTeteVersionApp
import fr.partitions.lecteur.appairage.ServiceAppairage
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.Shadows.shadowOf
import org.robolectric.shadows.ShadowDialog
import org.robolectric.shadows.ShadowToast
import java.io.File
import java.time.Duration

/**
 * L'essai de bout en bout : un musicien, son NAS et ses deux tablettes, pour de vrai.
 *
 * - Le NAS est un vrai serveur Django avec son worker (`ci/serveur_de_test.sh`, base de démonstration :
 *   Camille joue la clarinette 1 dans l'harmonie).
 * - Camille importe sur le site une partition d'harmonie du jeu d'essai (`harmonie-40p.pdf`, 40 pages,
 *   20 parties) : dépôt, analyse par le worker, vérification et validation, avec l'œuvre ajoutée au
 *   répertoire de l'harmonie.
 * - Sa tablette (paysage) fait le premier lancement par l'interface : appairage par le formulaire,
 *   apprentissage de la pédale (touches envoyées à l'activité), première synchronisation.
 * - Elle ouvre sa partie depuis la bibliothèque, tourne les pages à la pédale, passe en demi-page,
 *   annote au stylet (évènements de stylet envoyés à la fenêtre) et pose un symbole.
 * - Le Wi-Fi est coupé : elle annote encore et crée une setlist ; aucune requête n'aboutit, rien ne
 *   manque. Retour du Wi-Fi : « Synchroniser maintenant ».
 * - Côté NAS : annotations et setlist présentes, à son nom, avec leur historique (via la tablette).
 * - Sa liseuse (e-ink, portrait), reliée au même compte, reçoit tout et ouvre la setlist ; les écrans
 *   y changent sans fondu.
 * - Règles d'or : sur scène (liseuse), ni Toast ni fenêtre, « retour » intercepté, écran allumé,
 *   aucune synchro (elle part à la sortie de scène) ; la tablette révoquée sur le site garde tout
 *   (annotation faite après la révocation comprise) ; reliée de nouveau, elle envoie ce qui attendait.
 *
 * Captures à chaque étape clé dans `app/build/captures-integration/` (heures et uuid changent d'un
 * essai à l'autre : elles ne sont pas comparées à des références, elles sont à regarder).
 *
 * Seulement avec `-Pintegration` (et `-Ppython=…`). Si le serveur ne démarre pas, l'essai échoue.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-mdpi")
class ParcoursMusicienTest {
    companion object {
        /** Codes d'appairage du compte « camille » : tablette, liseuse, puis ré-appairage de la tablette. */
        private val CODES = listOf("HJKM-NPQR", "PQRS-TVWX", "2345-6789")
        private lateinit var serveur: ServeurDeTest

        @JvmStatic
        @BeforeClass
        fun demarrer() {
            serveur = ServeurDeTest.demarrer(CODES, avecWorker = true)
        }

        @JvmStatic
        @AfterClass
        fun arreter() {
            if (::serveur.isInitialized) serveur.arreter()
        }
    }

    @get:Rule
    val compose = createEmptyComposeRule()

    private val captures = File("build/captures-integration").apply { mkdirs() }
    private val moteurPdf = MoteurPdfPdfium(ServeurDeTest.python)
    private val tablettes = ArrayList<ConteneurEssai>()
    private var scenario: ActivityScenario<ActivitePrincipale>? = null

    @After
    fun fermer() {
        scenario?.close()
        tablettes.forEach { it.fermer() }
        moteurPdf.effacer()
    }

    // ---------------------------------------------------------------------------------------------
    // Une tablette : le Conteneur de la vraie appli (fils Main et IO, vraie heure), un moteur PDF qui
    // lit les vrais PDF du NAS, et un client qui passe par le « Wi-Fi » de l'essai.
    // ---------------------------------------------------------------------------------------------

    private class Tablette(val essai: ConteneurEssai, val reseau: ReseauSimule) {
        val c: Conteneur get() = essai.conteneur
    }

    private fun nouvelleTablette(profil: ProfilEcran): Tablette {
        val essai = ConteneurEssai.creer(
            profil = profil,
            horloges = Horloges.SYSTEME,
            moteurPdf = moteurPdf,
            fils = Dispatchers.Main.immediate,
            io = Dispatchers.IO,
        )
        tablettes += essai
        val reseau = ReseauSimule()
        val c = essai.conteneur
        // Le client de l'appli (en-tête X-Version-App compris), mais qui accepte l'adresse http de la
        // machine elle-même (127.0.0.1), que la politique réelle réserve aux adresses du réseau local.
        val client = ClientApi(
            adresses = { c.depot.etat().adresses },
            jeton = { c.coffre.jeton() },
            appareil = { runBlocking { c.reglages.actuels().appareilUuid } },
            base = OkHttpClient.Builder().addInterceptor(reseau).addInterceptor(EnTeteVersionApp(c.versionCode)).build(),
            choix = ChoixAdresse(permise = { true }),
        )
        c.declencheursSynchro.utiliserClient(client)
        c.declencheursSynchro.placeLibre = { 50_000_000_000L }
        return Tablette(essai, reseau)
    }

    /** L'appli s'ouvre sur cette tablette (une seule activité à la fois dans l'essai). */
    private fun ouvrirAppli(t: Tablette, qualificatifs: String) {
        scenario?.close()
        RuntimeEnvironment.setQualifiers(qualificatifs)
        ApplicationProvider.getApplicationContext<AppliPartitions>().installer(t.c)
        scenario = ActivityScenario.launch(ActivitePrincipale::class.java)
        attendre("l'appli démarre") { existe("ecran:Bienvenue") || existe("ecran:Bibliothèque") }
    }

    // ---------------------------------------------------------------------------------------------
    // Outils d'interface
    // ---------------------------------------------------------------------------------------------

    /** Attend une condition en laissant tourner l'appli (le temps de l'appli avance comme le vrai). */
    private fun attendre(quoi: String, delaiMs: Long = 60_000, condition: () -> Boolean) {
        val limite = System.currentTimeMillis() + delaiMs
        while (true) {
            // Le temps avance pour les deux horloges de l'essai : celle du fil principal (Handler) et
            // celle de Compose (les `delay` des écrans, comme l'attente d'une synchro déjà en cours).
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(50))
            compose.mainClock.advanceTimeBy(50)
            compose.waitForIdle()
            if (condition()) return
            if (System.currentTimeMillis() > limite) {
                photo("echec")
                throw AssertionError("Délai dépassé : $quoi\n${diagnostic()}")
            }
            Thread.sleep(20)
        }
    }

    /** L'état des synchros de chaque tablette et la fin des journaux du NAS (pour comprendre un échec). */
    private fun diagnostic(): String = buildString {
        for ((i, t) in tablettes.withIndex()) {
            val o = t.conteneur.declencheursSynchro.orchestrateur
            appendLine("Tablette ${i + 1} : occupée=${o.occupee}, dernière=${o.dernier.value}, progression=${o.progression.value}")
        }
        appendLine("--- serveur ---")
        appendLine(serveur.journalDuServeur())
        appendLine("--- worker ---")
        appendLine(serveur.journalDuWorker().takeLast(1000))
    }

    private fun existe(tag: String) = compose.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()

    private fun texteVisible(texte: String) = compose.onAllNodesWithText(texte, substring = true).fetchSemanticsNodes().isNotEmpty()

    private fun tag(tag: String): SemanticsNodeInteraction = compose.onAllNodesWithTag(tag, useUnmergedTree = true)[0]

    /** Un toucher sur un bouton, par son action (sans ondulation ni course avec l'animation). */
    private fun toucher(noeud: SemanticsNodeInteraction) {
        noeud.performSemanticsAction(SemanticsActions.OnClick)
        compose.waitForIdle()
    }

    private fun toucherTag(t: String) {
        attendre("« $t » affiché") { existe(t) }
        toucher(tag(t))
    }

    private fun toucherTexte(texte: String) {
        attendre("« $texte » affiché") { texteVisible(texte) }
        toucher(compose.onAllNodesWithText(texte, substring = false)[0])
    }

    private fun activite(): Activity {
        var a: Activity? = null
        scenario!!.onActivity { a = it }
        return a!!
    }

    /** Capture de tout l'écran (fenêtre de l'activité), à regarder. */
    @OptIn(ExperimentalRoborazziApi::class)
    private fun photo(nom: String) {
        compose.waitForIdle()
        val s = scenario ?: return
        s.onActivity { act ->
            act.window.decorView.captureRoboImage(
                File(captures, "$nom.png").path,
                roborazziOptions = RoborazziOptions(taskType = RoborazziTaskType.Record),
            )
        }
    }

    // La pédale Bluetooth : ses appuis arrivent à l'activité comme des touches de clavier.
    private var tempsTouches = SystemClock.uptimeMillis() + 10_000

    private fun pedale(code: Int) {
        tempsTouches += 1_000 // au-delà de l'anti-rebond
        val t = tempsTouches
        scenario!!.onActivity { act ->
            act.dispatchKeyEvent(KeyEvent(t, t, KeyEvent.ACTION_DOWN, code, 0))
            act.dispatchKeyEvent(KeyEvent(t, t + 80, KeyEvent.ACTION_UP, code, 0))
        }
        compose.waitForIdle()
    }

    /** Un trait au stylet, en pixels de la vue de contenu (contact, mouvement, levée), comme un vrai stylet. */
    private fun traitAuStylet(points: List<Pair<Float, Float>>) {
        val t0 = SystemClock.uptimeMillis()
        fun ev(action: Int, x: Float, y: Float, t: Long): MotionEvent {
            val p = MotionEvent.PointerProperties().apply {
                id = 0
                toolType = MotionEvent.TOOL_TYPE_STYLUS
            }
            val c = MotionEvent.PointerCoords().apply {
                this.x = x
                this.y = y
                pressure = 0.7f
                touchMajor = 3f
                touchMinor = 3f
            }
            return MotionEvent.obtain(t0, t, action, 1, arrayOf(p), arrayOf(c), 0, 0, 1f, 1f, 0, 0, InputDevice.SOURCE_STYLUS, 0)
        }
        scenario!!.onActivity { act ->
            val decor = act.findViewById<ViewGroup>(android.R.id.content)
            val (x0, y0) = points.first()
            decor.dispatchTouchEvent(ev(MotionEvent.ACTION_DOWN, x0, y0, t0))
            points.drop(1).forEachIndexed { i, (x, y) -> decor.dispatchTouchEvent(ev(MotionEvent.ACTION_MOVE, x, y, t0 + 12L * (i + 1))) }
            val (xn, yn) = points.last()
            decor.dispatchTouchEvent(ev(MotionEvent.ACTION_UP, xn, yn, t0 + 12L * points.size))
        }
        compose.waitForIdle()
    }

    /** Montre la barre du lecteur (un toucher au milieu de l'écran), si elle est cachée. */
    private fun montrerBarreLecture() {
        if (existe("barre-lecture")) return
        tag("ecran:Lecture").performTouchInput { click(center) }
        attendre("barre du lecteur") { existe("barre-lecture") }
    }

    private fun repere(): String =
        compose.onAllNodesWithTag("repere", useUnmergedTree = true).fetchSemanticsNodes().firstOrNull()
            ?.config?.getOrNull(SemanticsProperties.Text)?.joinToString { it.text } ?: ""

    private fun annotations(c: Conteneur, partie: String) = c.depot.lignes().filter {
        it.type == TypesObjet.ANNOTATION && !it.supprime && (it.donnees["partie"] as? JsonPrimitive)?.contentOrNull == partie
    }

    private fun texte(o: JsonObject, cle: String) = (o[cle] as? JsonPrimitive)?.contentOrNull

    // ---------------------------------------------------------------------------------------------

    @Test
    fun `un musicien importe, appaire, lit, annote hors ligne puis synchronise, et tout arrive au NAS et sur sa liseuse`() {
        // =====================================================================================
        // 1. Sur le site du NAS : dépôt, analyse par le worker, vérification, validation.
        // =====================================================================================
        val site = SiteWeb(serveur.adresse)
        site.connecter("camille", "partitions-demo")
        val pdf = File(ServeurDeTest.depotGit, "jeu-essai/pdf/harmonie-40p.pdf")
        val imp = site.deposer(pdf)
        site.attendre(imp, "a_verifier", serveur)
        val verification = site.verification(imp)
        val proposition = verification["proposition"]!!.jsonObject
        val oeuvreProposee = proposition["oeuvres"]!!.jsonArray.single().jsonObject
        assertEquals("Marche des Volontaires", texte(oeuvreProposee, "titre"))
        assertEquals("Louis Ganne", texte(oeuvreProposee, "compositeur"))
        val segments = proposition["segments"]!!.jsonArray.map { it.jsonObject }
        assertTrue(
            "la 1re clarinette est reconnue (pages 14-15)",
            segments.any {
                texte(it, "instrument") == "Clarinette" && texte(it, "pupitre") == "1" && texte(it, "debut") == "13" &&
                    texte(it, "fin") == "14" && texte(it, "ecarte") == "false"
            },
        )
        val harmonie = verification["ensembles"]!!.jsonArray.map { it.jsonObject }.single { texte(it, "nom")!!.startsWith("Harmonie") }
        site.valider(imp, SiteWeb.avecFormations(proposition, listOf(texte(harmonie, "uuid")!!)))
        site.attendre(imp, "valide", serveur)
        val (oeuvre, partie) = serveur.python(
            "from bibliotheque.models import Oeuvre, Partie; o = Oeuvre.objects.get(titre='Marche des Volontaires'); " +
                "p = Partie.objects.get(oeuvre=o, instrument__nom='Clarinette', pupitre='1'); print(o.uuid, p.uuid)",
        ).split(" ")
        assertEquals(
            "l'œuvre est au répertoire de l'harmonie, avec ses parties",
            "Harmonie de démonstration 20",
            serveur.python(
                "from bibliotheque.models import Oeuvre, Partie, Repertoire; o = Oeuvre.objects.get(uuid='$oeuvre'); " +
                    "print(Repertoire.objects.get(oeuvre=o).ensemble.nom, Partie.objects.filter(oeuvre=o).count())",
            ),
        )

        // =====================================================================================
        // 2. La tablette, premier lancement par l'interface.
        // =====================================================================================
        val t1 = nouvelleTablette(ProfilEcran.CLASSIQUE)
        ouvrirAppli(t1, ProfilsCapture.TABLETTE.qualificatifs)
        attendre("bienvenue") { existe("etape:bienvenue") }
        photo("01-bienvenue")
        toucherTexte("Commencer")

        // Appairage : adresse tapée sans « http:// », code en minuscules, comme on le lit sur le site.
        attendre("formulaire d'appairage") { existe("appairage:adresse") }
        tag("appairage:adresse").performTextReplacement("127.0.0.1:${serveur.port}")
        tag("appairage:code").performTextReplacement(CODES[0].lowercase())
        photo("02-appairage")
        toucherTexte("Relier la tablette")
        attendre("appairage réussi") { existe("etape:liseuse") }
        assertTrue(t1.c.coffre.jeton() != null)

        toucher(tag("profil:classique"))
        toucherTexte("Continuer")
        // Périmètre : les fiches sont arrivées (synchro sans PDF juste après l'appairage) ; l'estimation
        // de chaque choix s'affiche.
        attendre("périmètre estimé") { existe("etape:perimetre") && texteVisible("partitions ·") }
        photo("03-perimetre")
        toucherTexte("Continuer")
        attendre("ne pas déranger") { existe("etape:ne_pas_deranger") }
        toucherTexte("Plus tard")
        attendre("batterie") { existe("etape:batterie") }
        toucherTexte("Plus tard")
        attendre("pédale") { existe("etape:pedale") }

        // La pédale : « Apprendre ma pédale », pas à pas ; elle envoie Page suivante / Page précédente.
        toucherTexte("Apprendre ma pédale")
        toucherTexte("Apprendre pas à pas")
        attendre("assistant en attente") { existe("assistant-attente") }
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("2e étape de l'assistant") { texteVisible("Étape 2 sur 2") }
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        attendre("pédale prête") { texteVisible("Votre pédale est prête.") }
        photo("04-pedale-apprise")
        attendre("pédale enregistrée") {
            t1.c.reglagesActuels.value.pedale.affectations[KeyEvent.KEYCODE_PAGE_DOWN] == ActionPedale.SUIVANTE &&
                t1.c.reglagesActuels.value.pedale.affectations[KeyEvent.KEYCODE_PAGE_UP] == ActionPedale.PRECEDENTE
        }
        toucherTexte("Terminer")
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        attendre("retour au premier lancement") { existe("etape:pedale") }
        toucherTexte("Lancer la première synchronisation")
        attendre("première synchronisation terminée", 180_000) { texteVisible("Ouvrir la bibliothèque") }
        photo("05-premiere-synchro")
        val apresPremiere = t1.c.declencheursSynchro.orchestrateur.dernier.value!!
        assertEquals(apresPremiere.message, IssueSynchro.TERMINEE, apresPremiere.issue)
        assertEquals(0, apresPremiere.fichiersManquants)
        toucherTexte("Ouvrir la bibliothèque")
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        assertTrue(runBlocking { t1.c.reglages.actuels().premierLancementTermine })
        // Ma partie (périmètre « mes parties ») est sur la tablette, vérifiée.
        val fichierPartie = t1.c.depot.ligne(partie)!!.donnees["fichier"]!!.jsonObject["sha256"]!!.jsonPrimitive.content
        assertEquals(EtatsFichier.PRESENT, t1.c.base.fichiers().tous().single { it.sha256 == fichierPartie }.etat)

        // =====================================================================================
        // 3. La bibliothèque, puis « sa » partie : la clarinette 1 s'ouvre directement.
        // =====================================================================================
        val rubriqueHarmonie = "rubrique:formation:${texte(harmonie, "uuid")}"
        toucherTag(rubriqueHarmonie)
        attendre("la marche au répertoire") { existe("oeuvre:$oeuvre") }
        photo("06-bibliotheque-harmonie")
        toucherTag("oeuvre:$oeuvre")
        attendre("partie ouverte") { repere().contains("p. 1/2") }
        assertEquals("rendue par PDFium à partir du PDF téléchargé", 1, moteurPdf.fichiersRendus)
        photo("07-lecture-page-1")

        // Pédale : page suivante, puis précédente.
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2") { repere().contains("p. 2/2") }
        photo("08-lecture-page-2-pedale")
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        attendre("retour page 1") { repere().contains("p. 1/2") }

        // Demi-page : « Affichage », « Demi-page » ; la pédale montre le haut de la page 2 sous la
        // fin de la page 1, puis la page 2 entière.
        montrerBarreLecture()
        toucherTexte("Affichage")
        toucherTexte("Demi-page")
        attendre("mode demi-page enregistré") { t1.c.reglagesActuels.value.modePage.type == fr.partitions.noyau.navigation.ModePage.DEMI_PAGE }
        toucherTexte("Affichage") // referme le panneau
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        compose.waitForIdle()
        photo("09-demi-page")
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2 entière") { repere().contains("p. 2/2") }
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        attendre("revenu à la page 1") { repere().contains("p. 1/2") }

        // Annoter : le stylo, un trait au stylet ; puis un symbole posé d'un toucher.
        montrerBarreLecture()
        toucherTexte("Annoter")
        attendre("barre d'annotations") { existe("barre-annotations") }
        traitAuStylet((0..12).map { i -> 560f + 14f * i to 330f + (if (i % 2 == 0) 0f else 10f) })
        attendre("trait enregistré") { annotations(t1.c, partie).any { texte(it.donnees, "type") == "trait" } }
        toucherTag("outil-symbole")
        toucherTag("symbole-respiration")
        tag("calque-entree").performTouchInput { click(Offset(width * 0.62f, height * 0.42f)) }
        attendre("symbole enregistré") { annotations(t1.c, partie).any { texte(it.donnees, "type") == "symbole" } }
        photo("10-annotations")
        toucherTag("terminer")
        assertEquals(2, annotations(t1.c, partie).size)
        assertTrue("écrites dans la base, en attente d'envoi", annotations(t1.c, partie).all { it.enAttente })

        // =====================================================================================
        // 4. Le Wi-Fi est coupé : on lit, on annote, on crée une setlist. Rien n'a besoin du NAS.
        // =====================================================================================
        t1.reseau.couper()
        val aboutiesAvant = t1.reseau.abouties.get()
        pedale(KeyEvent.KEYCODE_PAGE_DOWN) // haut de la page 2 en demi-page
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2 hors ligne") { repere().contains("p. 2/2") }
        montrerBarreLecture()
        toucherTexte("Annoter")
        attendre("barre d'annotations") { existe("barre-annotations") }
        traitAuStylet((0..10).map { i -> 600f + 12f * i to 420f - 6f * i })
        attendre("trait hors ligne enregistré") { annotations(t1.c, partie).size == 3 }
        photo("11-annotation-hors-ligne")
        toucherTag("terminer")
        // On quitte la partie : une synchro est tentée (annotations en attente), elle échoue sans bruit.
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        attendre("NAS injoignable signalé") { texteVisible("NAS éteint ou hors de portée") }
        photo("12-bibliotheque-hors-ligne")

        // Une setlist créée hors ligne.
        toucherTexte("Setlists")
        attendre("setlists") { existe("ecran:Setlists") }
        toucherTexte("Nouvelle setlist")
        attendre("éditeur de setlist") { existe("champ-titre") }
        tag("champ-titre").performTextReplacement("Concert du Nouvel An")
        toucherTexte("Harmonie de démonstration")
        tag("champ-date").performTextReplacement("10/01/2027")
        tag("champ-heure").performTextReplacement("16h")
        toucherTag("ajouter-morceau")
        attendre("panneau des morceaux") { existe("ajouter:$oeuvre") }
        toucher(tag("ajouter:$oeuvre"))
        attendre("morceau ajouté") { texteVisible("« Marche des Volontaires » ajouté") }
        toucherTag("fermer-panneau")
        photo("13-setlist-edition-hors-ligne")
        toucherTag("enregistrer")
        attendre("setlist enregistrée et affichée") { existe("ecran:Setlist") && existe("jouer") }
        photo("14-setlist-hors-ligne")
        val setlist = t1.c.depot.lignes().single { it.type == TypesObjet.SETLIST && texte(it.donnees, "titre") == "Concert du Nouvel An" }
        assertTrue(setlist.enAttente)
        assertEquals("aucune requête n'a atteint le NAS hors ligne", aboutiesAvant, t1.reseau.abouties.get())
        assertTrue("des synchros automatiques ont été tentées (et refusées)", t1.reseau.refusees.get() > 0)
        assertTrue(runBlocking { t1.c.declencheursSynchro.orchestrateur.enAttente() }.file >= 4) // 3 annotations, 1 setlist

        // =====================================================================================
        // 5. Retour du Wi-Fi : « Synchroniser maintenant ».
        // =====================================================================================
        t1.reseau.retablir()
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        attendre("setlists") { existe("ecran:Setlists") }
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        toucherTexte("Synchronisation")
        toucherTag("etat:synchroniser")
        attendre("synchro terminée", 120_000) {
            t1.c.declencheursSynchro.orchestrateur.dernier.value?.issue == IssueSynchro.TERMINEE &&
                !t1.c.declencheursSynchro.orchestrateur.occupee
        }
        assertEquals(0, runBlocking { t1.c.declencheursSynchro.orchestrateur.enAttente() }.file)
        photo("15-etat-synchro")

        // =====================================================================================
        // 6. Côté NAS : tout est arrivé, au nom de Camille, avec l'historique.
        // =====================================================================================
        val appareil1 = runBlocking { t1.c.reglages.actuels().appareilUuid }!!
        assertEquals(
            "3 symbole=1 trait=2",
            serveur.python(
                "from bibliotheque.models import Annotation; from collections import Counter; " +
                    "q = Annotation.objects.filter(partie__uuid='$partie', utilisateur__username='camille', supprime=False); " +
                    "c = Counter(q.values_list('type', flat=True)); print(q.count(), ' '.join(f'{k}={v}' for k, v in sorted(c.items())))",
            ),
        )
        assertEquals(
            "Concert du Nouvel An 2027-01-10 16:00:00 Harmonie de démonstration camille oeuvre:$oeuvre",
            serveur.python(
                "from bibliotheque.models import Setlist; s = Setlist.objects.get(titre='Concert du Nouvel An'); " +
                    "print(s.titre, s.date, s.heure, s.ensemble.nom, s.proprietaire.username, " +
                    "' '.join(e['type'] + ':' + e.get('oeuvre', '') for e in s.elements))",
            ),
        )
        // Historique : la setlist créée par Camille depuis CETTE tablette (§6.4 : chaque écriture de
        // setlist par une tablette est tracée ; les annotations, trop nombreuses, ne le sont pas).
        assertEquals(
            "creer tablette camille",
            serveur.python(
                "from bibliotheque.models import Setlist, Historique; s = Setlist.objects.get(titre='Concert du Nouvel An'); " +
                    "h = Historique.objects.get(objet_uuid=s.uuid, appareil__uuid='$appareil1'); " +
                    "print(h.action, h.via, h.utilisateur.username)",
            ),
        )
        // La synchro réussie est notée sur la fiche de la tablette (page « Tablettes » du site).
        assertEquals(
            "True 0",
            serveur.python(
                "from synchro.models import Appareil; a = Appareil.objects.get(uuid='$appareil1'); " +
                    "print(a.derniere_synchro_reussie is not None, a.etat.get('en_attente'))",
            ),
        )

        // =====================================================================================
        // 7. La liseuse de Camille (e-ink, portrait), reliée au même compte : tout arrive.
        // =====================================================================================
        val t2 = nouvelleTablette(ProfilEcran.EINK)
        ouvrirAppli(t2, ProfilsCapture.LISEUSE.qualificatifs)
        toucherTexte("Commencer")
        attendre("formulaire d'appairage") { existe("appairage:adresse") }
        tag("appairage:adresse").performTextReplacement("127.0.0.1:${serveur.port}")
        tag("appairage:code").performTextReplacement(CODES[1])
        toucherTexte("Relier la tablette")
        attendre("liseuse reliée") { existe("etape:liseuse") }
        toucher(tag("profil:eink"))
        toucherTexte("Continuer")
        attendre("périmètre") { existe("etape:perimetre") }
        toucherTexte("Continuer")
        toucherTexte("Plus tard")
        attendre("batterie") { existe("etape:batterie") }
        toucherTexte("Plus tard")
        toucherTexte("Lancer la première synchronisation")
        attendre("première synchronisation de la liseuse", 180_000) { texteVisible("Ouvrir la bibliothèque") }
        toucherTexte("Ouvrir la bibliothèque")
        attendre("bibliothèque de la liseuse") { existe("ecran:Bibliothèque") }
        assertEquals("annotations arrivées sur la liseuse", 3, annotations(t2.c, partie).size)
        val setlist2 = t2.c.depot.lignes().single { it.type == TypesObjet.SETLIST && texte(it.donnees, "titre") == "Concert du Nouvel An" }
        assertEquals(setlist.uuid, setlist2.uuid)
        photo("16-liseuse-bibliotheque")
        // Liseuse : pas d'animation. L'écran suivant est là dès les premières images, l'ancien a
        // disparu (sur la tablette classique, un fondu de 150 ms les montre ensemble).
        compose.mainClock.autoAdvance = false
        toucher(compose.onAllNodesWithText("Setlists")[0])
        val suite = (1..20).map { i ->
            compose.mainClock.advanceTimeByFrame()
            "$i:${if (existe("ecran:Setlists")) "S" else "-"}${if (existe("ecran:Bibliothèque")) "B" else "-"}"
        }
        compose.mainClock.autoAdvance = true
        assertTrue("liseuse : changement d'écran sans fondu $suite", false)
        toucherTag("setlist:${setlist.uuid}")
        attendre("setlist prête hors ligne") { existe("ecran:Setlist") && texteVisible("Prête hors ligne") }
        photo("17-liseuse-setlist")
        toucherTag("jouer")
        attendre("lecture de la setlist") { repere().contains("p. 1/2") }
        photo("18-liseuse-lecture-annotations")
        assertEquals(
            "le calque de la liseuse dessine les annotations de Camille",
            2, // page 1 : le trait et le symbole
            compose.onAllNodesWithTag("calque-annotations", useUnmergedTree = true).fetchSemanticsNodes().sumOf { n ->
                n.config.getOrNull(fr.partitions.lecteur.annotations.NombreAnnotations) ?: 0
            },
        )

        // Règle d'or 6 : sur scène, rien ne surprend. Aucun Toast ni fenêtre, retour intercepté,
        // écran allumé, aucune synchro ; la sortie de scène (appui long) en lance une.
        val toasts = ShadowToast.shownToastCount()
        val fenetres = ShadowDialog.getShownDialogs().size
        montrerBarreLecture()
        toucherTexte("Scène")
        attendre("en scène") { t2.c.etatScene.enScene && existe("quitter-scene") }
        val requetesAvant = t2.reseau.abouties.get()
        t2.c.declencheursSynchro.demander() // ce que feraient le retour au premier plan ou la minuterie
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        attendre("phrase discrète au lieu du retour") { existe("indice-sortie") }
        photo("19-liseuse-scene")
        assertTrue("le lecteur reste ouvert", existe("ecran:Lecture") && t2.c.etatScene.enScene)
        assertTrue(
            "écran toujours allumé",
            activite().window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON != 0,
        )
        repeat(20) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(50)); compose.waitForIdle() }
        assertEquals("aucune synchro en scène", requetesAvant, t2.reseau.abouties.get())
        tag("quitter-scene").performTouchInput { longClick(durationMillis = 2_500) }
        attendre("sortie de scène") { !t2.c.etatScene.enScene }
        attendre("synchro après la sortie de scène") { t2.reseau.abouties.get() > requetesAvant }
        assertEquals("aucun Toast", toasts, ShadowToast.shownToastCount())
        assertEquals("aucune fenêtre", fenetres, ShadowDialog.getShownDialogs().size)

        // =====================================================================================
        // 8. Règle d'or 5 : une révocation ne fait rien perdre ; un ré-appairage renvoie tout.
        // =====================================================================================
        serveur.python(
            "from synchro.models import Appareil; from synchro import services; " +
                "a = Appareil.objects.get(uuid='$appareil1'); services.revoquer(a, par=a.utilisateur)",
        )
        ouvrirAppli(t1, ProfilsCapture.TABLETTE.qualificatifs)
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        val lignesAvant = t1.c.depot.lignes().size
        val fichiersAvant = t1.c.base.fichiers().tous().count { it.etat == EtatsFichier.PRESENT }
        // Une annotation écrite après la révocation (la tablette ne le sait pas encore).
        val apres = runBlocking {
            t1.c.ecritures.creerAnnotation(
                partie,
                1,
                "texte",
                kotlinx.serialization.json.buildJsonObject {
                    put("x", JsonPrimitive(0.1)); put("y", JsonPrimitive(0.1)); put("texte", JsonPrimitive("Respirer"))
                    put("taille", JsonPrimitive(0.025)); put("couleur", JsonPrimitive("#000000"))
                },
            )
        }
        toucherTexte("Synchronisation")
        attendre("pas de synchro en cours") { !t1.c.declencheursSynchro.orchestrateur.occupee }
        toucherTag("etat:synchroniser")
        attendre("jeton refusé") { t1.c.declencheursSynchro.orchestrateur.dernier.value?.issue == IssueSynchro.JETON_REFUSE }
        photo("20-tablette-revoquee")
        assertTrue("rien n'est effacé", t1.c.depot.lignes().size >= lignesAvant + 1)
        assertEquals(fichiersAvant, t1.c.base.fichiers().tous().count { it.etat == EtatsFichier.PRESENT })
        assertTrue(t1.c.depot.ligne(apres.uuid)!!.enAttente)
        assertEquals(4, annotations(t1.c, partie).size)

        // « Relier de nouveau au NAS » (écran d'état), avec un nouveau code : l'appli revient seule à
        // l'écran d'état et lance une synchro, qui envoie ce qui attendait.
        toucherTag("etat:relier")
        attendre("formulaire d'appairage") { existe("appairage:adresse") }
        tag("appairage:adresse").performTextReplacement("127.0.0.1:${serveur.port}")
        tag("appairage:code").performTextReplacement(CODES[2])
        toucherTexte("Relier la tablette")
        attendre("retour à l'écran d'état") { existe("etat:synchroniser") }
        attendre("synchro après ré-appairage", 120_000) {
            !t1.c.depot.ligne(apres.uuid)!!.enAttente && !t1.c.declencheursSynchro.orchestrateur.occupee
        }
        assertEquals(IssueSynchro.TERMINEE, t1.c.declencheursSynchro.orchestrateur.dernier.value?.issue)
        photo("21-reliee-de-nouveau")
        assertEquals(
            "Respirer",
            serveur.python("from bibliotheque.models import Annotation; print(Annotation.objects.get(uuid='${apres.uuid}').donnees['texte'])"),
        )
        assertEquals(fichiersAvant, t1.c.base.fichiers().tous().count { it.etat == EtatsFichier.PRESENT })
    }
}
