package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.HARMONIE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.modeles.TypesObjet
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.awt.image.BufferedImage
import java.io.File
import javax.imageio.ImageIO

/** Un navigateur qui note les écrans demandés (tests d'interaction). */
/**
 * Retire l'écran affiché AVANT de fermer la base d'essai : ses flux Room cessent d'être écoutés,
 * aucune nouvelle lecture ne part pendant la fermeture (« connection pool has been closed »).
 */
class MontageEssai {
    private var affiche by mutableStateOf(true)

    @Composable
    fun Contenu(contenu: @Composable () -> Unit) {
        if (affiche) contenu()
    }

    fun demonter(compose: ComposeContentTestRule) {
        affiche = false
        compose.waitForIdle()
    }
}

class NavigateurEnregistreur : Navigateur {
    val routes = mutableListOf<Any>()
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

/** Un faux service de synchro : NAS joignable ou pas, et les demandes « tout télécharger » reçues. */
class SynchroEssai(injoignable: Boolean = false, private val reponse: Boolean = true) : ServiceSynchroBibliotheque {
    override val nasInjoignable = MutableStateFlow(injoignable)
    val demandes = mutableListOf<String>()

    override fun toutTelecharger(setlist: String): Boolean {
        demandes += setlist
        return reponse
    }
}

/** Données d'essai en plus de DonneesEssai, pour les écrans de la bibliothèque. */
object EssaiBibliotheque {
    /**
     * Les miniatures des PDF d'essai (filesDir/miniatures/<sha256>.jpg), faites à partir des rendus
     * de référence de contrats/pdf/rendus, comme la synchro les télécharge.
     */
    fun miniatures(conteneur: Conteneur) {
        for ((nom, sha) in DonneesEssai.PDF) {
            val png = File(Contrats.dossier, "pdf/rendus/${nom.removeSuffix(".pdf")}-p0.png")
            val image = ImageIO.read(png) ?: continue
            val largeur = 120
            val hauteur = image.height * largeur / image.width
            val petite = BufferedImage(largeur, hauteur, BufferedImage.TYPE_INT_RGB)
            val g = petite.createGraphics()
            g.drawImage(image.getScaledInstance(largeur, hauteur, java.awt.Image.SCALE_SMOOTH), 0, 0, null)
            g.dispose()
            val fichier = conteneur.dossiers.miniature(sha)
            fichier.parentFile?.mkdirs()
            ImageIO.write(petite, "jpg", fichier)
        }
    }

    /** Une annotation de Camille pas envoyée au NAS depuis deux jours (bandeau de l'accueil). */
    fun annotationAncienne(conteneur: Conteneur) {
        conteneur.depot.ecrire(
            LigneLocale(
                type = TypesObjet.ANNOTATION, uuid = uuid("annotation:camille-ancienne"),
                donnees = buildJsonObject {
                    put("utilisateur", CAMILLE); put("partie", RADETZKY_CLARINETTE); put("page", 1); put("type", "texte")
                    put("donnees", buildJsonObject { put("x", 0.5); put("y", 0.5); put("texte", "Doux"); put("taille", 0.025); put("couleur", "#000000") })
                    put("cree_le_client", "2026-12-19T10:00:00Z")
                },
                versionLocale = 1, auteur = CAMILLE, modifieLe = "2026-12-19T10:00:00Z",
            ),
        )
    }

