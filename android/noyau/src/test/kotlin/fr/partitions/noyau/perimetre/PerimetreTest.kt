package fr.partitions.noyau.perimetre

import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.perimetre.Correspondance.Choix
import fr.partitions.noyau.perimetre.Correspondance.Instrument
import fr.partitions.noyau.perimetre.Correspondance.Partie
import fr.partitions.noyau.perimetre.Correspondance.Pupitre
import fr.partitions.noyau.perimetre.Correspondance.Repertoire
import fr.partitions.noyau.perimetre.Perimetre.FichierLocal
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Duration
import java.time.Instant
import java.time.LocalDate

/**
 * Périmètre (§7.3), ordre des téléchargements et retrait (§12.4) sur une petite bibliothèque :
 * U joue la clarinette 1 à l'harmonie H ; V (l'autre compte) le piano dans le groupe G.
 */
class PerimetreTest {
    private val aujourdHui = LocalDate.parse("2026-12-21")
    private val maintenant = Instant.parse("2026-12-21T12:00:00Z")
    private fun ilYa(jours: Long) = maintenant.minus(Duration.ofDays(jours))

    private val parties = listOf(
        Partie("p_o1_clar1", "O1", instrument = "clar", pupitre = "1", ordre = 1),
        Partie("p_o1_clar2", "O1", instrument = "clar", pupitre = "2", ordre = 2),
        Partie("p_o1_sax", "O1", instrument = "sax", ordre = 3),
        Partie("p_o1_grille", "O1", type = "grille", ordre = 4),
        Partie("p_o1_cond", "O1", type = "conducteur", ordre = 0),
        Partie("p_o1_clar1_v0", "O1", instrument = "clar", pupitre = "1", ordre = 1, remplaceePar = "p_o1_clar1"),
        Partie("p_o1_sax_v0", "O1", instrument = "sax", ordre = 3, remplaceePar = "p_o1_sax"),
        Partie("p_o1_supprimee", "O1", instrument = "clar", supprime = true),
        Partie("p_o2_clar", "O2", instrument = "clar"),
        Partie("p_o3_piano", "O3", instrument = "piano"),
        Partie("p_o3_basse", "O3", instrument = "basse"),
        Partie("p_o4_clar", "O4", instrument = "clar"),
        Partie("p_o4_tromp", "O4", instrument = "trompette"),
        Partie("p_o5_flute", "O5", instrument = "flute"),
        Partie("p_o6_paroles", "O6", type = "paroles"),
        Partie("p_o6_guitare", "O6", instrument = "guitare"),
        Partie("p_o7_clar", "O7", instrument = "clar"),
    )

    private fun donnees(choix: List<Choix> = emptyList()): Perimetre.Donnees {
        val c = Correspondance.Donnees(
            instruments = listOf(
                Instrument("clar", "sib"), Instrument("sax", "mib"), Instrument("piano", "ut"), Instrument("basse", "ut"),
                Instrument("trompette", "sib"), Instrument("flute", "ut"), Instrument("guitare", "ut"),
            ),
            parties = parties,
            pupitres = listOf(
                Pupitre("pu1", "H", "U", "clar", pupitre = "1", principal = true),
                Pupitre("pu2", "G", "V", "piano", principal = true),
            ),
            choix = choix,
            repertoires = listOf(Repertoire("H", "O1"), Repertoire("H", "O2", statut = "archive"), Repertoire("G", "O3")),
        )
        val fichiers = parties.associate { it.uuid to Perimetre.Fichier("sha_${it.uuid}", 100) }.toMutableMap()
        fichiers["p_o1_grille"] = Perimetre.Fichier("sha_p_o1_clar2", 100) // même fichier que la clarinette 2
        fichiers["p_o6_paroles"] = Perimetre.Fichier("", 0) // pas encore de PDF
        return Perimetre.Donnees(
            correspondance = c,
            fichiers = fichiers,
            setlists = listOf(
                Perimetre.Setlist("S0", null, "U", null, listOf("O6")),
                Perimetre.Setlist("S1", "H", "U", aujourdHui.plusDays(5), listOf("O4")),
                Perimetre.Setlist("S2", "H", "U", aujourdHui.plusDays(2), listOf("O5")),
                Perimetre.Setlist("S4", "G", "V", aujourdHui, listOf("O7")),
                Perimetre.Setlist("S7", "H", "U", aujourdHui.minusDays(40), listOf("O7")),
                Perimetre.Setlist("S8", "H", "U", aujourdHui.plusDays(1), listOf("O2"), supprime = true),
            ),
            favoris = listOf(Perimetre.Favori("U", "O5"), Perimetre.Favori("V", "O2")),
            annotations = setOf("U" to "p_o1_clar1_v0", "V" to "p_o1_sax_v0"),
            utilisateurs = listOf("U", "V"),
        )
    }

