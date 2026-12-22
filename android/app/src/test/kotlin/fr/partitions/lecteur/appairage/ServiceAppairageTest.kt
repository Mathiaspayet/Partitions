package fr.partitions.lecteur.appairage

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.synchro.FauxNas
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.appairage.PolitiqueAdresses
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import java.time.Instant

/**
 * L'appairage (§6.6, §12.11) : lien `partitions://appairer` qui pré-remplit, complétion de l'adresse
 * (« 192.168.1.10:8050 » → « http://192.168.1.10:8050 »), code faux, NAS éteint, adresse refusée,
 * deuxième adresse du lien, et le formulaire lui-même contre le faux NAS. Hors de la maison : le code à
 * distance par https, jamais en http, et ce que dit l'appli quand ça échoue.
 */
@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w1280dp-h800dp-land")
class ServiceAppairageTest {
    @get:Rule
    val compose = createComposeRule()

    private val essai = ConteneurEssai.creer()
    private val c get() = essai.conteneur
    private val nas = FauxNas(Instant.parse("2026-12-21T18:00:00Z"))
    private val service get() = c.declencheursSynchro.appairage

    /** Un lien déjà lu ; le vrai lecteur refuserait la boucle locale (127.0.0.1) du faux NAS. */
    private fun lien(vararg adresses: String, distant: String? = null) =
        Appairage.LectureLien.Valide("ABCD2345", distant, adresses.toList(), emptyList())

    /** Un NAS avec un accès extérieur, et le lien du QR code qu'il affiche. */
    private fun nasAvecAccesExterieur(): Appairage.LectureLien.Valide {
        nas.brancher(c)
        nas.codeDistant = DISTANT
        nas.codeAUsageUnique = true
        nas.adresseHttps = HTTPS
        return lien(HTTPS, nas.adresse(), distant = DISTANT)
    }

    /** Relie comme le fait le QR code scanné : l'adresse et le code du premier essai, et tout le lien. */
    private fun scanner(lien: Appairage.LectureLien.Valide): ServiceAppairage.Resultat = runBlocking {
        val premier = Appairage.essais(lien.code, lien.codeDistant, lien.adresses).first()
        service.appairer(premier.adresse, Appairage.afficherCode(premier.code), lien)
    }

    private fun saisir(adresse: String, code: String): ServiceAppairage.Resultat = runBlocking { service.appairer(adresse, code) }

    private fun echec(r: ServiceAppairage.Resultat): String = (r as? ServiceAppairage.Resultat.Echec)?.message ?: throw AssertionError("attendu un échec, reçu $r")

    private fun reussi(r: ServiceAppairage.Resultat) = assertTrue("$r", r is ServiceAppairage.Resultat.Reussi)

    /** Le constat qui compte (§6.6) : aucun code n'a pris le chemin de l'autre, même quand tout échoue. */
    private fun verifierLesChemins() {
        for ((adresse, code) in nas.codesEnvoyes) {
            assertEquals("code envoyé à $adresse", if (adresse.startsWith("https://")) DISTANT else "ABCD2345", code)
        }
        // Ce que le faux NAS a vraiment reçu en clair (sans passer par le proxy) ne contient jamais le code à distance.
        for (requete in nas.requetes.filter { it.headers["X-Real-IP"] == null }) {
            assertFalse("${requete.url}", requete.body?.utf8().orEmpty().contains(DISTANT))
        }
    }

    @After
    fun fermer() {
        nas.close()
        essai.fermer()
    }

    @Test
    fun `l adresse tapee sans http est completee`() {
        assertEquals("http://192.168.1.10:8050", PolitiqueAdresses.normaliser("192.168.1.10:8050"))
        assertEquals("http://192.168.1.10:8050", PolitiqueAdresses.normaliser("  http://192.168.1.10:8050/ "))
        assertEquals("https://partitions.exemple.fr", PolitiqueAdresses.normaliser("https://partitions.exemple.fr"))
    }