    val TITRES = listOf(
        "Adagio pour cordes" to "Samuel Barber", "Ave Maria" to "Franz Schubert", "Boléro" to "Maurice Ravel",
        "La Bamba" to "Traditionnel", "Bohemian Rhapsody" to "Freddie Mercury", "Can-can" to "Jacques Offenbach",
        "Le Carnaval des animaux" to "Camille Saint-Saëns", "Clair de lune" to "Claude Debussy", "Danse macabre" to "Camille Saint-Saëns",
        "España" to "Emmanuel Chabrier", "Fanfare pour l'homme ordinaire" to "Aaron Copland", "Fly Me to the Moon" to "Bart Howard",
        "Gabriel's Oboe" to "Ennio Morricone", "Hallelujah" to "Leonard Cohen", "Hymne à l'amour" to "Marguerite Monnot",
        "In the Mood" to "Joe Garland", "Jupiter" to "Gustav Holst", "La Javanaise" to "Serge Gainsbourg",
        "Libertango" to "Astor Piazzolla", "Lacrimosa" to "Wolfgang Amadeus Mozart", "Mambo n° 5" to "Pérez Prado",
        "Moon River" to "Henry Mancini", "Va, pensiero" to "Giuseppe Verdi", "Night Train" to "Jimmy Forrest",
        "Oblivion" to "Astor Piazzolla", "Orphée aux enfers" to "Jacques Offenbach", "Pavane" to "Gabriel Fauré",
        "Au matin" to "Edvard Grieg", "Pomp and Circumstance" to "Edward Elgar", "Rhapsody in Blue" to "George Gershwin",
        "Le Sacre du printemps" to "Igor Stravinsky", "Sing, Sing, Sing" to "Louis Prima", "Summertime" to "George Gershwin",
        "Take Five" to "Paul Desmond", "Le Lac des cygnes" to "Piotr Ilitch Tchaïkovski", "Toccata" to "Jean-Sébastien Bach",
        "Les Toréadors" to "Georges Bizet", "La Truite" to "Franz Schubert", "Une petite musique de nuit" to "Wolfgang Amadeus Mozart",
        "Valse n° 2" to "Dmitri Chostakovitch", "La Vie en rose" to "Louiguy", "Viva la vida" to "Coldplay",
        "West Side Story" to "Leonard Bernstein", "Yesterday" to "Paul McCartney", "Zorba le Grec" to "Mikis Theodorakis",
    )

    /**
     * Beaucoup d'œuvres au répertoire de l'harmonie (chacune avec une partie de clarinette sur la
     * tablette) et une longue setlist. Rend l'uuid de la setlist.
     */
    fun nombreuses(conteneur: Conteneur): String {
        val sha = DonneesEssai.PDF.getValue("partie-essai.pdf")
        val depot = conteneur.depot
        depot.transaction {
            TITRES.forEachIndexed { i, (titre, compositeur) ->
                val o = uuid("oeuvre:nombreuses:$i")
                val donneesOeuvre = buildJsonObject { put("titre", titre); put("compositeur", compositeur); put("arrangeur", "") }
                depot.ecrire(LigneLocale(TypesObjet.OEUVRE, o, donneesOeuvre, revisionBase = 1000L + i, donneesBase = donneesOeuvre))
                val rep = buildJsonObject { put("ensemble", HARMONIE); put("oeuvre", o); put("statut", "actuel") }
                depot.ecrire(LigneLocale(TypesObjet.REPERTOIRE, uuid("repertoire:nombreuses:$i"), rep, revisionBase = 2000L + i, donneesBase = rep))
                val partie = buildJsonObject {
                    put("oeuvre", o); put("type", "partie"); put("instrument", uuid("instrument:clarinette"))
                    put("transposition", "sib"); put("cle", "sol"); put("pupitre", "1"); put("tonalite", "")
                    put("libelle", "Clarinette en Si♭ 1"); put("ordre", 0); put("pages", JsonArray(emptyList())); put("ordre_lecture", JsonNull)
                    put("rognage_independant", false); put("remplacee_par", JsonNull); put("notes", "")
                    put("fichier", buildJsonObject { put("sha256", sha); put("taille", 1000); put("nb_pages", 3) })
                }
                depot.ecrire(LigneLocale(TypesObjet.PARTIE, uuid("partie:nombreuses:$i"), partie, revisionBase = 3000L + i, donneesBase = partie))
            }
        }
        var setlist = DonneesSetlist(titre = "Grand concert d'été", ensemble = HARMONIE, type = "concert", date = "2027-07-04", heure = "21:00", lieu = "Kiosque du parc")
        for (i in 0 until 36) {
            setlist = EditionSetlist0.ajouter(setlist, uuid("oeuvre:nombreuses:$i"), note = if (i % 5 == 1) "Solo de clarinette" else "")
            if (i == 17) setlist = setlist.copy(elements = setlist.elements + ElementSetlist("p1", "pause", texte = "Entracte"))
        }
        return runBlocking { conteneur.ecritures.creerSetlist(setlist).uuid }
    }
}

/** Petit utilitaire local (sans dépendre de l'éditeur) pour fabriquer une longue setlist. */
private object EditionSetlist0 {
    fun ajouter(d: DonneesSetlist, oeuvre: String, note: String): DonneesSetlist =
        d.copy(elements = d.elements + ElementSetlist("e${d.elements.size + 1}", "oeuvre", oeuvre = oeuvre, note = note, enchainer = d.elements.size % 7 == 3))
}