    private fun ctx(perimetre: String, autre: Boolean = false, recues: Set<String> = emptySet(), ouvertures: Map<String, Instant> = emptyMap()) =
        Perimetre.Contexte("U", perimetre, autre, aujourdHui, maintenant, recues, ouvertures)

    @Test
    fun `setlists et oeuvres retenues`() {
        val d = donnees()
        assertEquals(listOf("S0", "S1", "S2"), Perimetre.setlistsRetenues(d, "U", aujourdHui).map { it.uuid })
        assertEquals(setOf("O1", "O4", "O5", "O6"), Perimetre.oeuvresRetenues(d, "U", aujourdHui))
        assertEquals(setOf("O2", "O3", "O6", "O7"), Perimetre.oeuvresRetenues(d, "V", aujourdHui)) // O2 : son favori
    }

    @Test
    fun `tout, aucun et mes ensembles`() {
        val d = donnees()
        assertEquals(16, Perimetre.parties(d, ctx(Perimetres.TOUT)).size)
        assertTrue(Perimetre.parties(d, ctx(Perimetres.AUCUN)).isEmpty())
        assertEquals(
            setOf("p_o1_clar1", "p_o1_clar2", "p_o1_sax", "p_o1_grille", "p_o1_cond", "p_o1_clar1_v0", "p_o1_sax_v0", "p_o4_clar", "p_o4_tromp", "p_o5_flute", "p_o6_paroles", "p_o6_guitare"),
            Perimetre.parties(d, ctx(Perimetres.MES_ENSEMBLES)),
        )
    }

    @Test
    fun `mes parties, avec ou sans l'autre compte`() {
        val d = donnees()
        val miennes = setOf("p_o1_clar1", "p_o1_clar2", "p_o1_grille", "p_o1_clar1_v0", "p_o4_clar", "p_o5_flute", "p_o6_paroles")
        assertEquals(miennes, Perimetre.parties(d, ctx(Perimetres.MES_PARTIES)))
        // V : le piano de O3 (G), les paroles de O6, et pour O7 (setlist de G aujourd'hui) et O2 (son favori),
        // rien ne correspond au piano, donc toutes leurs parties.
        assertEquals(miennes + setOf("p_o3_piano", "p_o7_clar", "p_o2_clar"), Perimetre.parties(d, ctx(Perimetres.MES_PARTIES, autre = true)))
    }

    @Test
    fun `mes parties, toute la famille de mon instrument`() {
        // La clarinette et le sax de la même famille « Anches » : le sax vient aussi ; la
        // trompette, d'une autre famille, reste sur le NAS. Sans famille (NAS plus ancien), l'instrument seul.
        val d = donnees()
        fun avecFamilles(vararg familles: Pair<String, String>) = d.copy(
            correspondance = d.correspondance.copy(
                instruments = d.correspondance.instruments.map { it.copy(nom = it.uuid, groupe = familles.toMap()[it.uuid] ?: "") },
            ),
        )
        val seul = Perimetre.parties(avecFamilles(), ctx(Perimetres.MES_PARTIES))
        assertEquals(Perimetre.parties(d, ctx(Perimetres.MES_PARTIES)), seul)
        val famille = Perimetre.parties(avecFamilles("clar" to "Anches", "sax" to "Anches", "trompette" to "Cuivres"), ctx(Perimetres.MES_PARTIES))
        assertEquals("les anciennes versions restent sur le NAS", seul + "p_o1_sax", famille)
    }

    @Test
    fun `archiver un morceau ne le retire pas de la tablette`() {
        // L'archivage est un objet à part (morceau_archive), que le périmètre ne regarde pas.
        val archive = fr.partitions.noyau.synchro.LigneLocale(
            type = "morceau_archive", uuid = "m1",
            donnees = fr.partitions.noyau.modeles.JsonApi.parseToJsonElement("""{"utilisateur": "U", "ensemble": "H", "oeuvre": "O1"}""") as kotlinx.serialization.json.JsonObject,
        )
        fun ligne(type: String, uuid: String, json: String) = fr.partitions.noyau.synchro.LigneLocale(
            type = type, uuid = uuid, donnees = fr.partitions.noyau.modeles.JsonApi.parseToJsonElement(json) as kotlinx.serialization.json.JsonObject,
        )
        val lignes = listOf(
            ligne("utilisateur", "U", """{"nom_affiche": "Camille"}"""),
            ligne("instrument", "clar", """{"nom": "Clarinette", "groupe": "Clarinettes"}"""),
            ligne("pupitre", "pu1", """{"ensemble": "H", "utilisateur": "U", "instrument": "clar"}"""),
            ligne("repertoire", "r1", """{"ensemble": "H", "oeuvre": "O1"}"""),
            ligne("partie", "p1", """{"oeuvre": "O1", "instrument": "clar", "fichier": {"sha256": "ab", "taille": 12, "nb_pages": 2}}"""),
        )
        val avant = Perimetre.aTelecharger(LignesPerimetre.depuis(lignes), ctx(Perimetres.MES_PARTIES))
        assertEquals(listOf("ab"), avant.map { it.sha256 })
        assertEquals(avant, Perimetre.aTelecharger(LignesPerimetre.depuis(lignes + archive), ctx(Perimetres.MES_PARTIES)))
    }

