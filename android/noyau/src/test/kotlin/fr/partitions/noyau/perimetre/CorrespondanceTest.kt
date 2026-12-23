package fr.partitions.noyau.perimetre

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.bool
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Test

/** Rejoue contrats/correspondance.json (§7.1 et §7.2, égalités comprises). */
class CorrespondanceTest {
    private val contrat = Contrats.lire("correspondance.json")

    companion object {
        fun instrument(o: JsonObject) = Correspondance.Instrument(
            o["uuid"].str!!, o["transposition_defaut"].str ?: "", o["cle_defaut"].str ?: "", o["ordre"].int ?: 0,
            nom = o["nom"].str ?: "", groupe = o["groupe"].str ?: "", supprime = o["supprime"].bool ?: false,
        )

        fun partie(o: JsonObject) = Correspondance.Partie(
            uuid = o["uuid"].str!!, oeuvre = o["oeuvre"].str, type = o["type"].str ?: "partie",
            instrument = o["instrument"].str, transposition = o["transposition"].str ?: "", cle = o["cle"].str ?: "",
            pupitre = o["pupitre"].str ?: "", ordre = o["ordre"].int ?: 0, remplaceePar = o["remplacee_par"].str,
            supprime = o["supprime"].bool ?: false, libelle = o["libelle"].str ?: "", tonalite = o["tonalite"].str ?: "",
        )

        fun pupitre(o: JsonObject) = Correspondance.Pupitre(
            uuid = o["uuid"].str!!, ensemble = o["ensemble"].str, utilisateur = o["utilisateur"].str,
            instrument = o["instrument"].str, transposition = o["transposition"].str ?: "", cle = o["cle"].str ?: "",
            pupitre = o["pupitre"].str ?: "", principal = o["principal"].bool ?: false, supprime = o["supprime"].bool ?: false,
        )

        fun donnees(d: JsonObject, instruments: List<Correspondance.Instrument>) = Correspondance.Donnees(
            instruments = instruments + (d["instruments"]?.arr ?: emptyList<JsonElement>()).map { instrument(it.obj) },
            parties = (d["parties"]?.arr ?: emptyList<JsonElement>()).map { partie(it.obj) },
            pupitres = (d["pupitres"]?.arr ?: emptyList<JsonElement>()).map { pupitre(it.obj) },
            choix = (d["choix"]?.arr ?: emptyList<JsonElement>()).map {
                val c = it.obj
                Correspondance.Choix(c["utilisateur"].str, c["oeuvre"].str, c["ensemble"].str, c["partie"].str, c["supprime"].bool ?: false)
            },
            repertoires = (d["repertoires"]?.arr ?: emptyList<JsonElement>()).map {
                val r = it.obj
                Correspondance.Repertoire(r["ensemble"].str, r["oeuvre"].str, r["statut"].str ?: "actuel", r["supprime"].bool ?: false)
            },
        )
    }

    private val instruments = contrat["instruments"].arr.map { instrument(it.obj) }

    @Test
    fun correspond() {
        val cas = contrat["correspond"].arr
        check(cas.size >= 40)
        val parUuid = instruments.associateBy { it.uuid }
        for (c in cas) {
            val o = c.obj
            assertEquals(
                o["nom"].str,
                o["attendu"].bool,
                Correspondance.correspond(partie(o["partie"].obj), pupitre(o["pupitre"].obj), parUuid),
            )
        }
    }

    @Test
    fun maPartie() {
        val cas = contrat["ma_partie"].arr
        check(cas.size >= 30)
        var demandes = 0
        for (c in cas) {
            val o = c.obj
            val d = donnees(o["donnees"].obj, instruments)
            for (demande in o["demandes"].arr) {
                val q = demande.obj
                assertEquals(
                    "${o["nom"].str} / ${q["ensemble"].str}",
                    q["attendu"].str,
                    Correspondance.maPartie(d, q["utilisateur"].str!!, q["oeuvre"].str!!, q["ensemble"].str),
                )
                demandes++
            }
        }
        check(demandes > cas.size)
    }

    @Test
    fun pupitresCombines() {
        assertEquals(setOf("1", "2"), Correspondance.ensemblePupitres("1 & 2"))
        assertEquals(setOf("1", "2"), Correspondance.ensemblePupitres("I-II"))
        assertEquals(setOf("1", "2"), Correspondance.ensemblePupitres("1 et 2"))
        assertEquals(setOf("1"), Correspondance.ensemblePupitres("1st"))
        assertEquals(setOf("2"), Correspondance.ensemblePupitres("2e"))
        assertEquals(emptySet<String>(), Correspondance.ensemblePupitres("  "))
        // Comme int() en Python, même hors du plan de base (« 𝟏 » recopié d'un PDF) : jamais d'erreur pendant une synchro.
        assertEquals(setOf("1", "2"), Correspondance.ensemblePupitres("\uD835\uDFCF & \u0662"))
        assertEquals(Correspondance.COMBINE, Correspondance.categoriePupitre("1+2", "1"))
        assertEquals(Correspondance.AUTRE, Correspondance.categoriePupitre("1", "1 & 2"))
    }
}
