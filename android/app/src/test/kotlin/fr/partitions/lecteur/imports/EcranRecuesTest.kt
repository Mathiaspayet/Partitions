package fr.partitions.lecteur.imports

import android.net.Uri
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.PartageRecu
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.RECUE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.nio.file.Files

/** Un navigateur qui note où l'on va. */
class NavigateurNote : Navigateur {
    val routes = ArrayList<Any>()
    var retours = 0
    override fun aller(route: Any) {
        routes += route
    }

    override fun retour() {
        retours++
    }

    override fun remplacerTout(route: Any) {
        routes += route
    }
}

/** L'écran « Partitions reçues » sur la tablette classique et sur la liseuse : captures et parcours. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class EcranRecuesTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil)
    private val conteneur get() = essai.conteneur
    private val navigateur = NavigateurNote()
    private val temporaire: File = Files.createTempDirectory("ecran-recues").toFile()

    /** Faux : l'écran est retiré (ses lectures de la base s'arrêtent avant qu'on la ferme). */
    private var visible by mutableStateOf(true)

    @After
    fun fermer() {
        visible = false
        capture.compose.waitForIdle()
        essai.fermer()
        temporaire.deleteRecursively()
    }

    /** Attend qu'un texte apparaisse (les lectures de Room arrivent d'un autre fil). */
    private fun attendre(texte: String) =
        capture.compose.waitUntil(5_000) { capture.compose.onAllNodesWithText(texte).fetchSemanticsNodes().isNotEmpty() }

    private fun ressource(nom: String): File {
        val f = File(temporaire, nom)
        javaClass.getResourceAsStream("/recues/$nom")!!.use { entree -> f.outputStream().use { entree.copyTo(it) } }
        return f
    }

    private fun afficher(scanner: Boolean = true) = capture.afficher {
        if (visible) CompositionLocalProvider(LocalConteneur provides conteneur) { EcranRecues(navigateur, scannerDisponible = scanner) }
    }

    /** Des reçues dans tous les états, en plus de celle des données d'essai. */
    private fun remplir() {
        DonneesEssai.remplir(conteneur)
        val modele = conteneur.base.envois().parUuid(RECUE)!!
        fun ajouter(cle: String, nom: String, creeLe: String, bloc: (EnvoiImport) -> EnvoiImport) =
            conteneur.base.envois().ecrire(bloc(modele.copy(uuid = uuid("import:$cle"), uuidPartie = uuid("partie:recue:$cle"), nom = nom, sha256 = cle, creeLe = creeLe)))
        ajouter("africa", "Africa - clavier.pdf", "2026-12-19T10:05:00Z") {
            it.copy(etat = EtatsEnvoi.ENVOYEE, etatNas = EtatsImportNas.A_VERIFIER, envoyeLe = "2026-12-19T10:30:00Z", nbPages = 4, taille = 2_400_000)
        }
        ajouter("ode", "Ode à la joie.pdf", "2026-12-18T09:00:00Z") {
            it.copy(
                etat = EtatsEnvoi.A_REVOIR, etatNas = EtatsImportNas.ECARTE, envoyeLe = "2026-12-18T09:10:00Z",
                doublonParties = "[\"$RADETZKY_CLARINETTE\"]",
                message = "Déjà dans la bibliothèque : le NAS avait déjà cette partition. Vos annotations sur cette copie restent sur la tablette tant que vous ne la supprimez pas.",
            )
        }
        ajouter("protege", "Méthode protégée.pdf", "2025-11-02T16:40:00Z") { it.copy(nbPages = 0, taille = 830_000) }
    }

    @Test
    fun `liste des recues, avec un partage qui arrive`() {
        remplir()
        // Une photo partagée depuis une autre appli pendant que l'écran s'ouvre.
        conteneur.partages.deposer(PartageRecu(listOf(Uri.fromFile(ressource("photo-exif6.jpg"))), "image/jpeg"))
        afficher()
        attendre("photo-exif6")
        attendre("Valse en la mineur")
        assertTrue("le partage est pris", conteneur.partages.enAttente.value.isEmpty())
        val photo = conteneur.base.envois().tous().single { it.nom == "photo-exif6.jpg" }
        assertEquals(EtatsEnvoi.A_ENVOYER, photo.etat)
        capture.compose.onNodeWithText("Partition reçue : « photo-exif6 ». Elle se lit tout de suite et partira au NAS à la prochaine synchronisation.").assertIsDisplayed()
        capture.photographier("recues-liste")
        // La plus récente est en haut ; « Lire » ouvre le lecteur sur la reçue.
        capture.compose.onAllNodesWithText("Lire").onFirst().performClick()
        assertEquals(RouteLecture(recue = photo.uuid), navigateur.routes.last())
        if (profil == ProfilsCapture.TABLETTE) {
            // Le doublon mène à l'œuvre déjà dans la bibliothèque ; le PDF protégé ne s'ouvre pas.
            val liste = capture.compose.onNode(hasScrollToIndexAction())
            liste.performScrollToNode(hasText("Voir dans la bibliothèque"))
            capture.compose.onNodeWithText("Voir dans la bibliothèque").performClick()
            assertEquals(RouteOeuvre(RADETZKY), navigateur.routes.last())
            liste.performScrollToNode(hasText("Ce PDF ne s'ouvre pas sur la tablette (protégé ou abîmé) ; il partira quand même au NAS."))
            capture.compose.onAllNodesWithText("Lire").onLast().assertIsNotEnabled()
        } else {
            // Sur la liseuse, la liste se tourne par pages.
            capture.compose.onNodeWithText("Page 1 sur 2").assertIsDisplayed()
            capture.compose.onNodeWithText("Suivante").performClick()
            capture.compose.onNodeWithText("Méthode protégée").assertIsDisplayed()
            capture.compose.onAllNodesWithText("Lire").onLast().assertIsNotEnabled()
        }
    }

    @Test
    fun `supprimer demande confirmation avec le nombre d'annotations`() {
        DonneesEssai.remplir(conteneur)
        runBlocking {
            conteneur.ecritures.creerAnnotation(uuid("partie:recue:valse"), 0, "texte", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Rubato") })
        }
        afficher()
        attendre("Supprimer")
        capture.compose.onNodeWithText("Supprimer").performClick()
        capture.compose.onNodeWithText("Supprimer « Valse en la mineur » ?").assertIsDisplayed()
        capture.photographier("recues-supprimer")
        capture.compose.onNodeWithText("Supprimer avec les annotations").performClick()
        attendre("Aucune partition reçue pour l'instant")
        assertEquals(EtatsEnvoi.SUPPRIMEE, conteneur.base.envois().parUuid(RECUE)!!.etat)
        capture.compose.onNodeWithText("« Valse en la mineur » a été supprimée avec ses annotations.").assertIsDisplayed()
        capture.compose.onNodeWithText("Aucune partition reçue pour l'instant").assertIsDisplayed()
    }

    @Test
    fun `ajouter a une setlist`() {
        DonneesEssai.remplir(conteneur)
        afficher()
        attendre("Ajouter à une setlist")
        capture.compose.onNodeWithText("Ajouter à une setlist").performClick()
        capture.compose.onNodeWithText("Ajouter « Valse en la mineur » à une setlist").assertIsDisplayed()
        attendre("Fête de la musique")
        capture.photographier("recues-setlist")
        capture.compose.onNodeWithText("Fête de la musique").performClick()
        attendre("« Valse en la mineur » a été ajoutée à la setlist « Fête de la musique ».")
        capture.compose.onNodeWithText("« Valse en la mineur » a été ajoutée à la setlist « Fête de la musique ».").assertIsDisplayed()
        val setlist = runBlocking { conteneur.bibliotheque.setlist(uuid("setlist:fete-musique")).first() }!!
        assertEquals(RECUE, setlist.elements.last().import)
    }

    @Test
    fun `aucune recue, et un fichier refuse`() {
        conteneur.partages.deposer(PartageRecu(listOf(Uri.fromFile(ressource("anime.gif"))), "image/gif"))
        afficher(scanner = false)
        attendre("Aucune partition reçue pour l'instant")
        capture.compose.onNodeWithText("« anime.gif » n'a pas été ajouté : seuls les PDF et les photos (JPEG, PNG, HEIC) sont acceptés.").assertIsDisplayed()
        assertTrue("pas de bouton Scanner sans Google Play", capture.compose.onAllNodesWithText("Scanner").fetchSemanticsNodes().isEmpty())
        capture.photographier("recues-vide")
        capture.compose.onNodeWithTag("ecran:Partitions reçues").assertExists()
    }
}
