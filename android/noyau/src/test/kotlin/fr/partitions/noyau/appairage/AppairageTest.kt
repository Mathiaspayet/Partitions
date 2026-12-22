package fr.partitions.noyau.appairage

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.bool
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Rejoue contrats/adresses.json et contrats/appairage.json. */
class AppairageTest {
    @Test
    fun politiqueDesAdresses() {
        val contrat = Contrats.lire("adresses.json")
        val cas = contrat["politique"].arr
        check(cas.size > 40)
        for (c in cas) {
            assertEquals(c.obj["nom"].str, c.obj["attendu"].bool, PolitiqueAdresses.estAutorisee(c.obj["entree"].str))
        }
        for (c in contrat["normalisation"].arr) {
            assertEquals(c.obj["nom"].str, c.obj["attendu"].str, PolitiqueAdresses.normaliser(c.obj["entree"].str))
        }
    }

    @Test
    fun codes() {
        val contrat = Contrats.lire("appairage.json")
        for (c in contrat["codes"].arr) {
            assertEquals(c.obj["nom"].str, c.obj["attendu"].str, Appairage.normaliserCode(c.obj["entree"].str))
        }
        for (c in contrat["empreintes_code"].arr) {
            val code = c.obj["entree"].str!!
            assertEquals(c.obj["attendu"].obj["affiche"].str, Appairage.afficherCode(code))
            assertEquals(c.obj["attendu"].obj["empreinte"].str, Appairage.empreinte(code))
        }
    }

    @Test
    fun codesADistance() {
        val contrat = Contrats.lire("appairage.json")
        val cas = contrat["codes_distants"].arr
        check(cas.size > 8)
        for (c in cas) {
            assertEquals(c.obj["nom"].str, c.obj["attendu"].str, Appairage.normaliserCodeDistant(c.obj["entree"].str))
        }
        // Un texte n'est jamais les deux codes à la fois : 8 caractères ou 16.
        for (c in contrat["codes"].arr + cas) {
            val texte = c.obj["entree"].str
            assertTrue(c.obj["nom"].str, Appairage.normaliserCode(texte) == null || Appairage.normaliserCodeDistant(texte) == null)
        }
        assertNull(Appairage.normaliserCodeDistant(null))
        for (c in contrat["empreintes_code_distant"].arr) {
            val code = c.obj["entree"].str!!
            assertEquals(c.obj["attendu"].obj["affiche"].str, Appairage.afficherCode(code))
            assertEquals(c.obj["attendu"].obj["empreinte"].str, Appairage.empreinte(code))
        }
    }

    /** L'ordre des essais, et ce qui part où : le code à distance jamais en http (§6.6). */
    @Test
    fun essaisDAppairage() {
        val cas = Contrats.lire("appairage.json")["essais"].arr
        check(cas.size >= 8)
        for (c in cas) {
            val entree = c.obj["entree"].obj
            val code = entree["code"].str
            val distant = entree["code_distant"].str
            val essais = Appairage.essais(code, distant, entree["adresses"].arr.map { it.str!! })
            assertEquals(
                c.obj["nom"].str,
                c.obj["attendu"].arr.map { Appairage.Essai(it.obj["adresse"].str!!, it.obj["code"].str!!) },
                essais,
            )
            if (distant != null) {
                for (e in essais) assertEquals(c.obj["nom"].str, PolitiqueAdresses.estHttps(e.adresse), e.code == distant)
            }
        }
        // Une adresse écrite autrement, ou illisible, n'est jamais prise pour une adresse https.
        val distant = "ABCDEFGHJKMNPQRS"
        val piegees = listOf("HTTP://192.168.1.10:8050", "http://https.exemple.fr", "https:/partitions.exemple.fr", "https://", "http://192.168.1.10/https://x")
        assertEquals(piegees.map { Appairage.Essai(it, "K7QM4XZP") }, Appairage.essais("K7QM4XZP", distant, piegees))
        assertEquals(listOf(Appairage.Essai("HTTPS://partitions.exemple.fr", distant)), Appairage.essais(null, distant, piegees + "HTTPS://partitions.exemple.fr"))
    }

    @Test
    fun liensDuQrCode() {
        val contrat = Contrats.lire("appairage.json")
        for (c in contrat["qr"].arr) {
            val entree = c.obj["entree"].obj
            assertEquals(
                c.obj["nom"].str,
                c.obj["attendu"].str,
                Appairage.lienQr(entree["code"].str!!, entree["adresses"].arr.map { it.str!! }, entree["code_distant"].str),
            )
        }
        for (c in contrat["liens"].arr) {
            val attendu = c.obj["attendu"].obj
            val obtenu = Appairage.lireLienQr(c.obj["entree"].str)
            if ("erreur" in attendu) {
                assertEquals(c.obj["nom"].str, Appairage.LectureLien.Invalide(attendu["erreur"].str!!), obtenu)
            } else {
                assertEquals(
                    c.obj["nom"].str,
                    Appairage.LectureLien.Valide(
                        attendu["code"].str!!,
                        attendu["code_distant"].str,
                        attendu["adresses"].arr.map { it.str!! },
                        attendu["refusees"].arr.map { it.str!! },
                    ),
                    obtenu,
                )
            }
        }
    }

    @Test
    fun preuveDIdentite() {
        val contrat = Contrats.lire("appairage.json")
        for (c in contrat["preuves"].arr) {
            val entree = c.obj["entree"].obj
            val attendu = c.obj["attendu"].obj
            val empreinte = Appairage.empreinte(entree["jeton"].str!!)
            assertEquals(attendu["empreinte_jeton"].str, empreinte)
            assertEquals(attendu["preuve"].str, Appairage.preuveIdentite(empreinte, entree["defi"].str!!))
            assertTrue(Appairage.preuveConcorde(attendu["preuve"].str, empreinte, entree["defi"].str!!))
            assertFalse(Appairage.preuveConcorde(attendu["preuve"].str!!.reversed(), empreinte, entree["defi"].str!!))
        }
        for (c in contrat["defis_invalides"].arr) {
            assertNull(c.obj["nom"].str, Appairage.decoderDefi(c.obj["entree"].str))
            assertFalse(Appairage.preuveConcorde("00", "ab", c.obj["entree"].str!!))
        }
        // Un défi neuf est toujours bien formé.
        repeat(20) { assertTrue(Appairage.decoderDefi(Appairage.nouveauDefi()) != null) }
    }
}
