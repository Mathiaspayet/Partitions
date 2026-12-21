package fr.partitions.noyau.navigation

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.assertProche
import fr.partitions.noyau.double
import fr.partitions.noyau.int
import fr.partitions.noyau.liste
import fr.partitions.noyau.modeles.ElementSetlist
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import fr.partitions.noyau.bool
import fr.partitions.noyau.estNul
import fr.partitions.noyau.versJson
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * Rejoue contrats/modes_de_page.json et contrats/setlist.json (architecture §12.6) : mêmes cas que
 * bibliotheque/tests/test_navigation.py et que le lecteur web.
 */
class NavigationContratTest {
    private val modes = Contrats.lire("modes_de_page.json")
    private val setlists = Contrats.lire("setlist.json")

    private fun etapePartie(c: ContextePartie, etat: EtatLecture, bord: String?): Map<String, Any?> {
        val etape = linkedMapOf<String, Any?>("position" to etat.position, "demi" to etat.demi)
        if (c.mode.type == ModePage.DEFILEMENT) etape["decalage"] = etat.decalage
        etape["retour"] = LectureContrats.retour(etat.retour)
        etape["bord"] = bord
        etape["ecran"] = LectureContrats.ecran(Navigation.ecran(c, etat))
        return etape
    }

    private fun jouerPartie(entree: JsonObject): List<Map<String, Any?>> {
        var c = LectureContrats.contexte(entree)
        val depart = entree["depart"].obj
        var etat = Navigation.allerA(c, depart["position"].int!!, depart["y"].double)
        val etapes = mutableListOf(etapePartie(c, etat, null))
        for (commande in entree["commandes"].liste()) {
            var bord: String? = null
            if (commande.obj["type"].str == "changer_mode") {
                val (nouveau, e) = Navigation.changerMode(c, etat, LectureContrats.mode(commande.obj["mode"]), LectureContrats.defilement(commande.obj["defilement"]))
                c = nouveau
                etat = e
            } else {
                val r = Navigation.appliquer(c, etat, LectureContrats.commande(commande))
                etat = r.etat
                bord = r.bord
            }
            etapes.add(etapePartie(c, etat, bord))
        }
        return etapes
    }

    @Test
    fun `modes de page - tous les cas`() {
        val cas = modes["cas"].liste()
        assertTrue(cas.size >= 25)
        val tolerance = modes["tolerance"].double!!
        for (c in cas) {
            val nom = c.obj["nom"].str!!
            assertProche(nom, c.obj["attendu"], versJson(jouerPartie(c.obj["entree"].obj)), tolerance)
        }
        val types = cas.map { it.obj["entree"].obj["mode"].obj["type"].str }.toSet()
        assertEquals(ModePage.MODES.toSet(), types)
    }

    @Test
    fun `modes de page - erreurs`() {
        for (c in modes["erreurs"].liste()) {
            val entree = c.obj["entree"].obj
            try {
                LectureContrats.contexte(entree)
                fail("${c.obj["nom"].str} : erreur attendue")
            } catch (e: ErreurNavigation) {
                assertEquals(c.obj["nom"].str, c.obj["attendu"].obj["erreur"].str, e.code)
            }
        }
    }

    // --- Setlists -----------------------------------------------------------------------------

    private fun elements(j: JsonElement?): List<ElementSetlist> = j.liste().map {
        val o = it.obj
        ElementSetlist(
            cle = o["cle"].str!!, type = o["type"].str!!, oeuvre = o["oeuvre"].str, note = o["note"].str,
            enchainer = o["enchainer"].bool, texte = o["texte"].str, import = o["import"].str, titre = o["titre"].str,
        )
    }

    private fun preparer(p: JsonObject): List<MorceauSetlist> = PreparationSetlist.preparer(
        elements(p["elements"]),
        oeuvres = p["oeuvres"].obj.mapValues { OeuvreSetlist(it.value.obj["titre"].str!!, it.value.obj["supprime"].bool ?: false) },
        maPartie = p["ma_partie"].obj.mapValues { it.value.str },
        parties = p["parties"].obj.mapValues {
            val o = it.value.obj
            PartieSetlist(o["libelle"].str ?: "", o["nb_pages"].int!!, LectureContrats.listeEntiers(o["ordre_lecture"]), o["disponible"].bool ?: false)
        },
        recues = p["recues"].obj.mapValues { it.value.obj["nb_pages"].int!! },
    )

    private fun morceauEnMap(m: MorceauSetlist) = linkedMapOf(
        "cle" to m.cle, "type" to m.type, "etat" to m.etat, "titre" to m.titre, "libelle" to m.libelle,
        "numero" to m.numero, "total" to m.total, "note" to m.note, "enchainer" to m.enchainer,
        "partie" to m.partie, "positions" to m.positions, "motif" to m.motif,
    )

