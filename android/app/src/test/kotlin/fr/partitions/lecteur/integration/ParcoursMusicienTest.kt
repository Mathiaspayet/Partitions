package fr.partitions.lecteur.integration

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Canvas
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
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performScrollToNode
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
import fr.partitions.lecteur.annotations.NombreAnnotations
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.reseau.ChoixAdresse
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowDialog
import org.robolectric.shadows.ShadowToast
import java.io.File
import java.time.Duration
import java.time.LocalDate
import java.time.format.DateTimeFormatter

/**
 * L'essai de bout en bout : un musicien, son NAS et ses deux tablettes, pour de vrai.
 *
 * - Le NAS est un vrai serveur Django avec son worker (`ci/serveur_de_test.sh`, base de démonstration :
 *   Camille joue la clarinette 1 dans l'harmonie ; Sacha est l'autre compte de la maison).
 * - 1. Camille importe sur le site une partition d'harmonie du jeu d'essai (`harmonie-40p.pdf`,
 *   40 pages, 20 parties) : dépôt, analyse par le worker, vérification et validation, avec l'œuvre
 *   ajoutée au répertoire de l'harmonie.
 * - 2. Sa tablette (paysage) fait le premier lancement par l'interface : appairage par le formulaire,
 *   apprentissage de la pédale (touches envoyées à l'activité), première synchronisation.
 * - 3. Elle ouvre sa partie depuis la bibliothèque, tourne les pages à la pédale, passe en demi-page,
 *   annote au stylet (évènements de stylet envoyés à la fenêtre) et pose un symbole.
 * - 4. Le Wi-Fi est coupé : elle annote encore, ouvre une autre partie jamais ouverte (rendue depuis le
 *   PDF de la tablette) et crée une setlist ; aucune requête n'aboutit, rien ne manque, aucune fenêtre.
 * - 5. Retour du Wi-Fi : « Synchroniser maintenant ». 6. Côté NAS : annotations et setlist présentes,
 *   à son nom, avec leur historique.
 * - 7. Sauvegarde du NAS (la vraie commande), puis Camille ajoute un texte et un lieu, synchronisés ;
 *   le NAS est arrêté et RESTAURÉ (la vraie commande, comme sur le NAS) : il a perdu ces deux
 *   changements, la tablette non ; à la synchro suivante (nouvelle époque), elle les lui rend.
 * - 8. Sa liseuse (e-ink, portrait), reliée au même compte, reçoit tout (dont ce qui a été rendu après la
 *   restauration) ; les écrans y changent d'un coup, sans fondu (film image par image, comparé à celui
 *   de la tablette classique). Sacha met 16 œuvres à la corbeille et la vide : la liseuse, qui ne l'a pas
 *   vu passer, ne retire rien (garde-fou des 50 %) ; en scène, ni bandeau, ni Toast, ni fenêtre, ni
 *   synchro ; « retour » intercepté, écran allumé ; hors scène, Camille confirme dans l'écran d'état et
 *   les fiches partent (les PDF restent 7 jours).
 * - 9. Règle d'or 5 : la tablette révoquée sur le site garde tout (annotation faite après la révocation
 *   comprise) ; reliée de nouveau, elle envoie ce qui attendait et ne retire rien d'elle-même.
 *
 * Captures à chaque étape clé dans `app/build/captures-integration/` (heures et uuid changent d'un essai
 * à l'autre : elles ne sont pas comparées à des références, elles sont à regarder).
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
        /** La rubrique « Synchronisation » : à côté de la liste de « Plus » sur la tablette, seule à l'écran sur la liseuse. */
        private const val ECRAN_ETAT = "rubrique:Synchronisation"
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

    private val captures = File("build/captures-integration").apply {
        deleteRecursively() // captures du dernier essai seulement
        mkdirs()
    }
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
        val orchestrateur get() = c.declencheursSynchro.orchestrateur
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
        // C'est le seul client de l'appli : synchro, PDF, vignettes, appairage et mises à jour y passent.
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

    /** Fait défiler le répertoire d'une formation jusqu'à ce repère (chaque morceau a ses boutons : la liste est longue). */
    private fun allerDansLeRepertoire(t: String) = attendre("« $t » au répertoire") {
        existe("repertoire") && runCatching { compose.onNodeWithTag("repertoire").performScrollToNode(hasTestTag(t)) }.isSuccess && existe(t)
    }

    private fun toucherTexte(texte: String) {
        attendre("« $texte » affiché") { texteVisible(texte) }
        toucher(compose.onAllNodesWithText(texte, substring = false)[0])
    }

    /** Le geste « retour » (ou le bouton retour d'Android). */
    private fun retour() {
        scenario!!.onActivity { (it as ActivitePrincipale).onBackPressedDispatcher.onBackPressed() }
        compose.waitForIdle()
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

    /**
     * Les fenêtres ouvertes par l'appli (activité, dialogues, menus surgissants, Toasts système…), telles
     * que le gestionnaire de fenêtres d'Android les tient : une seule tant que rien ne surgit.
     */
    private fun fenetres(): Int {
        val classe = Class.forName("android.view.WindowManagerGlobal")
        val instance = classe.getMethod("getInstance").invoke(null)
        val vues = classe.getDeclaredField("mViews").apply { isAccessible = true }.get(instance) as List<*>
        return vues.size
    }

    /** L'image de l'écran à cet instant (pixels de la fenêtre de l'activité). */
    private fun imageEcran(): Bitmap {
        var image: Bitmap? = null
        scenario!!.onActivity { act ->
            val vue = act.window.decorView
            image = Bitmap.createBitmap(vue.width, vue.height, Bitmap.Config.ARGB_8888).also { vue.draw(Canvas(it)) }
        }
        return image!!
    }

    private fun pixels(b: Bitmap) = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }

    /** Ce qu'un film a vu : les trames où l'image change, et celles où les deux écrans sont là à la fois. */
    private data class Film(val changements: List<Int>, val deuxEcrans: List<Int>)

    /**
     * Filme le passage de l'écran [depart] à l'écran [arrivee] (tags `ecran:…`) pendant [action] : une
     * image avant, puis une par trame (16 ms) pendant [trames] trames, l'horloge de Compose avançant
     * trame par trame. Note les trames où l'image change (gardées en `<nom>-trame-NN.png` pour qu'on les
     * regarde) et celles où les deux écrans sont composés ensemble : c'est la signature d'une
     * transition animée (fondu), quel que soit son dessin.
     */
    private fun filmer(nom: String, depart: String, arrivee: String, trames: Int = 24, action: () -> Unit): Film {
        compose.waitForIdle()
        compose.mainClock.autoAdvance = false
        try {
            var precedente = imageEcran()
            var pixelsPrecedents = pixels(precedente)
            File(captures, "$nom-trame-00.png").outputStream().use { precedente.compress(Bitmap.CompressFormat.PNG, 100, it) }
            action()
            val changements = ArrayList<Int>()
            val deuxEcrans = ArrayList<Int>()
            for (i in 1..trames) {
                compose.mainClock.advanceTimeByFrame()
                if (existe("ecran:$depart") && existe("ecran:$arrivee")) deuxEcrans += i
                val image = imageEcran()
                val p = pixels(image)
                if (!p.contentEquals(pixelsPrecedents)) {
                    changements += i
                    File(captures, "$nom-trame-%02d.png".format(i)).outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
                }
                precedente.recycle()
                precedente = image
                pixelsPrecedents = p
            }
            precedente.recycle()
            return Film(changements, deuxEcrans)
        } finally {
            compose.mainClock.autoAdvance = true
            compose.waitForIdle()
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

    private fun parties(c: Conteneur) = c.depot.lignes().count { it.type == TypesObjet.PARTIE && !it.supprime }

    private fun pdfPresents(c: Conteneur) = c.base.fichiers().tous().count { it.etat == EtatsFichier.PRESENT }

    private fun texte(o: JsonObject, cle: String) = (o[cle] as? JsonPrimitive)?.contentOrNull

    /** « Plus » : la synchronisation, les réglages, l'aide. La page attend d'avoir toutes ses valeurs. */
    private fun ouvrirPlus() {
        toucherTag("rubrique:plus")
        attendre("la page Plus") { existe("rangee:SYNCHRONISATION") }
    }

    /** Écran d'état de la synchro, « Synchroniser maintenant », puis attente de la fin. */
    private fun synchroniserMaintenant(t: Tablette, quoi: String) {
        if (!existe(ECRAN_ETAT)) {
            ouvrirPlus()
            toucherTag("rangee:SYNCHRONISATION")
        }
        attendre("écran d'état de la synchro") { existe(ECRAN_ETAT) }
        attendre("pas de synchro en cours") { !t.orchestrateur.occupee }
        val avant = t.orchestrateur.dernier.value
        toucherTag("etat:synchroniser")
        attendre(quoi, 180_000) { t.orchestrateur.dernier.value !== avant && !t.orchestrateur.occupee }
    }

    private fun lignePython(code: String) = serveur.python(code)

    // ---------------------------------------------------------------------------------------------

    @Test
    fun `un musicien importe, appaire, lit, annote hors ligne, survit a une restauration du NAS, et tout arrive sur sa liseuse`() {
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
        val (oeuvre, partie) = lignePython(
            "from bibliotheque.models import Oeuvre, Partie; o = Oeuvre.objects.get(titre='Marche des Volontaires'); " +
                "p = Partie.objects.get(oeuvre=o, instrument__nom='Clarinette', pupitre='1'); print(o.uuid, p.uuid)",
        ).split(" ")
        assertEquals(
            "l'œuvre est au répertoire de l'harmonie, avec ses parties",
            "Harmonie de démonstration 20",
            lignePython(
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
        attendre("pédale prête") { texteVisible("Pédale prête") }
        photo("04-pedale-apprise")
        attendre("pédale enregistrée") {
            t1.c.reglagesActuels.value.pedale.affectations[KeyEvent.KEYCODE_PAGE_DOWN] == ActionPedale.SUIVANTE &&
                t1.c.reglagesActuels.value.pedale.affectations[KeyEvent.KEYCODE_PAGE_UP] == ActionPedale.PRECEDENTE
        }
        toucherTexte("Terminer")
        retour()
        attendre("retour au premier lancement") { existe("etape:pedale") }
        toucherTexte("Lancer la première synchronisation")
        attendre("première synchronisation terminée", 180_000) { texteVisible("Ouvrir la bibliothèque") }
        photo("05-premiere-synchro")
        val apresPremiere = t1.orchestrateur.dernier.value!!
        assertEquals(apresPremiere.message, IssueSynchro.TERMINEE, apresPremiere.issue)
        assertEquals(0, apresPremiere.fichiersManquants)
        toucherTexte("Ouvrir la bibliothèque")
        // « Chargement… » jusqu'à la réponse de la base, puis tout l'accueil d'un coup (§12.9).
        attendre("bibliothèque lue") { existe("ecran:Bibliothèque") && existe("rubrique:accueil") }
        assertTrue(runBlocking { t1.c.reglages.actuels().premierLancementTermine })
        // Ma partie (périmètre « mes parties ») est sur la tablette, vérifiée.
        val fichierPartie = t1.c.depot.ligne(partie)!!.donnees["fichier"]!!.jsonObject["sha256"]!!.jsonPrimitive.content
        assertEquals(EtatsFichier.PRESENT, t1.c.base.fichiers().tous().single { it.sha256 == fichierPartie }.etat)

        // Témoin du film image par image (étape 8) : sur la tablette classique, le changement d'écran
        // est un fondu de 150 ms. Pendant ce temps les deux écrans sont là ensemble, et l'image change
        // à presque chaque trame. Le film sait donc voir une animation.
        ouvrirPlus()
        val filmTablette = filmer("film-tablette", "Bibliothèque", "Aide") { toucher(tag("rangee:AIDE")) }
        assertTrue("tablette classique : le fondu se voit image par image $filmTablette", filmTablette.deuxEcrans.size >= 3 && filmTablette.changements.size >= 5)
        attendre("aide") { existe("ecran:Aide") }
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }

        // =====================================================================================
        // 3. La bibliothèque, puis « sa » partie : la clarinette 1 s'ouvre directement.
        // =====================================================================================
        val rubriqueHarmonie = "rubrique:formation:${texte(harmonie, "uuid")}"
        toucherTag(rubriqueHarmonie)
        allerDansLeRepertoire("oeuvre:$oeuvre")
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

        // Demi-page : « Affichage », « Demi-page » ; la pédale montre le haut de la page 2 au-dessus de
        // la fin de la page 1, puis la page 2 entière.
        montrerBarreLecture()
        toucherTexte("Affichage")
        toucherTexte("Demi-page")
        attendre("mode demi-page enregistré") { t1.c.reglagesActuels.value.modePage.type == ModePage.DEMI_PAGE }
        toucherTexte("Affichage") // referme le panneau
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("coupure de la demi-page") { existe("poignee-coupure") }
        photo("09-demi-page")
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2 entière") { repere().contains("p. 2/2") && !existe("poignee-coupure") }
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        pedale(KeyEvent.KEYCODE_PAGE_UP)
        attendre("revenu à la page 1") { repere().contains("p. 1/2") && !existe("poignee-coupure") }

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
        // 4. Le Wi-Fi est coupé : on lit, on annote, on ouvre une autre partie, on crée une setlist.
        //    Rien n'a besoin du NAS, et rien ne surgit.
        // =====================================================================================
        t1.reseau.couper()
        val aboutiesAvant = t1.reseau.abouties.get()
        val fenetresAvant = fenetres()
        val toastsAvant = ShadowToast.shownToastCount()
        val dialoguesAvant = ShadowDialog.getShownDialogs().size
        pedale(KeyEvent.KEYCODE_PAGE_DOWN) // haut de la page 2 en demi-page
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2 hors ligne") { repere().contains("p. 2/2") && !existe("poignee-coupure") }
        montrerBarreLecture()
        toucherTexte("Annoter")
        attendre("barre d'annotations") { existe("barre-annotations") }
        // La seule portée de la page 2 est tout en haut, sous la barre : « Barre en bas ».
        // Le choix est un réglage (écrit à part) : on attend que la barre soit vraiment descendue avant
        // d'écrire là où elle était, comme le musicien qui la voit bouger.
        toucherTag("deplacer-barre")
        attendre("barre descendue") { compose.onAllNodesWithContentDescription("Barre en haut").fetchSemanticsNodes().isNotEmpty() }
        compose.waitForIdle()
        traitAuStylet((0..10).map { i -> 520f + 30f * i to 70f - 3f * i })
        attendre("trait hors ligne enregistré") { annotations(t1.c, partie).size == 3 }
        photo("11-annotation-hors-ligne")
        toucherTag("terminer")
        // On quitte la partie : une synchro est tentée (annotations en attente), elle échoue sans bruit.
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        // Dit sur l'accueil et « Morceaux » seulement : la page d'une formation garde sa place pour les morceaux (§12.11).
        toucherTag("rubrique:accueil")
        attendre("NAS injoignable signalé") { texteVisible("NAS éteint ou hors de portée") }
        photo("12-bibliotheque-hors-ligne")
        toucherTag(rubriqueHarmonie)

        // Une autre partie, jamais ouverte : elle s'ouvre depuis le PDF de la tablette et se tourne.
        // (« The Washington Post » : sa partie de clarinette 1 a trois pages dans les données de démo.)
        val sousa = t1.c.depot.lignes().single { it.type == TypesObjet.OEUVRE && texte(it.donnees, "titre") == "The Washington Post" }.uuid
        allerDansLeRepertoire("oeuvre:$sousa")
        toucherTag("oeuvre:$sousa")
        attendre("autre partie ouverte hors ligne") { repere().matches(Regex(".*p\\. 1/\\d+.*")) }
        assertEquals("rendue hors ligne depuis le PDF de la tablette", 2, moteurPdf.fichiersRendus)
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        pedale(KeyEvent.KEYCODE_PAGE_DOWN)
        attendre("page 2 de l'autre partie") { repere().contains("p. 2/") && !existe("poignee-coupure") }
        photo("13-autre-partie-hors-ligne")
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }

        // Archivé hors ligne : il descend sous le séparateur, et part au NAS plus tard, pour Camille seulement.
        allerDansLeRepertoire("actions:$sousa")
        toucherTag("actions:$sousa")
        attendre("feuille du morceau") { existe("archiver:$sousa") }
        toucherTag("archiver:$sousa")
        attendre("archivage annoncé, avec « Annuler »") { existe("message-action") }
        allerDansLeRepertoire("morceau:$sousa")
        photo("13b-morceau-archive-hors-ligne")

        // Une setlist créée hors ligne, pour un concert dans trois semaines.
        val jourConcert = LocalDate.now().plusDays(19)
        toucherTexte("Setlists")
        attendre("setlists") { existe("ecran:Setlists") }
        toucherTexte("Nouvelle setlist")
        attendre("éditeur de setlist") { existe("champ-titre") }
        tag("champ-titre").performTextReplacement("Concert du Nouvel An")
        toucherTexte("Harmonie de démonstration")
        tag("champ-date").performTextReplacement(jourConcert.format(DateTimeFormatter.ofPattern("dd/MM/yyyy")))
        tag("champ-heure").performTextReplacement("16h")
        toucherTag("ajouter-morceau")
        attendre("panneau des morceaux") { existe("ajouter:$oeuvre") }
        toucher(tag("ajouter:$oeuvre"))
        attendre("morceau ajouté") { texteVisible("« Marche des Volontaires » ajouté") }
        toucherTag("fermer-panneau")
        photo("14-setlist-edition-hors-ligne")
        toucherTag("enregistrer")
        attendre("setlist enregistrée et affichée") { existe("ecran:Setlist") && existe("jouer") }
        photo("15-setlist-hors-ligne")
        val setlist = t1.c.depot.lignes().single { it.type == TypesObjet.SETLIST && texte(it.donnees, "titre") == "Concert du Nouvel An" }
        assertTrue(setlist.enAttente)
        assertEquals("aucune requête n'a atteint le NAS hors ligne", aboutiesAvant, t1.reseau.abouties.get())
        assertTrue("des synchros automatiques ont été tentées (et refusées)", t1.reseau.refusees.get() > 0)
        assertTrue(runBlocking { t1.orchestrateur.enAttente() }.file >= 5) // 3 annotations, 1 morceau archivé, 1 setlist
        assertEquals("hors ligne : aucune fenêtre", fenetresAvant, fenetres())
        assertEquals("hors ligne : aucun Toast", toastsAvant, ShadowToast.shownToastCount())
        assertEquals("hors ligne : aucun dialogue", dialoguesAvant, ShadowDialog.getShownDialogs().size)

        // =====================================================================================
        // 5. Retour du Wi-Fi : « Synchroniser maintenant ».
        // =====================================================================================
        t1.reseau.retablir()
        retour()
        attendre("setlists") { existe("ecran:Setlists") }
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        synchroniserMaintenant(t1, "synchro au retour du Wi-Fi")
        assertEquals(IssueSynchro.TERMINEE, t1.orchestrateur.dernier.value?.issue)
        assertEquals(0, runBlocking { t1.orchestrateur.enAttente() }.file)
        photo("16-etat-synchro")

        // =====================================================================================
        // 6. Côté NAS : tout est arrivé, au nom de Camille, avec l'historique.
        // =====================================================================================
        val appareil1 = runBlocking { t1.c.reglages.actuels().appareilUuid }!!
        val compterAnnotations =
            "from bibliotheque.models import Annotation; from collections import Counter; " +
                "q = Annotation.objects.filter(partie__uuid='$partie', utilisateur__username='camille', supprime=False); " +
                "c = Counter(q.values_list('type', flat=True)); print(q.count(), ' '.join(f'{k}={v}' for k, v in sorted(c.items())))"
        assertEquals("3 symbole=1 trait=2", lignePython(compterAnnotations))
        assertEquals(
            "camille Harmonie de démonstration The Washington Post False",
            lignePython("from bibliotheque.models import MorceauArchive; m = MorceauArchive.objects.get(); print(m.utilisateur.username, m.ensemble.nom, m.oeuvre.titre, m.supprime)"),
        )
        assertEquals(
            "Concert du Nouvel An $jourConcert 16:00:00 Harmonie de démonstration camille oeuvre:$oeuvre",
            lignePython(
                "from bibliotheque.models import Setlist; s = Setlist.objects.get(titre='Concert du Nouvel An'); " +
                    "print(s.titre, s.date, s.heure, s.ensemble.nom, s.proprietaire.username, " +
                    "' '.join(e['type'] + ':' + e.get('oeuvre', '') for e in s.elements))",
            ),
        )
        // Historique : la setlist créée par Camille depuis CETTE tablette (§6.4 : chaque écriture de
        // setlist par une tablette est tracée ; les annotations, trop nombreuses, ne le sont pas).
        assertEquals(
            "creer tablette camille",
            lignePython(
                "from bibliotheque.models import Setlist, Historique; s = Setlist.objects.get(titre='Concert du Nouvel An'); " +
                    "h = Historique.objects.get(objet_uuid=s.uuid, appareil__uuid='$appareil1'); " +
                    "print(h.action, h.via, h.utilisateur.username)",
            ),
        )
        // La synchro réussie est notée sur la fiche de la tablette (page « Tablettes » du site).
        assertEquals(
            "True 0",
            lignePython(
                "from synchro.models import Appareil; a = Appareil.objects.get(uuid='$appareil1'); " +
                    "print(a.derniere_synchro_reussie is not None, a.etat.get('en_attente'))",
            ),
        )

        // =====================================================================================
        // 7. Sauvegarde du NAS, puis restauration : rien n'est perdu sur la tablette, et le NAS
        //    récupère ce qu'il avait perdu.
        // =====================================================================================
        val sauvegardesAvant = serveur.sauvegardes()
        assertTrue(serveur.manage("sauvegarder_base").contains("Sauvegarde écrite"))
        val sauvegarde = (serveur.sauvegardes() - sauvegardesAvant.toSet()).single()

        // Après la sauvegarde, Camille ajoute un texte sur sa partie (depuis la setlist) et le lieu du concert.
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        toucherTexte("Setlists")
        toucherTag("setlist:${setlist.uuid}")
        toucherTag("jouer")
        attendre("lecture de la setlist") { repere().contains("p. 1/2") }
        montrerBarreLecture()
        toucherTexte("Annoter")
        attendre("barre d'annotations") { existe("barre-annotations") }
        toucherTag("outil-texte")
        tag("calque-entree").performTouchInput { click(Offset(width * 0.40f, height * 0.18f)) }
        attendre("formulaire du texte") { existe("champ-texte") }
        tag("champ-texte").performTextReplacement("Attention au tempo")
        toucherTag("valider-texte")
        attendre("texte enregistré") { annotations(t1.c, partie).any { texte(it.donnees, "type") == "texte" } }
        val texteApresSauvegarde = annotations(t1.c, partie).single { texte(it.donnees, "type") == "texte" }.uuid
        toucherTag("terminer")
        retour()
        attendre("setlist") { existe("ecran:Setlist") }
        toucherTag("modifier")
        attendre("éditeur") { existe("champ-lieu") }
        tag("champ-lieu").performTextReplacement("Salle des fêtes")
        toucherTag("enregistrer")
        attendre("lieu affiché") { existe("ecran:Setlist") && texteVisible("Salle des fêtes") }
        retour()
        attendre("setlists") { existe("ecran:Setlists") }
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        synchroniserMaintenant(t1, "synchro après la sauvegarde")
        assertEquals(IssueSynchro.TERMINEE, t1.orchestrateur.dernier.value?.issue)
        val lieu = "from bibliotheque.models import Setlist; print(repr(Setlist.objects.get(uuid='${setlist.uuid}').lieu))"
        val texteSurLeNas = "from bibliotheque.models import Annotation; print(Annotation.objects.filter(uuid='$texteApresSauvegarde').count())"
        assertEquals("'Salle des fêtes'", lignePython(lieu))
        assertEquals("1", lignePython(texteSurLeNas))
        val epoqueAvant = t1.c.depot.etat().epoque

        // Le NAS est arrêté et restauré avec la sauvegarde d'avant ces deux changements (comme dans le
        // Planificateur de tâches de DSM), puis il redémarre.
        val compteRendu = serveur.restaurer(sauvegarde)
        assertTrue(compteRendu, compteRendu.contains("RESTAURATION TERMINÉE"))
        assertEquals("le NAS a perdu le lieu", "''", lignePython(lieu))
        assertEquals("le NAS a perdu le texte", "0", lignePython(texteSurLeNas))
        // La tablette, elle, n'a rien perdu.
        assertEquals(4, annotations(t1.c, partie).size)
        assertEquals("Salle des fêtes", texte(t1.c.depot.ligne(setlist.uuid)!!.donnees, "lieu"))

        // À la synchro suivante, la tablette voit la nouvelle époque et rend au NAS ce qu'il a perdu.
        val pdfAvantRestauration = pdfPresents(t1.c)
        synchroniserMaintenant(t1, "synchro après la restauration du NAS")
        val apresRestauration = t1.orchestrateur.dernier.value!!
        assertEquals(apresRestauration.message, IssueSynchro.TERMINEE, apresRestauration.issue)
        photo("17-tablette-apres-restauration-du-nas")
        assertTrue("nouvelle époque", t1.c.depot.etat().epoque != epoqueAvant)
        assertEquals(lignePython("from bibliotheque.models import Reglage; print(Reglage.lire('epoque'))"), t1.c.depot.etat().epoque)
        assertEquals("le lieu est revenu sur le NAS", "'Salle des fêtes'", lignePython(lieu))
        assertEquals("le texte est revenu sur le NAS", "1", lignePython(texteSurLeNas))
        assertEquals("4 symbole=1 texte=1 trait=2", lignePython(compterAnnotations))
        assertEquals("rien n'est perdu sur la tablette", 4, annotations(t1.c, partie).size)
        assertEquals("Salle des fêtes", texte(t1.c.depot.ligne(setlist.uuid)!!.donnees, "lieu"))
        assertEquals(pdfAvantRestauration, pdfPresents(t1.c))
        assertEquals(0, runBlocking { t1.orchestrateur.enAttente() }.file)

        // =====================================================================================
        // 8. La liseuse de Camille (e-ink, portrait), reliée au même compte : tout arrive.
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
        assertEquals("annotations arrivées sur la liseuse (texte rendu après la restauration compris)", 4, annotations(t2.c, partie).size)
        val setlist2 = t2.c.depot.lignes().single { it.type == TypesObjet.SETLIST && texte(it.donnees, "titre") == "Concert du Nouvel An" }
        assertEquals(setlist.uuid, setlist2.uuid)
        assertEquals("Salle des fêtes", texte(setlist2.donnees, "lieu"))
        assertEquals("archivé aussi sur la liseuse", sousa, texte(t2.c.depot.lignes().single { it.type == TypesObjet.MORCEAU_ARCHIVE && !it.supprime }.donnees, "oeuvre"))
        attendre("accueil de la liseuse complet") { compose.onAllNodesWithTag("etat-setlist", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
        photo("18-liseuse-bibliotheque")

        // Liseuse : pas d'animation. Le même film qu'à l'étape 2 : au plus deux images différentes (le
        // nouvel écran, puis ses données complètes), là où le fondu de la tablette en donne une par trame.
        // (L'ancien écran peut rester composé une trame ou deux, sans être dessiné : seules les images
        // comptent ici, et on les regarde.)
        ouvrirPlus()
        toucherTexte("Suivante") // « Aide » est sur la seconde page
        attendre("la seconde page de Plus") { existe("rangee:AIDE") }
        val filmLiseuse = filmer("film-liseuse", "Bibliothèque", "Aide") { toucher(tag("rangee:AIDE")) }
        assertTrue("liseuse : changement d'écran sans fondu ni affichage par morceaux $filmLiseuse", filmLiseuse.changements.size in 1..2)
        attendre("aide") { existe("ecran:Aide") }
        retour()
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        toucherTexte("Précédente")

        // Pendant que la liseuse est rangée, Sacha fait le ménage sur le site : 16 œuvres à la
        // corbeille, puis « Vider la corbeille ». Il reste 20 parties sur 143 au NAS.
        val partiesAvant = parties(t2.c)
        assertEquals(143, partiesAvant)
        assertEquals(
            "20",
            lignePython(
                "from django.contrib.auth import get_user_model; from bibliotheque.models import Oeuvre, Partie; " +
                    "from bibliotheque import corbeille; sacha = get_user_model().objects.get(username='sacha'); " +
                    "[corbeille.mettre_a_la_corbeille(o, par=sacha, via='web') for o in Oeuvre.objects.exclude(uuid='$oeuvre')]; " +
                    "corbeille.vider_corbeille(par=sacha); print(Partie.objects.count())",
            ),
        )
        // La liseuse se synchronise : le NAS a beaucoup moins de partitions qu'elle. Garde-fou : rien
        // n'est retiré, et la question est posée dans l'écran d'état, sans fenêtre.
        val fenetresLiseuse = fenetres()
        synchroniserMaintenant(t2, "synchro de la liseuse après le ménage")
        assertTrue("garde-fou levé", t2.c.depot.etat().gardeFou)
        assertEquals("rien n'a été retiré", partiesAvant, parties(t2.c))
        attendre("bandeau du garde-fou en tête de l'écran d'état") { existe("garde-fou:bandeau") }
        assertEquals("le texte du garde-fou une seule fois", 1, compose.onAllNodesWithText(MoteurSynchro.TEXTE_GARDE_FOU).fetchSemanticsNodes().size)
        photo("19-liseuse-garde-fou")
        retour() // « Plus »
        retour() // l'accueil
        attendre("bibliothèque avec le bandeau") { existe("bandeau:etat") && texteVisible(MoteurSynchro.TEXTE_GARDE_FOU) }
        assertEquals("aucune fenêtre", fenetresLiseuse, fenetres())

        // La setlist, prête hors ligne ; sa lecture montre les annotations de Camille.
        toucherTexte("Setlists")
        toucherTag("setlist:${setlist.uuid}")
        attendre("setlist prête hors ligne") { existe("ecran:Setlist") && texteVisible("Prête hors ligne") }
        photo("20-liseuse-setlist")
        toucherTag("jouer")
        attendre("lecture de la setlist") { repere().contains("p. 1/2") }
        photo("21-liseuse-lecture-annotations")
        assertEquals(
            "le calque de la liseuse dessine les annotations de Camille",
            3, // page 1 : le trait, le symbole et le texte
            compose.onAllNodesWithTag("calque-annotations", useUnmergedTree = true).fetchSemanticsNodes().sumOf { n ->
                n.config.getOrNull(NombreAnnotations) ?: 0
            },
        )

        // Règle d'or 6 : sur scène, rien ne surprend. Aucun bandeau, Toast ni fenêtre, retour
        // intercepté, écran allumé, aucune synchro ; la sortie de scène (appui long) en lance une.
        val toasts = ShadowToast.shownToastCount()
        val dialogues = ShadowDialog.getShownDialogs().size
        montrerBarreLecture()
        toucherTexte("Scène")
        attendre("en scène") { t2.c.etatScene.enScene && existe("quitter-scene") }
        val requetesAvant = t2.reseau.abouties.get()
        t2.c.declencheursSynchro.demander() // ce que feraient le retour au premier plan ou la minuterie
        retour()
        attendre("phrase discrète au lieu du retour") { existe("indice-sortie") }
        photo("22-liseuse-scene")
        assertTrue("le lecteur reste ouvert", existe("ecran:Lecture") && t2.c.etatScene.enScene)
        assertTrue(
            "écran toujours allumé",
            activite().window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON != 0,
        )
        repeat(20) {
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(50))
            compose.waitForIdle()
        }
        assertEquals("aucune synchro en scène", requetesAvant, t2.reseau.abouties.get())
        assertFalse("pas de garde-fou en scène", texteVisible(MoteurSynchro.TEXTE_GARDE_FOU) || existe("garde-fou:bandeau") || existe("bandeau:etat"))
        assertEquals("aucune fenêtre en scène", fenetresLiseuse, fenetres())
        tag("quitter-scene").performTouchInput { longClick(durationMillis = 2_500) }
        attendre("sortie de scène") { !t2.c.etatScene.enScene }
        attendre("synchro après la sortie de scène") { t2.reseau.abouties.get() > requetesAvant }
        attendre("synchro terminée") { !t2.orchestrateur.occupee }
        assertEquals("aucun Toast", toasts, ShadowToast.shownToastCount())
        assertEquals("aucun dialogue", dialogues, ShadowDialog.getShownDialogs().size)
        assertTrue("le garde-fou attend toujours la réponse de Camille", t2.c.depot.etat().gardeFou)
        assertEquals(partiesAvant, parties(t2.c))

        // Hors scène, Camille lit le bandeau, « Voir », puis répond dans l'écran d'état.
        val pdfLiseuse = pdfPresents(t2.c)
        retour()
        attendre("setlist") { existe("ecran:Setlist") }
        retour()
        attendre("setlists") { existe("ecran:Setlists") }
        retour()
        attendre("bibliothèque avec le bandeau") { existe("bandeau:etat") && texteVisible(MoteurSynchro.TEXTE_GARDE_FOU) }
        toucherTexte("Voir")
        attendre("écran d'état") { existe("garde-fou:bandeau") }
        toucherTexte("Retirer quand même…")
        attendre("question dans l'écran") { existe("garde-fou:question") }
        photo("23-liseuse-garde-fou-question")
        toucherTag("garde-fou:retirer")
        attendre("retrait fait", 120_000) { existe("garde-fou:resultat") && !t2.orchestrateur.occupee }
        photo("24-liseuse-garde-fou-fait")
        assertFalse(t2.c.depot.etat().gardeFou)
        assertEquals("seules les parties encore au NAS restent", 20, parties(t2.c))
        assertEquals("annotations et setlist gardées", 4, annotations(t2.c, partie).size)
        assertTrue(t2.c.depot.ligne(setlist.uuid)?.supprime == false)
        assertEquals("les PDF retirés restent 7 jours sur la liseuse", pdfLiseuse, pdfPresents(t2.c))
        assertEquals("aucune fenêtre", fenetresLiseuse, fenetres())

        // =====================================================================================
        // 9. Règle d'or 5 : une révocation ne fait rien perdre ; un ré-appairage renvoie tout.
        // =====================================================================================
        lignePython(
            "from synchro.models import Appareil; from synchro import services; " +
                "a = Appareil.objects.get(uuid='$appareil1'); services.revoquer(a, par=a.utilisateur); print('ok')",
        )
        ouvrirAppli(t1, ProfilsCapture.TABLETTE.qualificatifs)
        attendre("bibliothèque") { existe("ecran:Bibliothèque") }
        val lignesAvant = t1.c.depot.lignes().size
        val fichiersAvant = pdfPresents(t1.c)
        val partiesTablette = parties(t1.c)
        // Une annotation écrite après la révocation (la tablette ne le sait pas encore).
        val apres = runBlocking {
            t1.c.ecritures.creerAnnotation(
                partie,
                1,
                "texte",
                buildJsonObject {
                    put("x", JsonPrimitive(0.1))
                    put("y", JsonPrimitive(0.1))
                    put("texte", JsonPrimitive("Respirer"))
                    put("taille", JsonPrimitive(0.025))
                    put("couleur", JsonPrimitive("#000000"))
                },
            )
        }
        ouvrirPlus()
        toucherTag("rangee:SYNCHRONISATION")
        attendre("pas de synchro en cours") { !t1.orchestrateur.occupee }
        toucherTag("etat:synchroniser")
        attendre("jeton refusé") { t1.orchestrateur.dernier.value?.issue == IssueSynchro.JETON_REFUSE }
        photo("25-tablette-revoquee")
        assertTrue("rien n'est effacé", t1.c.depot.lignes().size >= lignesAvant + 1)
        assertEquals(fichiersAvant, pdfPresents(t1.c))
        assertTrue(t1.c.depot.ligne(apres.uuid)!!.enAttente)
        assertEquals(5, annotations(t1.c, partie).size)

        // « Relier de nouveau au NAS » (écran d'état), avec un nouveau code : l'appli revient seule à
        // l'écran d'état et lance une synchro, qui envoie ce qui attendait. Le NAS a perdu 16 œuvres
        // depuis : la tablette ne les retire pas d'elle-même (garde-fou), elle pose la question.
        toucherTag("etat:relier")
        attendre("formulaire d'appairage") { existe("appairage:adresse") }
        tag("appairage:adresse").performTextReplacement("127.0.0.1:${serveur.port}")
        tag("appairage:code").performTextReplacement(CODES[2])
        toucherTexte("Relier la tablette")
        attendre("retour à l'écran d'état") { existe("etat:synchroniser") }
        attendre("synchro après ré-appairage", 120_000) {
            !t1.c.depot.ligne(apres.uuid)!!.enAttente && !t1.orchestrateur.occupee
        }
        photo("26-reliee-de-nouveau")
        assertEquals(
            "Respirer",
            lignePython("from bibliotheque.models import Annotation; print(Annotation.objects.get(uuid='${apres.uuid}').donnees['texte'])"),
        )
        assertEquals("5 symbole=1 texte=2 trait=2", lignePython(compterAnnotations))
        assertEquals(fichiersAvant, pdfPresents(t1.c))
        assertEquals("le ré-appairage ne retire rien", partiesTablette, parties(t1.c))
        assertTrue("garde-fou levé sur la tablette aussi", t1.c.depot.etat().gardeFou)
        assertEquals(5, annotations(t1.c, partie).size)
    }
}
