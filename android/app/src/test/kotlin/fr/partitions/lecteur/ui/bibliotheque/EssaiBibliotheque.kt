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
import fr.partitions.noyau.regles.Identifiants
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
     * Les miniatures des PDF d'essai (filesDir/miniatures/<sha256>-titre.jpg), faites à partir des rendus de référence
     * de contrats/pdf/rendus : 560 × 728, le haut de la page, blanc dessous si elle est trop courte, comme sur le NAS.
     */
    fun miniatures(conteneur: Conteneur) {
        for ((nom, sha) in DonneesEssai.PDF) {
            val png = File(Contrats.dossier, "pdf/rendus/${nom.removeSuffix(".pdf")}-p0.png")
            val image = ImageIO.read(png) ?: continue
            val largeur = 560
            val hauteur = image.height * largeur / image.width
            val petite = BufferedImage(largeur, 728, BufferedImage.TYPE_INT_RGB)
            val g = petite.createGraphics()
            g.color = java.awt.Color.WHITE
            g.fillRect(0, 0, largeur, 728)
            g.drawImage(image.getScaledInstance(largeur, hauteur, java.awt.Image.SCALE_SMOOTH), 0, 0, null)
            g.dispose()
            val fichier = conteneur.dossiers.miniatureTitre(sha)
            fichier.parentFile?.mkdirs()
            ImageIO.write(petite, "jpg", fichier)
        }
    }

    /** « Harmonie d'essai » : Camille y joue du saxophone alto 1 ; toute la famille des saxophones est au pupitre. */
    val HARMONIE_SAX = uuid("ensemble:harmonie-sax")

    fun oeuvreSax(cle: String) = uuid("oeuvre:sax:$cle")

    fun partieSax(oeuvre: String, partie: String) = uuid("partie:sax:$oeuvre:$partie")

    /** Une partie d'essai : instrument, pupitre, et si son PDF est sur la tablette. */
    private class PartieSax(val cle: String, val instrument: String?, val pupitre: String = "", val type: String = "partie", val presente: Boolean = true)

    /**
     * Une harmonie où Camille joue du saxophone alto, avec les familles d'instruments comme sur le vrai NAS :
     * six morceaux en cours (dont un sans sa partie et un pas encore téléchargé) et trois qu'elle a archivés.
     */
    fun saxophones(conteneur: Conteneur) {
        val depot = conteneur.depot
        val sha = DonneesEssai.PDF.getValue("partie-essai.pdf")
        var revision = 5000L
        fun ecrire(type: String, uuid: String, auteur: String? = null, bloc: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit) {
            val donnees = buildJsonObject(bloc)
            depot.ecrire(LigneLocale(type, uuid, donnees, revisionBase = ++revision, donneesBase = donnees, auteur = auteur))
        }
        val complete = listOf(
            PartieSax("clarinette-1", "clarinette", "1"), PartieSax("clarinette-2", "clarinette", "2"), PartieSax("clarinette-3", "clarinette", "3"),
            PartieSax("alto-1", "saxophone-alto", "1"), PartieSax("alto-2", "saxophone-alto", "2"),
            PartieSax("tenor-1", "saxophone-tenor", "1"), PartieSax("tenor-2", "saxophone-tenor", "2"),
            PartieSax("baryton", "saxophone-baryton"), PartieSax("soprano", "saxophone-soprano"),
            PartieSax("trompette-1", "trompette", "1"), PartieSax("trompette-2", "trompette", "2"), PartieSax("trompette-3", "trompette", "3"),
            PartieSax("conducteur", null, type = "conducteur"),
        )
        fun sans(vararg cles: String) = complete.filter { it.cle !in cles }
        val morceaux = listOf(
            Triple("bolero", "Boléro" to "Maurice Ravel", complete),
            Triple("carmen", "Carmen" to "Georges Bizet", sans("tenor-2", "soprano").map { if (it.cle == "tenor-1") PartieSax("tenor-1", it.instrument, "1", presente = false) else it }),
            Triple("danse-macabre", "Danse macabre" to "Camille Saint-Saëns", sans("alto-1", "alto-2", "tenor-1", "tenor-2", "baryton", "soprano")),
            Triple("espana", "España" to "Emmanuel Chabrier", complete.map { PartieSax(it.cle, it.instrument, it.pupitre, it.type, presente = false) }),
            Triple("gayaneh", "Danse du sabre, extrait du ballet « Gayaneh »" to "Aram Khatchatourian", sans("soprano")),
            Triple("jupiter", "Jupiter" to "Gustav Holst", sans("soprano", "tenor-2")),
            Triple("ode", "Ode à la joie" to "Ludwig van Beethoven", sans("soprano")),
            Triple("moldau", "La Moldau" to "Bedřich Smetana", sans("soprano", "baryton")),
            Triple("sylvia", "Sylvia, cortège de Bacchus" to "Léo Delibes", sans("tenor-2")),
        )
        depot.transaction {
            for ((ordre, instrument) in listOf(
                listOf("clarinette", "Clarinette", "sib", "Clarinettes"), listOf("saxophone-soprano", "Saxophone soprano", "sib", "Saxophones"),
                listOf("saxophone-alto", "Saxophone alto", "mib", "Saxophones"), listOf("saxophone-tenor", "Saxophone ténor", "sib", "Saxophones"),
                listOf("saxophone-baryton", "Saxophone baryton", "mib", "Saxophones"), listOf("trompette", "Trompette", "sib", "Trompettes"),
            ).withIndex()) {
                val (cle, nom, transposition, groupe) = instrument
                ecrire(TypesObjet.INSTRUMENT, uuid("instrument:$cle")) {
                    put("nom", nom); put("famille", "bois"); put("groupe", groupe); put("transposition_defaut", transposition)
                    put("cle_defaut", "sol"); put("ordre", (ordre + 1) * 10); put("actif", true)
                }
            }
            ecrire(TypesObjet.ENSEMBLE, HARMONIE_SAX) { put("nom", "Harmonie d'essai"); put("type", "harmonie"); put("couleur", "#1F3A5F"); put("archive", false) }
            ecrire(TypesObjet.PUPITRE, uuid("pupitre:camille-harmonie-sax")) {
                put("ensemble", HARMONIE_SAX); put("utilisateur", CAMILLE); put("instrument", uuid("instrument:saxophone-alto"))
                put("transposition", "mib"); put("cle", "sol"); put("pupitre", "1"); put("principal", true)
            }
            for ((cle, fiche, parties) in morceaux) {
                val o = oeuvreSax(cle)
                ecrire(TypesObjet.OEUVRE, o) { put("titre", fiche.first); put("compositeur", fiche.second); put("arrangeur", "") }
                ecrire(TypesObjet.REPERTOIRE, uuid("repertoire:sax:$cle")) { put("ensemble", HARMONIE_SAX); put("oeuvre", o); put("statut", "actuel") }
                parties.forEachIndexed { i, p ->
                    ecrire(TypesObjet.PARTIE, partieSax(cle, p.cle)) {
                        put("oeuvre", o); put("type", p.type); put("instrument", p.instrument?.let { uuid("instrument:$it") })
                        put("transposition", when (p.instrument) { null -> ""; "saxophone-alto", "saxophone-baryton" -> "mib"; else -> "sib" })
                        put("cle", "sol"); put("pupitre", p.pupitre); put("tonalite", ""); put("libelle", ""); put("ordre", i)
                        put("pages", JsonArray(emptyList())); put("ordre_lecture", JsonNull); put("rognage_independant", false)
                        put("remplacee_par", JsonNull); put("notes", "")
                        put("fichier", buildJsonObject { put("sha256", if (p.presente) sha else "0".repeat(64)); put("taille", 1000); put("nb_pages", 3) })
                    }
                }
            }
            for (cle in listOf("ode", "moldau", "sylvia")) {
                ecrire(TypesObjet.MORCEAU_ARCHIVE, Identifiants.morceauArchive(CAMILLE, HARMONIE_SAX, oeuvreSax(cle)), CAMILLE) {
                    put("utilisateur", CAMILLE); put("ensemble", HARMONIE_SAX); put("oeuvre", oeuvreSax(cle))
                }
            }
            val favori = oeuvreSax("carmen")
            ecrire(TypesObjet.FAVORI, Identifiants.favori(CAMILLE, favori), CAMILLE) { put("utilisateur", CAMILLE); put("oeuvre", favori) }
        }
    }

    /** « Fanfare d'essai » : chaque morceau n'y a qu'une partie, la clarinette de Camille. */
    val FANFARE = uuid("ensemble:fanfare")

    fun oeuvreFanfare(n: Int) = uuid("oeuvre:fanfare:$n")

    fun partieFanfare(n: Int) = uuid("partie:fanfare:$n")

    /**
     * Une formation où il n'y a rien à choisir : [nombre] morceaux d'une seule partie, dont les [archives] derniers
     * archivés. Le deuxième est un favori ; le troisième n'est pas encore sur l'appareil ; Camille ne joue pas le quatrième.
     */
    fun fanfare(conteneur: Conteneur, nombre: Int = 38, archives: Int = 4) {
        val depot = conteneur.depot
        val sha = DonneesEssai.PDF.getValue("partie-essai.pdf")
        var revision = 8000L
        fun ecrire(type: String, uuid: String, auteur: String? = null, bloc: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit) {
            val donnees = buildJsonObject(bloc)
            depot.ecrire(LigneLocale(type, uuid, donnees, revisionBase = ++revision, donneesBase = donnees, auteur = auteur))
        }
        depot.transaction {
            ecrire(TypesObjet.ENSEMBLE, FANFARE) { put("nom", "La Fanfare d'essai"); put("type", "harmonie"); put("couleur", "#17676B"); put("archive", false) }
            ecrire(TypesObjet.PUPITRE, uuid("pupitre:camille-fanfare")) {
                put("ensemble", FANFARE); put("utilisateur", CAMILLE); put("instrument", uuid("instrument:clarinette"))
                put("transposition", "sib"); put("cle", "sol"); put("pupitre", ""); put("principal", true)
            }
            for (i in 0 until nombre) {
                val (titre, compositeur) = TITRES[i]
                val o = oeuvreFanfare(i)
                ecrire(TypesObjet.OEUVRE, o) { put("titre", titre); put("compositeur", if (i == 5) "" else compositeur); put("arrangeur", "") }
                ecrire(TypesObjet.REPERTOIRE, uuid("repertoire:fanfare:$i")) { put("ensemble", FANFARE); put("oeuvre", o); put("statut", "actuel") }
                ecrire(TypesObjet.PARTIE, partieFanfare(i)) {
                    put("oeuvre", o); put("type", "partie"); put("instrument", uuid("instrument:clarinette"))
                    put("transposition", "sib"); put("cle", "sol"); put("pupitre", ""); put("tonalite", ""); put("libelle", "Clarinette"); put("ordre", 0)
                    put("pages", JsonArray(emptyList())); put("ordre_lecture", JsonNull); put("rognage_independant", false)
                    put("remplacee_par", JsonNull); put("notes", "")
                    put("fichier", buildJsonObject { put("sha256", if (i == 2) "0".repeat(64) else sha); put("taille", 1000); put("nb_pages", 3) })
                }
                if (i >= nombre - archives) {
                    ecrire(TypesObjet.MORCEAU_ARCHIVE, Identifiants.morceauArchive(CAMILLE, FANFARE, o), CAMILLE) { put("utilisateur", CAMILLE); put("ensemble", FANFARE); put("oeuvre", o) }
                }
            }
            ecrire(TypesObjet.FAVORI, Identifiants.favori(CAMILLE, oeuvreFanfare(1)), CAMILLE) { put("utilisateur", CAMILLE); put("oeuvre", oeuvreFanfare(1)) }
        }
        runBlocking { conteneur.ecritures.choisirPartie(oeuvreFanfare(3), FANFARE, null) }
    }

    /** Dix-huit morceaux de plus dans la formation de [saxophones], dont les six derniers archivés : plusieurs pages de chaque. */
    fun longRepertoire(conteneur: Conteneur) {
        nombreuses(conteneur)
        conteneur.depot.transaction {
            for (i in 0 until 18) {
                val o = uuid("oeuvre:nombreuses:$i")
                val rep = buildJsonObject { put("ensemble", HARMONIE_SAX); put("oeuvre", o); put("statut", "actuel") }
                conteneur.depot.ecrire(LigneLocale(TypesObjet.REPERTOIRE, uuid("repertoire:sax-long:$i"), rep, revisionBase = 7000L + i, donneesBase = rep))
                if (i < 12) continue
                val archive = buildJsonObject { put("utilisateur", CAMILLE); put("ensemble", HARMONIE_SAX); put("oeuvre", o) }
                conteneur.depot.ecrire(
                    LigneLocale(TypesObjet.MORCEAU_ARCHIVE, Identifiants.morceauArchive(CAMILLE, HARMONIE_SAX, o), archive, revisionBase = 7100L + i, donneesBase = archive, auteur = CAMILLE),
                )
            }
        }
    }

    /** Met aussi un morceau de [saxophones] au répertoire du big band, où il est en cours. */
    fun auBigBand(conteneur: Conteneur, cle: String) {
        val rep = buildJsonObject { put("ensemble", DonneesEssai.BIG_BAND); put("oeuvre", oeuvreSax(cle)); put("statut", "actuel") }
        conteneur.depot.ecrire(LigneLocale(TypesObjet.REPERTOIRE, uuid("repertoire:big-band:$cle"), rep, revisionBase = 6000L, donneesBase = rep))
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