    @Test
    fun `un lien d appairage pre-remplit l adresse et le code`() {
        val lien = Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050", "https://partitions.exemple.fr"))
        val pre = service.lireLien(lien)!!
        assertEquals("http://192.168.1.10:8050", pre.adresse)
        assertEquals("ABCD-2345", pre.code)
        assertEquals(listOf("http://192.168.1.10:8050", "https://partitions.exemple.fr"), pre.lien!!.adresses)
        assertNull(pre.message)
        assertNull(service.lireLien(null))
    }

    @Test
    fun `un lien illisible ou sans adresse utilisable le dit`() {
        assertEquals(ServiceAppairage.TEXTE_LIEN_ILLISIBLE, service.lireLien("partitions://autre-chose")!!.message)
        val public = service.lireLien(Appairage.lienQr("ABCD2345", listOf("http://8.8.8.8:8050")))!!
        assertEquals(ServiceAppairage.TEXTE_LIEN_SANS_ADRESSE, public.message)
        assertEquals("ABCD-2345", public.code)
    }

    @Test
    fun `adresse refusee par la politique reelle, code mal forme`() {
        // Client réel (pas de faux NAS) : une adresse http publique est refusée avant tout envoi.
        val refus = runBlocking { service.appairer("8.8.8.8:8050", "ABCD-2345") }
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_ADRESSE_REFUSEE), refus)
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_CODE_MAL_FORME), runBlocking { service.appairer("192.168.1.10:8050", "AB") })
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_ADRESSE_MAL_FORMEE), runBlocking { service.appairer("", "ABCD-2345") })
        assertNull(c.coffre.jeton())
    }

    @Test
    fun `code faux, le message du catalogue, rien n est enregistre`() {
        nas.brancher(c)
        val r = runBlocking { service.appairer(nas.adresse(), "WXYZ-2345") }
        assertEquals(ServiceAppairage.Resultat.Echec("Ce code n'est pas le bon. Vérifiez le code affiché sur le site, puis saisissez-le de nouveau."), r)
        assertNull(c.coffre.jeton())
        assertNull(c.depot.etat().utilisateur)
    }

    @Test
    fun `NAS eteint, puis deuxieme adresse du lien`() {
        nas.brancher(c)
        val ferme = "127.0.0.1:1"
        assertEquals(ServiceAppairage.Resultat.Echec(ServiceAppairage.TEXTE_NAS_INJOIGNABLE), runBlocking { service.appairer(ferme, "ABCD-2345") })
        val r = runBlocking { service.appairer(ferme, "abcd 2345", lien(nas.adresse())) }
        assertTrue(r is ServiceAppairage.Resultat.Reussi)
        assertEquals(nas.jeton, c.coffre.jeton())
        assertEquals(nas.appareil, runBlocking { c.reglages.actuels().appareilUuid })
        assertEquals("Tablette de Camille", runBlocking { c.reglages.actuels().appareilNom })
    }

    // --- Le code de la maison : seulement en direct, à la maison (§6.6, constat SEC-01) ---

    @Test
    fun `les adresses http de la maison sont essayees avant https, meme si le QR met https en premier`() {
        nas.brancher(c)
        // Un NAS sans code à distance (version d'avant) : son adresse https passe par le proxy de DSM, qui refuse le code court.
        val r = runBlocking { service.appairer("https://127.0.0.1:1", "ABCD-2345", lien("https://127.0.0.1:1", nas.adresse())) }
        assertTrue(r is ServiceAppairage.Resultat.Reussi)
        assertEquals("Seule l'adresse locale a servi, essayée la première.", listOf(nas.adresse()), nas.essais)
    }

    @Test
    fun `refus hors de la maison, l adresse suivante est essayee`() {
        nas.brancher(c)
        FauxNas(Instant.parse("2026-12-21T18:00:00Z")).use { parLeProxy ->
            parLeProxy.horsMaison = true
            val r = runBlocking { service.appairer(parLeProxy.adresse(), "ABCD-2345", lien(nas.adresse())) }
            assertTrue("$r", r is ServiceAppairage.Resultat.Reussi)
            assertEquals(nas.jeton, c.coffre.jeton())
            assertEquals(listOf("/api/v1/appairage"), parLeProxy.requetes.map { it.url.encodedPath })
        }
    }

    @Test
    fun `seulement des refus hors de la maison ou des NAS muets, le message dit quelle adresse va avec quel code`() {
        nas.brancher(c)
        nas.horsMaison = true
        val attendu = "Ce code court ne marche qu'avec l'adresse locale du NAS, à la maison. À la maison, tapez l'adresse locale (192.168…) " +
            "avec ce code ; ailleurs, l'adresse en https:// avec le code long (16 caractères). Tout est affiché sur la page Tablettes du site."
        assertEquals(ServiceAppairage.Resultat.Echec(attendu), runBlocking { service.appairer(nas.adresse(), "ABCD-2345") })
        // Le refus « hors de la maison » l'emporte sur un NAS muet, avant ou après lui.
        assertEquals(ServiceAppairage.Resultat.Echec(attendu), runBlocking { service.appairer(nas.adresse(), "ABCD-2345", lien("http://127.0.0.1:1")) })
        assertEquals(ServiceAppairage.Resultat.Echec(attendu), runBlocking { service.appairer("127.0.0.1:1", "ABCD-2345", lien(nas.adresse())) })
        assertNull(c.coffre.jeton())
        assertNull(c.depot.etat().utilisateur)
    }

    @Test
    fun `de la reponse, seules les adresses https et celle qui a servi sont gardees`() {
        nas.brancher(c)
        nas.adressesAppairage = listOf("http://192.168.1.99:8050", "https://partitions.exemple.fr", nas.adresse(), "http://nas-piege.local:8050")
        val r = runBlocking { service.appairer(nas.adresse(), "ABCD-2345") }
        assertTrue(r is ServiceAppairage.Resultat.Reussi)
        assertEquals(listOf("https://partitions.exemple.fr", nas.adresse()), c.depot.etat().adresses)
    }

    // --- Hors de la maison : le code à distance, seulement en https (§6.6) ---

    @Test
    fun `un lien avec un code a distance pre-remplit l adresse https et le code long`() {
        val maisonDAbord = Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050", HTTPS), DISTANT)
        val pre = service.lireLien(maisonDAbord)!!
        assertEquals(HTTPS, pre.adresse)
        assertEquals("ABCD-EFGH-JKMN-PQRS", pre.code)
        assertNull(pre.message)
        // Un code et une adresse affichés vont toujours ensemble, même quand il manque un des deux.
        val sansHttps = service.lireLien(Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050"), DISTANT))!!
        assertEquals("http://192.168.1.10:8050" to "ABCD-2345", sansHttps.adresse to sansHttps.code)
        val sansCodeLong = service.lireLien(Appairage.lienQr("ABCD2345", listOf(HTTPS, "http://192.168.1.10:8050")))!!
        assertEquals("http://192.168.1.10:8050" to "ABCD-2345", sansCodeLong.adresse to sansCodeLong.code)
        val sansAdresse = service.lireLien(Appairage.lienQr("ABCD2345", emptyList(), DISTANT))!!
        assertEquals(ServiceAppairage.TEXTE_LIEN_SANS_ADRESSE, sansAdresse.message)
        assertEquals("ABCD-2345", sansAdresse.code)
    }

    @Test
    fun `hors de la maison, le QR code relie par https, sans envoyer le code court`() {
        val qr = nasAvecAccesExterieur()
        nas.maisonHorsDePortee = true
        reussi(scanner(qr))
        assertEquals(listOf(HTTPS to DISTANT), nas.codesEnvoyes)
        assertEquals(nas.jeton, c.coffre.jeton())
        assertEquals("celle qui vient de servir ; celle de la maison revient avec GET /moi", listOf(HTTPS), c.depot.etat().adresses)
    }

    @Test
    fun `a la maison derriere une box sans retour, le QR code finit par l adresse locale et le code court`() {
        val qr = nasAvecAccesExterieur()
        nas.internetCoupe = true
        reussi(scanner(qr))
        assertEquals(listOf(HTTPS to DISTANT, nas.adresse() to "ABCD2345"), nas.codesEnvoyes)
        assertEquals("les https du NAS et celle qui vient de servir", setOf(HTTPS, nas.adresse()), c.depot.etat().adresses.toSet())
        verifierLesChemins()
    }

    @Test
    fun `le code a distance ne part jamais en http, quel que soit l echec du https`() {
        val qr = nasAvecAccesExterieur()
        nas.maisonHorsDePortee = true
        val pannes: List<Pair<String, (Boolean) -> Unit>> = listOf(
            "Internet coupé" to { nas.internetCoupe = it },
            "proxy sans X-Forwarded-Proto" to { nas.proxyMuet = it },
            "appli du NAS arrêtée" to { nas.panneDuProxy = if (it) 502 else null },
            "trop d'essais venus d'Internet" to { nas.tropDEssaisDistants = it },
            "réponse perdue" to { nas.perdreReponseAppairage = it },
        )
        val lienEcritAutrement = lien(nas.adresse(), HTTPS, distant = DISTANT)
        for ((nom, regler) in pannes) {
            for (q in listOf(qr, lienEcritAutrement)) {
                nas.codesEnvoyes.clear()
                nas.codeUtilise = false
                regler(true)
                echec(scanner(q))
                regler(false)
                assertEquals("$nom : https d'abord, puis la maison", listOf(HTTPS to DISTANT, nas.adresse() to "ABCD2345"), nas.codesEnvoyes)
                verifierLesChemins()
                assertNull(nom, c.coffre.jeton())
            }
        }
        // Tapé à la main, avec l'adresse locale, avec ou sans https:// : rien ne part du tout.
        nas.maisonHorsDePortee = false
        nas.codesEnvoyes.clear()
        for (adresse in listOf(nas.adresse(), nas.adresse().removePrefix("http://"), "http://partitions.exemple.fr", "partitions.exemple.fr")) {
            assertEquals(adresse, ServiceAppairage.TEXTE_CODE_LONG_SANS_HTTPS, echec(saisir(adresse, "ABCD-EFGH-JKMN-PQRS")))
        }
        assertTrue("${nas.codesEnvoyes}", nas.codesEnvoyes.isEmpty())
    }

    @Test
    fun `chaque echec dit ce qui s est passe et quoi faire`() {
        val qr = nasAvecAccesExterieur()
        nas.maisonHorsDePortee = true
        nas.internetCoupe = true
        assertEquals(ServiceAppairage.TEXTE_NAS_INJOIGNABLE_PARTOUT, echec(scanner(qr)))
        assertEquals(ServiceAppairage.TEXTE_NAS_INJOIGNABLE_HTTPS, echec(saisir(HTTPS, DISTANT)))
        assertEquals(ServiceAppairage.TEXTE_NAS_INJOIGNABLE, echec(saisir(nas.adresse(), "ABCD-2345")))
        nas.internetCoupe = false

        nas.panneDuProxy = 502
        assertEquals(ServiceAppairage.textePasPartitions(502), echec(scanner(qr)))
        nas.panneDuProxy = null

        // Le message commence comme dans le guide d'installation (« En cas de souci »).
        nas.proxyMuet = true
        val muet = echec(scanner(qr))
        assertTrue(muet, muet.startsWith("Ce code long ne marche qu'avec l'adresse du NAS en https://."))
        assertTrue(muet, muet.endsWith(ServiceAppairage.ACTION_PROXY))
        nas.proxyMuet = false

        nas.tropDEssaisDistants = true
        assertEquals("Trop d'essais en peu de temps. Patientez quelques minutes avant de réessayer.", echec(scanner(qr)))
        // À la maison, ces essais ratés venus d'Internet n'empêchent rien.
        nas.maisonHorsDePortee = false
        reussi(scanner(qr))
    }

    @Test
    fun `NAS sans acces exterieur, l appli ne reclame pas un code que la page n affiche pas`() {
        nas.brancher(c)
        nas.maisonHorsDePortee = true
        val parLeQr = echec(scanner(lien(nas.adresse())))
        assertTrue(parLeQr, parLeQr.startsWith("Le NAS ne répond pas à cette adresse."))
        assertTrue(parLeQr, parLeQr.contains("Ce QR code ne marche qu'à la maison"))
        assertFalse(parLeQr, parLeQr.contains("16 caractères"))
        // Tapé à la main, l'appli ne sait pas si le NAS a une adresse en https : elle le dit.
        val aLaMain = echec(saisir(nas.adresse(), "ABCD-2345"))
        assertTrue(aLaMain, aLaMain.endsWith("le code long (16 caractères), si la page Tablettes du site les affiche."))
    }

    @Test
    fun `sur un Wi-Fi etranger, l appareil qui repond a l adresse de la maison ne trompe pas`() {
        nasAvecAccesExterieur()
        nas.internetCoupe = true
        mockwebserver3.MockWebServer().use { box ->
            box.start()
            val adresseBox = box.url("/").toString().trimEnd('/')
            box.enqueue(mockwebserver3.MockResponse.Builder().code(200).body("<html>Ma box</html>").build())
            val qr = lien(HTTPS, adresseBox, distant = DISTANT)
            assertEquals("la box n'est pas le NAS, qui reste injoignable", ServiceAppairage.TEXTE_NAS_INJOIGNABLE_PARTOUT, echec(scanner(qr)))
            assertFalse(box.takeRequest().body!!.utf8().contains(DISTANT))
            // Tapée à la main, cette adresse est la seule essayée : on dit que ce n'est pas Partitions.
            box.enqueue(mockwebserver3.MockResponse.Builder().code(404).body("<html>").build())
            assertEquals(ServiceAppairage.textePasPartitions(404), echec(saisir(adresseBox, "ABCD-2345")))
        }
        assertNull(c.coffre.jeton())
        verifierLesChemins()
    }

    @Test
    fun `a la main, chaque adresse va avec son code`() {
        nasAvecAccesExterieur()
        assertEquals(ServiceAppairage.TEXTE_CODE_COURT_EN_HTTPS, echec(saisir(HTTPS, "ABCD-2345")))
        assertEquals(ServiceAppairage.TEXTE_CODE_LONG_SANS_HTTPS, echec(saisir(nas.adresse(), DISTANT)))
        assertEquals(ServiceAppairage.TEXTE_CODE_MAL_FORME, echec(saisir(HTTPS, "ABCD-EFGH-JKMN")))
        assertEquals(ServiceAppairage.TEXTE_ADRESSE_MAL_FORMEE, echec(saisir("https://", DISTANT)))
        assertEquals("un mélange n'est jamais envoyé", emptyList<Any>(), nas.codesEnvoyes)
        reussi(saisir(" HTTPS://Partitions.exemple.fr/ ", "abcd efgh jkmn pqrs"))
        assertEquals(listOf(HTTPS to DISTANT), nas.codesEnvoyes)
        nas.codeUtilise = false
        reussi(saisir(nas.adresse(), "abcd2345"))
        verifierLesChemins()
    }

    @Test
    fun `apres un QR code, changer l adresse ou le code a la main garde chaque code sur son chemin`() {
        val qr = nasAvecAccesExterieur()
        // L'https ne répond pas : la personne met l'adresse de la maison sans toucher au code long.
        nas.internetCoupe = true
        reussi(runBlocking { service.appairer(nas.adresse().removePrefix("http://"), "ABCD-EFGH-JKMN-PQRS", lien(HTTPS, distant = DISTANT)) })
        verifierLesChemins()
        // Un nouveau code tapé à la main : l'autre code de l'ancien lien ne sert plus, et l'adresse https non plus.
        nas.codesEnvoyes.clear()
        nas.code = "WXYZ2345"
        nas.codeUtilise = false
        reussi(runBlocking { service.appairer(nas.adresse(), "WXYZ-2345", qr) })
        assertEquals(listOf(nas.adresse() to "WXYZ2345"), nas.codesEnvoyes)
        // Un lien sans accès extérieur, puis une adresse https tapée avec son code court : on dit quoi corriger.
        assertEquals(
            ServiceAppairage.TEXTE_CODE_COURT_EN_HTTPS,
            echec(runBlocking { service.appairer(HTTPS, "ABCD-2345", lien(nas.adresse())) }),
        )
    }

    @Test
    fun `une reponse perdue le dit, et ne fait rien perdre`() {
        val qr = nasAvecAccesExterieur()
        c.coffre.enregistrer("jeton-d-avant")
        val avant = c.depot.etat()
        for (maison in listOf(false, true)) {
            // Le NAS a accepté, la 4G se coupe avant sa réponse. À la maison, l'autre code vient de servir lui aussi.
            nas.maisonHorsDePortee = !maison
            nas.codeUtilise = false
            nas.perdreReponseAppairage = true
            assertEquals(ServiceAppairage.TEXTE_REPONSE_PERDUE, echec(scanner(qr)))
            assertTrue(nas.codeUtilise)
        }
        assertEquals("la liaison d'avant reste", "jeton-d-avant", c.coffre.jeton())
        assertEquals(avant, c.depot.etat())
        // Le même code, essayé de nouveau : le NAS dit d'en afficher un autre.
        nas.maisonHorsDePortee = true
        assertEquals("Ce code ne marche plus : il a déjà servi, ou il a plus de 10 minutes. Affichez un nouveau code sur la page Tablettes du site.", echec(scanner(qr)))
        // Avec un nouveau code, tout repart.
        nas.codeDistant = "ZZZZYYYYXXXXWWWW"
        nas.codeUtilise = false
        reussi(saisir(HTTPS, "ZZZZ-YYYY-XXXX-WWWW"))
        assertEquals(nas.jeton, c.coffre.jeton())
    }

    @Test
    fun `un code faux ou perime arrete les essais, l autre code du lien l est aussi`() {
        val qr = nasAvecAccesExterieur()
        nas.codeUtilise = true
        assertEquals("Ce code ne marche plus : il a déjà servi, ou il a plus de 10 minutes. Affichez un nouveau code sur la page Tablettes du site.", echec(scanner(qr)))
        assertEquals(listOf(HTTPS to DISTANT), nas.codesEnvoyes)
    }

    @Test
    fun `le formulaire pre-rempli hors de la maison relie par https`() {
        nasAvecAccesExterieur()
        nas.maisonHorsDePortee = true
        val lien = Appairage.lienQr("ABCD2345", listOf(HTTPS, "http://192.168.1.10:8050"), DISTANT)
        var reussi: ServiceAppairage.Resultat.Reussi? = null
        compose.setContent {
            ThemePartitions(c.reglagesActuels.value.profilEcran) {
                CompositionLocalProvider(LocalConteneur provides c) { ContenuAppairage(lien = lien, surReussite = { reussi = it }) }
            }
        }
        compose.onNodeWithTag("appairage:adresse").assert(hasText(HTTPS))
        compose.onNodeWithTag("appairage:code").assert(hasText("ABCD-EFGH-JKMN-PQRS"))
        compose.onNodeWithText("16 caractères", substring = true).assertIsDisplayed()
        // L'aide du code suit l'adresse tapée.
        compose.onNodeWithTag("appairage:adresse").performTextReplacement("192.168.1.10:8050")
        compose.onNodeWithText("8 caractères, comme ABCD-EFGH", substring = true).assertIsDisplayed()
        compose.onNodeWithTag("appairage:adresse").performTextReplacement(HTTPS)
        compose.onNodeWithText("Relier la tablette").performClick()
        compose.waitUntil(5_000) { reussi != null }
        assertEquals(listOf(HTTPS to DISTANT), nas.codesEnvoyes)
        compose.onNodeWithText("Tablette reliée", substring = true).assertIsDisplayed()
    }

    @Test
    fun `dans le formulaire vide, l adresse https tapee a la suite du http pre-rempli est comprise`() {
        nasAvecAccesExterieur()
        nas.maisonHorsDePortee = true
        var reussi: ServiceAppairage.Resultat.Reussi? = null
        compose.setContent {
            ThemePartitions(c.reglagesActuels.value.profilEcran) {
                CompositionLocalProvider(LocalConteneur provides c) { ContenuAppairage(lien = null, surReussite = { reussi = it }) }
            }
        }
        // Comme sur une liseuse sans caméra : toucher le champ, puis taper l'adresse affichée par la page, en entier.
        compose.onNodeWithTag("appairage:adresse").assert(hasText("http://"))
        compose.onNodeWithTag("appairage:adresse").performClick()
        for (lettre in HTTPS) compose.onNodeWithTag("appairage:adresse").performTextInput(lettre.toString())
        compose.onNodeWithTag("appairage:adresse").assert(hasText(HTTPS))
        compose.onNodeWithText("16 caractères", substring = true).assertIsDisplayed()
        compose.onNodeWithTag("appairage:code").performTextInput("ABCD-EFGH-JKMN-PQRS")
        compose.onNodeWithText("Relier la tablette").performClick()
        compose.waitUntil(5_000) { reussi != null }
        assertEquals(listOf(HTTPS to DISTANT), nas.codesEnvoyes)
    }

    @Test
    fun `une adresse illisible donne un exemple pour la maison et un pour ailleurs`() {
        val message = echec(saisir("https:/partitions exemple", DISTANT))
        assertTrue(message, message.startsWith("Cette adresse n'est pas lisible."))
        assertTrue(message, message.contains("192.168.1.10:8050"))
        assertTrue(message, message.contains(HTTPS))
    }

    @Test
    fun `le formulaire pre-rempli par le lien relie la tablette`() {
        nas.brancher(c)
        val lien = Appairage.lienQr("ABCD2345", listOf("http://192.168.1.10:8050"))
        var reussi: ServiceAppairage.Resultat.Reussi? = null
        compose.setContent {
            ThemePartitions(c.reglagesActuels.value.profilEcran) {
                CompositionLocalProvider(LocalConteneur provides c) { ContenuAppairage(lien = lien, surReussite = { reussi = it }) }
            }
        }
        compose.onNodeWithTag("appairage:adresse").assert(hasText("http://192.168.1.10:8050"))
        compose.onNodeWithTag("appairage:code").assert(hasText("ABCD-2345"))
        // L'adresse du faux NAS, tapée sans « http:// ».
        compose.onNodeWithTag("appairage:adresse").performTextReplacement(nas.adresse().removePrefix("http://"))
        compose.onNodeWithText("Relier la tablette").performClick()
        compose.waitUntil(5_000) { reussi != null }
        assertEquals("Camille", reussi!!.nomAffiche)
        compose.onNodeWithText("Tablette reliée", substring = true).assertIsDisplayed()
    }

    private companion object {
        const val HTTPS = "https://partitions.exemple.fr"
        const val DISTANT = "ABCDEFGHJKMNPQRS"
    }
}
