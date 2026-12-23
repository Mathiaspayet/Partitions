package fr.partitions.lecteur.essai

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.donnees.OuverturePartie
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.regles.Identifiants
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.LigneLocale
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.add
import kotlinx.serialization.json.put
import java.io.File
import java.time.LocalDate
import java.util.UUID

/**
 * Des données réalistes pour les tests et les captures de tous les modules, comme après une vraie
 * synchronisation (mêmes comptes et formations que les données de démonstration du serveur) :
 * - 2 comptes : Camille (la tablette) et Sacha ;
 * - 3 formations : « Harmonie de démonstration », « Big band du jeudi », « Groupe pop » ;
 * - 12 œuvres du domaine public, avec leurs parties ; les PDF sont ceux de contrats/pdf (copiés et
 *   vérifiés sur la « tablette »), sauf une partie pas encore téléchargée ;
 * - 4 setlists, dont le « Concert de Noël » daté d'AUJOURD'HUI (`aujourdHui`) ;
 * - des annotations des deux comptes (une pas encore envoyée), des favoris, une position de lecture,
 *   un choix « tacet », une partition reçue pas encore rangée.
 *
 * Les uuid sont stables (calculés à partir d'un nom) : `DonneesEssai.uuid("oeuvre:radetzky")`.
 */
object DonneesEssai {
    fun uuid(nom: String): String = UUID.nameUUIDFromBytes("partitions-essai:$nom".toByteArray()).toString()

    val CAMILLE = uuid("utilisateur:camille")
    val SACHA = uuid("utilisateur:sacha")
    val HARMONIE = uuid("ensemble:harmonie")
    val BIG_BAND = uuid("ensemble:big-band")
    val GROUPE_POP = uuid("ensemble:groupe-pop")
    val RADETZKY = uuid("oeuvre:radetzky")
    val CANON = uuid("oeuvre:canon")

    /** La partie de clarinette de la Marche de Radetzky (ma partie, annotée, déjà lue). */
    val RADETZKY_CLARINETTE = uuid("partie:radetzky:clarinette-1")
    val RADETZKY_TROMPETTE = uuid("partie:radetzky:trompette-2")
    val CONCERT_DU_JOUR = uuid("setlist:concert-de-noel")
    val RECUE = uuid("import:valse")

    /** Les PDF de contrats/pdf : nom → empreinte. */
    val PDF: Map<String, String> by lazy {
        PdfEssai.NOMS.associateWith { MoteurPdfImages.empreinte(File(Contrats.dossier, "pdf/$it")) }
    }

    private var revision = 0L

    private fun ligne(type: String, uuid: String, donnees: JsonObject, auteur: String? = null) = LigneLocale(
        type = type, uuid = uuid, donnees = donnees, revisionBase = ++revision, donneesBase = donnees, auteur = auteur,
    )

    private fun pages(nomPdf: String): JsonArray = buildJsonArray {
        for (page in PdfEssai.pages(nomPdf)) {
            add(buildJsonObject {
                put("rotation", page["rotation"] ?: JsonPrimitive(0))
                put("rognage", page["rognage"] ?: JsonNull)
                put("rognage_auto", page["rognage_auto"] ?: JsonNull)
                put("coupure", page["coupure"] ?: JsonNull)
                put("coupure_auto", page["coupure_auto"] ?: JsonNull)
            })
        }
    }

    private fun nbPages(nomPdf: String) = PdfEssai.nbPages(nomPdf)

    private class Oeuvre(val cle: String, val titre: String, val compositeur: String, val arrangeur: String, val ensemble: String, val parties: List<Partie>)

    private class Partie(
        val cle: String,
        val instrument: String?,
        val libelle: String,
        val pdf: String?,
        val type: String = "partie",
        val transposition: String = "",
        val pupitre: String = "",
    )

    /** Un compte de plus qui partage avec celui de la tablette. */
    fun compte(conteneur: Conteneur, cle: String, nom: String) =
        conteneur.depot.ecrire(ligne(TypesObjet.UTILISATEUR, uuid("utilisateur:$cle"), buildJsonObject { put("nom_affiche", nom); put("couleur", "#1F4E79") }))