    private fun etapeSetlist(flux: FluxSetlist, etat: EtatSetlist?, bord: String?): Map<String, Any?> {
        val a = flux.affichage(etat)
        val etape = linkedMapOf<String, Any?>()
        if (etat == null) {
            etape.putAll(mapOf("element" to null, "position" to null, "demi" to false, "retour" to null))
        } else {
            etape["element"] = etat.element
            etape["position"] = etat.position
            etape["demi"] = etat.demi
            if (flux.mode.type == ModePage.DEFILEMENT && etat.position != null) etape["decalage"] = etat.decalage
            etape["retour"] = LectureContrats.retour(etat.retour)
        }
        etape["bord"] = bord
        etape["ecran"] = LectureContrats.ecran(a.ecran)
        etape["special"] = a.special?.let { mapOf("titre" to it.titre, "motif" to it.motif) }
        etape["repere"] = a.repere
        etape["bandeau"] = a.bandeau?.let { mapOf("texte" to it.texte, "note" to it.note, "enchainer" to it.enchainer) }
        return etape
    }

    private fun jouerSetlist(entree: JsonObject): List<Map<String, Any?>> {
        val pages = if (entree["pages_defilement"].estNul) emptyMap()
        else entree["pages_defilement"].obj.mapValues { LectureContrats.pagesDefilement(it.value)!! }
        val flux = FluxSetlist(preparer(entree["preparation"].obj), LectureContrats.mode(entree["mode"]), entree["hauteur_ecran"].double, pages)
        val depart = entree["depart"].obj
        var etat = flux.ouvrir(depart["element"].str, depart["position"].int)
        val etapes = mutableListOf(etapeSetlist(flux, etat, null))
        for (commande in entree["commandes"].liste()) {
            val r = flux.appliquer(etat, LectureContrats.commande(commande))
            etat = r.etat
            etapes.add(etapeSetlist(flux, etat, r.bord))
        }
        return etapes
    }

    @Test
    fun `setlist - preparation`() {
        val cas = setlists["preparation"].liste()
        assertTrue(cas.size >= 5)
        for (c in cas) {
            val obtenu = preparer(c.obj["entree"].obj).map { morceauEnMap(it) }
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(obtenu))
        }
        val etats = cas.flatMap { c -> c.obj["attendu"].liste().map { it.obj["etat"].str } }.toSet()
        assertEquals(PreparationSetlist.MOTIFS.keys, etats)
    }

    @Test
    fun `setlist - navigation`() {
        val cas = setlists["navigation"].liste()
        assertTrue(cas.size >= 8)
        val tolerance = setlists["tolerance"].double!!
        for (c in cas) {
            assertProche(c.obj["nom"].str!!, c.obj["attendu"], versJson(jouerSetlist(c.obj["entree"].obj)), tolerance)
        }
    }

    // --- Propriétés, en plus des cas écrits à la main -------------------------------------------

    @Test
    fun `precedente defait suivante dans chaque mode`() {
        for (type in listOf(ModePage.UNE_PAGE, ModePage.DEMI_PAGE)) {
            for (n in 1..6) {
                val c = ContextePartie((0 until n).toList(), ModePage(type))
                var etat = Navigation.etatDebut(c)
                while (true) {
                    val r = Navigation.appliquer(c, etat, Commande.Suivante)
                    if (r.bord != null) break
                    assertEquals("$type n=$n", etat, Navigation.appliquer(c, r.etat, Commande.Precedente).etat)
                    etat = r.etat
                }
            }
        }
    }

    @Test
    fun `le defilement passe par toutes les pages`() {
        val pages = List(5) { fr.partitions.noyau.geometrie.PageDefilement(700.0 + 100 * it, 0.0, 1.0) }
        val c = ContextePartie((0 until 5).toList(), ModePage(ModePage.DEFILEMENT), Defilement(1000.0, pages))
        var etat = Navigation.etatDebut(c)
        val vues = mutableSetOf<Int>()
        var tours = 0
        while (tours++ < 100) {
            Navigation.ecran(c, etat).forEach { vues.add(it.position) }
            val r = Navigation.appliquer(c, etat, Commande.Suivante)
            if (r.bord == Bords.FIN) break
            etat = r.etat
        }
        assertEquals((0 until 5).toSet(), vues)
        assertEquals(c.decalageMax, etat.decalage!!, 1e-9)
    }

    @Test
    fun `aller a un element inconnu ne bouge pas`() {
        val m = PreparationSetlist.preparer(
            listOf(ElementSetlist(cle = "a", type = "pause")), emptyMap(), emptyMap(), emptyMap(), emptyMap(),
        )
        val flux = FluxSetlist(m, ModePage())
        val etat = flux.ouvrir()
        assertEquals(etat, flux.appliquer(etat, Commande.AllerAElement("zz")).etat)
        assertEquals(Bords.FIN, flux.appliquer(etat, Commande.Suivante).bord)
        assertEquals(Bords.FIN, FluxSetlist(emptyList(), ModePage()).appliquer(null, Commande.Suivante).bord)
    }
}
