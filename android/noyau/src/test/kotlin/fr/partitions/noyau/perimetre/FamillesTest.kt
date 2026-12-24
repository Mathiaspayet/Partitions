package fr.partitions.noyau.perimetre

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.bool
import fr.partitions.noyau.estNul
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Rejoue contrats/familles.json (§7.4), comme bibliotheque/tests/test_familles.py. */
class FamillesTest {
    private val contrat = Contrats.lire("familles.json")
    private val instruments = contrat["instruments"].arr.map { CorrespondanceTest.instrument(it.obj) }.associateBy { it.uuid }

    private fun cas(nom: String, minimum: Int) = contrat[nom].arr.map { it.obj }.also { assertTrue("$nom : ${it.size} cas", it.size >= minimum) }

    @Test
    fun `noms courts d'une famille`() {
        for (c in cas("noms_courts", 8)) assertEquals(c["attendu"].str, Familles.nomCourt(instruments.getValue(c["instrument"].str!!), instruments))
    }

    @Test
    fun `un instrument a la corbeille ne bloque pas les noms courts`() {
        val autre = Correspondance.Instrument("x", nom = "Bari", groupe = "Saxophones", ordre = 1)
        val alto = instruments.values.single { it.nom == "Saxophone alto" }
        assertEquals("Saxophone alto", Familles.nomCourt(alto, instruments + ("x" to autre)))
        assertEquals("Alto", Familles.nomCourt(alto, instruments + ("x" to autre.copy(supprime = true))))
    }

    @Test
    fun `familles proposees dans le selecteur`() {
        for (c in cas("groupes_presents", 3)) {
            val parties = c["parties"].arr.map { CorrespondanceTest.partie(it.obj) }
            assertEquals(c["nom"].str, c["attendu"].arr.map { it.str }, Familles.groupesPresents(parties, instruments))
        }
    }

    @Test
    fun `mes familles dans une formation`() {
        for (c in cas("mes_groupes", 6)) {
            val pupitres = c["pupitres"].arr.map { CorrespondanceTest.pupitre(it.obj) }
            assertEquals(c["nom"].str, c["attendu"].arr.map { it.str }, Familles.mesGroupes(pupitres, instruments, c["utilisateur"].str!!, c["ensemble"].str))
        }
    }

    @Test
    fun `mes instruments, le principal d'abord`() {
        for (c in cas("mes_instruments", 3)) {
            val pupitres = c["pupitres"].arr.map { CorrespondanceTest.pupitre(it.obj) }
            for (liste in listOf(pupitres, pupitres.reversed())) {
                assertEquals(c["nom"].str, c["attendu"].arr.map { it.str }, Familles.mesInstruments(liste, instruments, c["utilisateur"].str!!, c["ensemble"].str))
            }
        }
    }

    @Test
    fun `choix du selecteur, retenu sur l'appareil`() {
        for (c in cas("groupes_choisis", 6)) {
            val attendu = if (c["attendu"].estNul) null else c["attendu"].arr.map { it.str }
            assertEquals(c["nom"].str, attendu, Familles.groupesChoisis(c["choix"].str, c["miens"].arr.map { it.str!! }, c["presents"].arr.map { it.str!! }))
        }
    }

    @Test
    fun `parties montrees, dans n'importe quel ordre de depart`() {
        for (c in cas("parties_montrees", 30)) {
            val parties = c["parties"].arr.map { CorrespondanceTest.partie(it.obj) }
            val groupes = if (c["groupes"].estNul) null else c["groupes"].arr.map { it.str!! }
            val miens = c["mes_instruments"]?.arr.orEmpty().map { it.str!! }
            val a = c["attendu"].obj
            val attendu = Familles.Montrees(
                maPartie = a["ma_partie"].str,
                parties = a["parties"].arr.map { Familles.PartieMontree(it.obj["uuid"].str!!, it.obj["libelle"].str!!, it.obj["mienne"].bool!!) },
                total = a["total"].int!!,
            )
            for (liste in listOf(parties, parties.reversed())) {
                assertEquals(c["nom"].str, attendu, Familles.partiesMontrees(liste, instruments, groupes, c["ma_partie"].str, miens))
            }
        }
    }
}