    /** Ce compte ne partage plus : le NAS le retire de la tablette. */
    fun retirerCompte(conteneur: Conteneur, cle: String) =
        conteneur.depot.ecrire(conteneur.depot.ligne(uuid("utilisateur:$cle"))!!.copy(supprime = true))

    /** Remplit la base du conteneur (à appeler une fois, sur une base vide). */
    fun remplir(conteneur: Conteneur, aujourdHui: LocalDate = LocalDate.of(2026, 12, 21)) {
        revision = 0
        val depot = conteneur.depot
        val base = conteneur.base
        depot.transaction {
            fun ecrire(type: String, uuid: String, auteur: String? = null, bloc: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit) =
                depot.ecrire(ligne(type, uuid, buildJsonObject(bloc), auteur))

            // Comptes
            ecrire(TypesObjet.UTILISATEUR, CAMILLE) { put("nom_affiche", "Camille"); put("couleur", "#1F4E79") }
            ecrire(TypesObjet.UTILISATEUR, SACHA) { put("nom_affiche", "Sacha"); put("couleur", "#8E2C48") }

            // Instruments (§4 : nom, transposition et clé par défaut, ordre)
            val instruments = listOf(
                Triple("clarinette", "Clarinette", "sib"), Triple("trompette", "Trompette", "sib"),
                Triple("saxophone-alto", "Saxophone alto", "mib"), Triple("piano", "Piano", "ut"),
                Triple("chant", "Chant", "ut"), Triple("guitare", "Guitare", "ut"), Triple("batterie", "Batterie", "ut"),
            )
            instruments.forEachIndexed { i, (cle, nom, transposition) ->
                ecrire(TypesObjet.INSTRUMENT, uuid("instrument:$cle")) {
                    put("nom", nom); put("famille", ""); put("transposition_defaut", transposition)
                    put("cle_defaut", "sol"); put("ordre", (i + 1) * 10); put("actif", true)
                }
            }
            fun instrument(cle: String) = uuid("instrument:$cle")

            // Formations
            ecrire(TypesObjet.ENSEMBLE, HARMONIE) { put("nom", "Harmonie de démonstration"); put("type", "harmonie"); put("couleur", "#1F3A5F"); put("archive", false) }
            ecrire(TypesObjet.ENSEMBLE, BIG_BAND) { put("nom", "Big band du jeudi"); put("type", "big_band"); put("couleur", "#7F5300"); put("archive", false) }
            ecrire(TypesObjet.ENSEMBLE, GROUPE_POP) { put("nom", "Groupe pop"); put("type", "pop_rock"); put("couleur", "#2F6B3F"); put("archive", false) }

            // Pupitres : Camille clarinette 1 à l'harmonie, saxophone alto au big band, piano au groupe pop ;
            // Sacha trompette 2 à l'harmonie et au big band, chant au groupe pop.
            fun pupitre(cle: String, ensemble: String, utilisateur: String, instr: String, pupitre: String, transposition: String) =
                ecrire(TypesObjet.PUPITRE, uuid("pupitre:$cle")) {
                    put("ensemble", ensemble); put("utilisateur", utilisateur); put("instrument", instrument(instr))
                    put("transposition", transposition); put("cle", "sol"); put("pupitre", pupitre); put("principal", true)
                }
            pupitre("camille-harmonie", HARMONIE, CAMILLE, "clarinette", "1", "sib")
            pupitre("camille-big-band", BIG_BAND, CAMILLE, "saxophone-alto", "1", "mib")
            pupitre("camille-pop", GROUPE_POP, CAMILLE, "piano", "", "ut")
            pupitre("sacha-harmonie", HARMONIE, SACHA, "trompette", "2", "sib")
            pupitre("sacha-big-band", BIG_BAND, SACHA, "trompette", "2", "sib")
            pupitre("sacha-pop", GROUPE_POP, SACHA, "chant", "", "ut")

            val harmonie = listOf(
                Partie("clarinette-1", "clarinette", "Clarinette en Si♭ 1", "partie-essai.pdf", transposition = "sib", pupitre = "1"),
                Partie("trompette-2", "trompette", "Trompette en Si♭ 2", "tailles-mixtes.pdf", transposition = "sib", pupitre = "2"),
                Partie("conducteur", null, "Conducteur", "reperes.pdf", type = "conducteur"),
            )
            val bigBand = listOf(
                Partie("saxophone-alto", "saxophone-alto", "Saxophone alto en Mi♭ 1", "partie-essai.pdf", transposition = "mib", pupitre = "1"),
                Partie("trompette-2", "trompette", "Trompette en Si♭ 2", "tailles-mixtes.pdf", transposition = "sib", pupitre = "2"),
            )
            val pop = listOf(
                Partie("piano", "piano", "Piano", "partie-essai.pdf"),
                Partie("chant", "chant", "Chant", "tailles-mixtes.pdf"),
                Partie("grille", null, "Grille", "reperes.pdf", type = "grille"),
            )
            val oeuvres = listOf(
                Oeuvre("radetzky", "Marche de Radetzky", "Johann Strauss père", "", HARMONIE, harmonie),
                Oeuvre("danube", "Le Beau Danube bleu", "Johann Strauss fils", "", HARMONIE, harmonie),
                Oeuvre("carmen", "Carmen – Prélude", "Georges Bizet", "", HARMONIE, harmonie),
                Oeuvre("danse-hongroise", "Danse hongroise n° 5", "Johannes Brahms", "", HARMONIE, harmonie),
                Oeuvre("ode", "Ode à la joie", "Ludwig van Beethoven", "", HARMONIE, harmonie),
                Oeuvre("jesu", "Jésus que ma joie demeure", "Jean-Sébastien Bach", "", HARMONIE, harmonie),
                Oeuvre("maple-leaf", "Maple Leaf Rag", "Scott Joplin", "", BIG_BAND, bigBand),
                Oeuvre("entertainer", "The Entertainer", "Scott Joplin", "", BIG_BAND, bigBand),
                // Une partie pas encore téléchargée sur la tablette.
                Oeuvre("saints", "When the Saints Go Marching In", "Traditionnel", "", BIG_BAND, bigBand.map { Partie(it.cle, it.instrument, it.libelle, null, it.type, it.transposition, it.pupitre) }),
                Oeuvre("greensleeves", "Greensleeves", "Traditionnel", "", GROUPE_POP, pop),
                Oeuvre("amazing-grace", "Amazing Grace", "John Newton", "", GROUPE_POP, pop),
                Oeuvre("canon", "Canon en ré", "Johann Pachelbel", "", GROUPE_POP, pop),
            )
            for (o in oeuvres) {
                val uo = uuid("oeuvre:${o.cle}")
                ecrire(TypesObjet.OEUVRE, uo) { put("titre", o.titre); put("compositeur", o.compositeur); put("arrangeur", o.arrangeur) }
                ecrire(TypesObjet.REPERTOIRE, uuid("repertoire:${o.cle}")) { put("ensemble", o.ensemble); put("oeuvre", uo); put("statut", "actuel") }
                o.parties.forEachIndexed { i, p ->
                    val pdfReel = p.pdf ?: "partie-essai.pdf"
                    ecrire(TypesObjet.PARTIE, uuid("partie:${o.cle}:${p.cle}")) {
                        put("oeuvre", uo); put("type", p.type); put("instrument", p.instrument?.let { instrument(it) })
                        put("transposition", p.transposition); put("cle", "sol"); put("pupitre", p.pupitre); put("tonalite", "")
                        put("libelle", p.libelle); put("ordre", i); put("pages", pages(pdfReel)); put("ordre_lecture", JsonNull)
                        put("rognage_independant", false); put("remplacee_par", JsonNull); put("notes", "")
                        put("fichier", buildJsonObject {
                            // Partie pas encore téléchargée : une empreinte que la tablette n'a pas.
                            put("sha256", if (p.pdf != null) PDF.getValue(p.pdf) else "0".repeat(64))
                            put("taille", if (p.pdf != null) File(Contrats.dossier, "pdf/${p.pdf}").length() else 120_000)
                            put("nb_pages", nbPages(pdfReel))
                        })
                    }
                }
            }

            // Choix : Camille ne joue pas le Canon en ré au groupe pop (tacet).
            ecrire(TypesObjet.CHOIX_PARTIE, Identifiants.choixPartie(CAMILLE, CANON, GROUPE_POP), CAMILLE) {
                put("utilisateur", CAMILLE); put("oeuvre", CANON); put("ensemble", GROUPE_POP); put("partie", JsonNull)
            }
            // Position de lecture et favoris.
            ecrire(TypesObjet.LECTURE, Identifiants.lecture(CAMILLE, RADETZKY_CLARINETTE), CAMILLE) {
                put("utilisateur", CAMILLE); put("partie", RADETZKY_CLARINETTE); put("derniere_position", 1); put("minutage", JsonNull)
            }
            for ((qui, cle) in listOf(CAMILLE to "radetzky", CAMILLE to "maple-leaf", SACHA to "danube")) {
                val o = uuid("oeuvre:$cle")
                ecrire(TypesObjet.FAVORI, Identifiants.favori(qui, o), qui) { put("utilisateur", qui); put("oeuvre", o) }
            }

            // Setlists : une aujourd'hui (concert), une à venir, une plus tard, une passée.
            fun element(cle: String, oeuvre: String, enchainer: Boolean = false): JsonElement = buildJsonObject {
                put("cle", cle); put("type", "oeuvre"); put("oeuvre", uuid("oeuvre:$oeuvre")); put("note", ""); put("enchainer", enchainer)
            }
            fun setlist(uuid: String, titre: String, ensemble: String?, type: String, date: LocalDate?, heure: String?, lieu: String, elements: List<JsonElement>) =
                ecrire(TypesObjet.SETLIST, uuid) {
                    put("titre", titre); put("ensemble", ensemble); put("type", type); put("date", date?.toString()); put("heure", heure)
                    put("lieu", lieu); put("notes", ""); put("elements", JsonArray(elements)); put("proprietaire", JsonNull)
                }
            setlist(
                CONCERT_DU_JOUR, "Concert de Noël", HARMONIE, "concert", aujourdHui, "20:30", "Salle des fêtes",
                listOf(
                    element("e1", "radetzky", enchainer = true), element("e2", "danube"),
                    buildJsonObject { put("cle", "e3"); put("type", "pause"); put("texte", "Entracte") },
                    element("e4", "carmen"),
                    buildJsonObject { put("cle", "e5"); put("type", "texte"); put("texte", "Présentation des musiciens") },
                    element("e6", "ode"),
                    buildJsonObject { put("cle", "e7"); put("type", "fichier"); put("import", RECUE); put("titre", "Valse en la mineur (reçue)") },
                ),
            )
            setlist(uuid("setlist:repetition-jeudi"), "Répétition du jeudi", BIG_BAND, "repetition", aujourdHui.plusDays(3), "20:00", "Local de répétition",
                listOf(element("e1", "maple-leaf"), element("e2", "entertainer"), element("e3", "saints")))
            setlist(uuid("setlist:fete-musique"), "Fête de la musique", GROUPE_POP, "concert", LocalDate.of(aujourdHui.year + 1, 6, 21), "18:00", "Place du marché",
                listOf(element("e1", "greensleeves"), element("e2", "amazing-grace"), element("e3", "canon")))
            setlist(uuid("setlist:printemps"), "Concert de printemps", HARMONIE, "concert", aujourdHui.minusDays(200), "17:00", "Église Saint-Martin",
                listOf(element("e1", "jesu"), element("e2", "danse-hongroise")))

            // Annotations des deux comptes (repère de la page, §5.5).
            fun annotation(cle: String, qui: String, partie: String, page: Int, type: String, dessin: JsonObject) =
                ecrire(TypesObjet.ANNOTATION, uuid("annotation:$cle"), qui) {
                    put("utilisateur", qui); put("partie", partie); put("page", page); put("type", type); put("donnees", dessin)
                    put("cree_le_client", "2026-12-10T19:30:00Z")
                }
            annotation("camille-respiration", CAMILLE, RADETZKY_CLARINETTE, 0, "symbole",
                buildJsonObject { put("x", 0.42); put("y", 0.18); put("symbole", "respiration"); put("taille", 0.04); put("couleur", "#1F4E79") })
            annotation("camille-texte", CAMILLE, RADETZKY_CLARINETTE, 0, "texte",
                buildJsonObject { put("x", 0.12); put("y", 0.31); put("texte", "Plus léger"); put("taille", 0.025); put("couleur", "#9B2C2C") })
            annotation("camille-trait", CAMILLE, RADETZKY_CLARINETTE, 1, "trait",
                buildJsonObject {
                    put("points", buildJsonArray { for (i in 0..10) add(buildJsonArray { add(0.2 + i * 0.03); add(0.5 + (i % 2) * 0.01); add(0.8) }) })
                    put("couleur", "#000000"); put("epaisseur", 0.003); put("opacite", 1.0)
                })
            annotation("sacha-surligneur", SACHA, RADETZKY_TROMPETTE, 0, "surligneur",
                buildJsonObject {
                    put("points", buildJsonArray { add(buildJsonArray { add(0.1); add(0.25); add(1.0) }); add(buildJsonArray { add(0.7); add(0.25); add(1.0) }) })
                    put("couleur", "#F2C200"); put("epaisseur", 0.02); put("opacite", 0.35)
                })
        }
        // Une annotation de Camille pas encore envoyée au NAS (en attente).
        val enAttente = LigneLocale(
            type = TypesObjet.ANNOTATION, uuid = uuid("annotation:camille-en-attente"),
            donnees = buildJsonObject {
                put("utilisateur", CAMILLE); put("partie", RADETZKY_CLARINETTE); put("page", 2); put("type", "texte")
                put("donnees", buildJsonObject { put("x", 0.6); put("y", 0.1); put("texte", "Reprise au signe"); put("taille", 0.025); put("couleur", "#000000") })
                put("cree_le_client", "2026-12-21T17:45:00Z")
            },
            versionLocale = 1, auteur = CAMILLE, modifieLe = "2026-12-21T17:45:00Z",
        )
        depot.ecrire(enAttente)
        depot.ecrireEtat(EtatSynchro(utilisateur = CAMILLE, curseur = revision, epoque = "epoque-essai", adresses = listOf("http://192.168.1.20:8050"), derniereSynchro = "2026-12-21T17:30:00Z"))
        // Une tablette reliée a son jeton (sinon le bandeau d'état dirait « Tablette déconnectée du NAS »).
        conteneur.coffre.enregistrer("jeton-essai-donnees")

        // Les PDF sur la « tablette » (copiés et vérifiés).
        for ((nom, sha) in PDF) {
            val source = File(Contrats.dossier, "pdf/$nom")
            source.copyTo(conteneur.dossiers.pdf(sha), overwrite = true)
            base.fichiers().ecrire(FichierLocal(sha256 = sha, taille = source.length(), etat = EtatsFichier.PRESENT, verifieLe = "2026-12-21T17:31:00Z"))
        }
        base.fichiers().ecrire(FichierLocal(sha256 = "0".repeat(64), taille = 120_000, etat = EtatsFichier.A_TELECHARGER))

        // Une partition reçue sur la tablette, pas encore rangée.
        val recue = File(conteneur.dossiers.envois, "$RECUE.pdf")
        File(Contrats.dossier, "pdf/reperes.pdf").copyTo(recue, overwrite = true)
        base.envois().ecrire(
            EnvoiImport(
                uuid = RECUE, uuidPartie = uuid("partie:recue:valse"), nom = "Valse en la mineur.pdf", typeMime = "application/pdf",
                taille = recue.length(), sha256 = PDF.getValue("reperes.pdf"), chemin = "envois/$RECUE.pdf", nbPages = nbPages("reperes.pdf"),
                creeLe = "2026-12-20T21:12:00Z",
            ),
        )

        // Parties ouvertes récemment.
        base.ouvertures().ecrire(OuverturePartie(RADETZKY_CLARINETTE, "2026-12-21T17:40:00Z"))
        base.ouvertures().ecrire(OuverturePartie(uuid("partie:maple-leaf:saxophone-alto"), "2026-12-18T20:15:00Z"))
    }
}