    @Test
    fun `un choix de partie l'ajoute, en suivant sa derniere version`() {
        val d = donnees(listOf(Choix("U", "O1", null, "p_o1_sax_v0")))
        assertTrue("p_o1_sax" in Perimetre.parties(d, ctx(Perimetres.MES_PARTIES)))
        assertFalse("p_o1_sax_v0" in Perimetre.parties(d, ctx(Perimetres.MES_PARTIES)))
    }

    @Test
    fun `toujours en plus, les recues et les parties ouvertes depuis moins de 30 jours`() {
        val r = Perimetre.parties(
            donnees(),
            ctx(Perimetres.AUCUN, recues = setOf("p_o7_clar", "inconnue"), ouvertures = mapOf("p_o2_clar" to ilYa(10), "p_o3_basse" to ilYa(40))),
        )
        assertEquals(setOf("p_o7_clar", "p_o2_clar"), r)
    }

    @Test
    fun `ordre des telechargements, setlists a venir d'abord`() {
        val liste = Perimetre.aTelecharger(donnees(), ctx(Perimetres.MES_PARTIES))
        assertEquals(
            listOf("sha_p_o5_flute", "sha_p_o4_clar", "sha_p_o1_clar1", "sha_p_o1_clar1_v0", "sha_p_o1_clar2"),
            liste.map { it.sha256 },
        )
    }

    @Test
    fun `retrait apres 7 jours, sauf partie protegee`() {
        val locaux = listOf(
            FichierLocal("sha_p_o1_clar1", ilYa(3)), // revenue dans le périmètre
            FichierLocal("sha_p_o1_sax", null), // vient d'en sortir
            FichierLocal("sha_p_o3_basse", ilYa(8)), // sortie depuis plus de 7 jours : retirée
            FichierLocal("sha_p_o3_piano", ilYa(2)), // trop récent
            FichierLocal("sha_p_o7_clar", ilYa(10)), // dans une setlist datée d'aujourd'hui
            FichierLocal("sha_p_o1_sax_v0", ilYa(10)), // ouverte en ce moment
            FichierLocal("sha_p_o2_clar", ilYa(10)), // œuvre favorite (de l'autre compte)
            FichierLocal("sha_p_o4_tromp", ilYa(10)), // setlist à venir
        )
        val plan = Perimetre.planifierRetrait(donnees(), ctx(Perimetres.MES_PARTIES), locaux, setOf("p_o1_sax_v0"), modeScene = false)
        assertEquals(setOf("sha_p_o1_sax"), plan.sortis)
        assertEquals(setOf("sha_p_o1_clar1"), plan.revenus)
        assertEquals(listOf("sha_p_o3_basse"), plan.aSupprimer)
        assertFalse(plan.gardeFou)

        val scene = Perimetre.planifierRetrait(donnees(), ctx(Perimetres.MES_PARTIES), locaux, setOf("p_o1_sax_v0"), modeScene = true)
        assertTrue("jamais de retrait en mode scène", scene.aSupprimer.isEmpty())

        val ouverteRecemment = Perimetre.planifierRetrait(
            donnees(), ctx(Perimetres.MES_PARTIES, ouvertures = mapOf("p_o3_basse" to ilYa(31))), locaux, setOf("p_o1_sax_v0"), modeScene = false,
        )
        assertEquals(listOf("sha_p_o3_basse"), ouverteRecemment.aSupprimer)
    }

    @Test
    fun `garde-fou, une passe qui retirerait plus de la moitie ne retire rien`() {
        val locaux = listOf(
            FichierLocal("sha_p_o1_clar1", null),
            FichierLocal("sha_p_o3_basse", ilYa(8)),
            FichierLocal("sha_p_o3_piano", ilYa(8)),
            FichierLocal("sha_p_o1_sax", ilYa(8)),
        )
        val plan = Perimetre.planifierRetrait(donnees(), ctx(Perimetres.MES_PARTIES), locaux, emptySet(), modeScene = false)
        assertTrue(plan.gardeFou)
        assertTrue(plan.aSupprimer.isEmpty())
    }

