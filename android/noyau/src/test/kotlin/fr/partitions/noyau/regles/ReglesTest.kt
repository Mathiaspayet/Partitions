package fr.partitions.noyau.regles

import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.estNul
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import org.junit.Assert.assertEquals
import org.junit.Assert.fail
import org.junit.Test
import java.util.UUID

/** Rejoue contrats/uuid.json, contrats/ordre_lecture.json et contrats/libelles.json. */
class ReglesTest {
    @Test
    fun uuidDeterministes() {
        val contrat = Contrats.lire("uuid.json")
        val espaces = contrat["espaces"].obj
        assertEquals(espaces["favori"].str, Identifiants.ESPACE_FAVORI.toString())
        assertEquals(espaces["choix_partie"].str, Identifiants.ESPACE_CHOIX.toString())
        assertEquals(espaces["lecture"].str, Identifiants.ESPACE_LECTURE.toString())
        assertEquals(espaces["morceau_archive"].str, Identifiants.ESPACE_MORCEAU_ARCHIVE.toString())
        // Les espaces eux-mêmes : uuid5(NAMESPACE_URL, « https://partitions.invalid/espaces/<nom> »).
        val namespaceUrl = UUID.fromString("6ba7b811-9dad-11d1-80b4-00c04fd430c8")
        for (nom in espaces.keys) {
            assertEquals(espaces[nom].str, Identifiants.uuid5(namespaceUrl, "https://partitions.invalid/espaces/$nom").toString())
        }
        val vecteurs = contrat["vecteurs"].arr
        check(vecteurs.size >= 7)
        assertEquals("chaque espace a au moins un vecteur", espaces.keys, vecteurs.map { it.obj["espace"].str!! }.toSet())
        for (v in vecteurs) {
            val entree = v.obj["entree"].obj
            val obtenu = when (v.obj["espace"].str) {
                "favori" -> Identifiants.favori(entree["utilisateur"].str!!, entree["oeuvre"].str!!)
                "choix_partie" -> Identifiants.choixPartie(entree["utilisateur"].str!!, entree["oeuvre"].str!!, entree["ensemble"].str)
                "lecture" -> Identifiants.lecture(entree["utilisateur"].str!!, entree["partie"].str!!)
                "morceau_archive" -> Identifiants.morceauArchive(entree["utilisateur"].str!!, entree["ensemble"].str!!, entree["oeuvre"].str!!)
                else -> error("espace inconnu")
            }
            assertEquals(v.toString(), v.obj["uuid"].str, obtenu)
        }
    }

    @Test
    fun ordreDeLecture() {
        val contrat = Contrats.lire("ordre_lecture.json")
        assertEquals(contrat["nombre_max_positions"].int, OrdreLecture.NOMBRE_MAX_POSITIONS)
        for (cas in contrat["lire"].arr) {
            val c = cas.obj
            val attendu = if (c["attendu"].estNul) null else c["attendu"].arr.map { it.int }
            assertEquals("lire(${c["texte"].str})", attendu, OrdreLecture.lire(c["texte"].str, c["nb_pages"].int!!))
        }
        for (cas in contrat["erreurs"].arr) {
            val c = cas.obj
            try {
                OrdreLecture.lire(c["texte"].str, c["nb_pages"].int!!)
                fail("Erreur attendue pour ${c["texte"].str}")
            } catch (e: OrdreLecture.Erreur) {
                assertEquals(c["texte"].str, c["code"].str, e.code)
                check(!e.message.isNullOrBlank())
            }
        }
        for (cas in contrat["ecrire"].arr) {
            val c = cas.obj
            val positions = if (c["positions"].estNul) null else c["positions"].arr.map { it.int!! }
            assertEquals(c["attendu"].str, OrdreLecture.ecrire(positions))
            // Aller-retour : ce qui est écrit se relit à l'identique.
            if (!positions.isNullOrEmpty()) {
                assertEquals(positions, OrdreLecture.lire(OrdreLecture.ecrire(positions), positions.max() + 1))
            }
        }
    }

    @Test
    fun libelles() {
        val contrat = Contrats.lire("libelles.json")
        assertEquals(contrat["transpositions"].obj.mapValues { it.value.str }, Libelles.NOMS_TRANSPOSITION)
        assertEquals(contrat["cles"].obj.mapValues { it.value.str }, Libelles.NOMS_CLE)
        assertEquals(contrat["types"].obj.mapValues { it.value.str }, Libelles.NOMS_TYPE)
        for (cas in contrat["cas"].arr) {
            val p = cas.obj["partie"].obj
            val i = cas.obj["instrument"]
            val instrument = if (i.estNul) null else Libelles.InstrumentLibelle(i.obj["nom"].str!!, i.obj["cle_defaut"].str ?: "")
            assertEquals(
                cas.toString(),
                cas.obj["attendu"].str,
                Libelles.libelleAuto(p["type"].str, p["transposition"].str, p["cle"].str, p["pupitre"].str, p["tonalite"].str, instrument),
            )
        }
    }
}