    @Test
    fun `liberer de la place, sans delai de 7 jours mais avec les autres protections`() {
        val locaux = listOf(
            FichierLocal("sha_p_o1_clar1", null), // dans le périmètre : gardé
            FichierLocal("sha_p_o1_sax", null), // vient d'en sortir : retiré quand même
            FichierLocal("sha_p_o3_basse", ilYa(8)),
            FichierLocal("sha_p_o3_piano", ilYa(2)), // trop récent pour la passe automatique, pas ici
            FichierLocal("sha_p_o7_clar", ilYa(10)), // setlist datée d'aujourd'hui : protégée
            FichierLocal("sha_p_o1_sax_v0", ilYa(10)), // ouverte en ce moment : protégée
            FichierLocal("sha_p_o2_clar", ilYa(10)), // favori : protégé
            FichierLocal("sha_p_o4_tromp", ilYa(10)), // setlist à venir : protégée
        )
        val plan = Perimetre.planifierRetrait(donnees(), ctx(Perimetres.MES_PARTIES), locaux, setOf("p_o1_sax_v0"), modeScene = false, liberation = true)
        assertEquals(listOf("sha_p_o1_sax", "sha_p_o3_basse", "sha_p_o3_piano"), plan.aSupprimer)
        assertFalse("une personne a décidé : pas de garde-fou", plan.gardeFou)

        val scene = Perimetre.planifierRetrait(donnees(), ctx(Perimetres.MES_PARTIES), locaux, setOf("p_o1_sax_v0"), modeScene = true, liberation = true)
        assertTrue("jamais de retrait en mode scène", scene.aSupprimer.isEmpty())
    }
}

/** Lecture des lignes de la synchro pour le périmètre. */
class LignesPerimetreTest {
    private fun ligne(type: String, uuid: String, json: String, supprime: Boolean = false) =
        fr.partitions.noyau.synchro.LigneLocale(type = type, uuid = uuid, donnees = fr.partitions.noyau.modeles.JsonApi.parseToJsonElement(json) as kotlinx.serialization.json.JsonObject, supprime = supprime)

    @Test
    fun `les lignes locales donnent les donnees du perimetre`() {
        val d = LignesPerimetre.depuis(
            listOf(
                ligne("utilisateur", "U", """{"nom_affiche": "Camille"}"""),
                ligne("instrument", "clar", """{"nom": "Clarinette", "transposition_defaut": "sib", "ordre": 3, "groupe": "Clarinettes"}"""),
                ligne("pupitre", "pu1", """{"ensemble": "H", "utilisateur": "U", "instrument": "clar", "pupitre": "1", "principal": true}"""),
                ligne("repertoire", "r1", """{"ensemble": "H", "oeuvre": "O1", "statut": "actuel"}"""),
                ligne("partie", "p1", """{"oeuvre": "O1", "type": "partie", "instrument": "clar", "pupitre": "1", "fichier": {"sha256": "ab", "taille": 12, "nb_pages": 2}, "champ_futur": 1}"""),
                ligne("partie", "p2", """{"oeuvre": "O1", "instrument": "clar"}""", supprime = true),
                ligne("setlist", "s1", """{"titre": "Concert", "ensemble": "H", "date": "2026-12-24", "elements": [{"cle": "a", "type": "oeuvre", "oeuvre": "O1"}, {"cle": "b", "type": "pause"}]}"""),
                ligne("favori", "f1", """{"utilisateur": "U", "oeuvre": "O1"}"""),
                ligne("annotation", "a1", """{"utilisateur": "U", "partie": "p1", "page": 0, "type": "trait", "donnees": {}}"""),
                ligne("partie", "illisible", """{"ordre": "pas un nombre"}"""),
            ),
        )
        assertEquals(listOf("U"), d.utilisateurs)
        assertEquals("sib", d.correspondance.instruments.single().transpositionDefaut)
        assertEquals("Clarinettes", d.correspondance.instruments.single().groupe)
        assertEquals("Clarinette", d.correspondance.instruments.single().nom)
        assertEquals(setOf("p1", "p2"), d.parties.map { it.uuid }.toSet())
        assertTrue(d.parties.single { it.uuid == "p2" }.supprime)
        assertEquals(Perimetre.Fichier("ab", 12), d.fichiers["p1"])
        assertEquals(LocalDate.parse("2026-12-24"), d.setlists.single().date)
        assertEquals(listOf("O1"), d.setlists.single().oeuvres)
        assertEquals(setOf("U" to "p1"), d.annotations)
        assertEquals("p1", Correspondance.maPartie(d.correspondance, "U", "O1", "H"))
    }
}
