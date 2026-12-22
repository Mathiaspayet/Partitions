package fr.partitions.lecteur.ui.setlists

import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.BIG_BAND
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.CONCERT_DU_JOUR
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * L'état hors ligne des setlists (§12.11) sur les cas de DonneesEssai, et leurs écritures locales
 * (création, modification, duplication) : version locale incrémentée, JSON accepté par le NAS.
 */
@RunWith(AndroidJUnit4::class)
class EtatEtEnregistrementSetlistTest {
    private lateinit var essai: ConteneurEssai
    private lateinit var source: SourceBibliotheque
    private val conteneur get() = essai.conteneur

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(essai.conteneur)
        source = SourceBibliotheque(essai.conteneur)
    }

    @After
    fun fermer() = essai.fermer()

    private fun etat(uuid: String) = runBlocking { source.etatSetlist(uuid).first()!! }

    @Test
    fun `le concert du jour est pret hors ligne`() {
        val e = etat(CONCERT_DU_JOUR)
        assertEquals(
            listOf(Marque.PRETE, Marque.PRETE, Marque.AUCUNE, Marque.PRETE, Marque.AUCUNE, Marque.PRETE, Marque.RECUE),
            e.elements.map { it.marque },
        )
        assertTrue(e.prete)
        assertEquals(0, e.problemes)
        assertEquals("e1", e.premier?.cle)
        // Numéros des morceaux (pauses et textes ne comptent pas), titres et libellés de ma partie.
        assertEquals(listOf(1, 2, null, 3, null, 4, 5), e.elements.map { it.numero })
        assertEquals("Marche de Radetzky", e.elements[0].titre)
        assertEquals("Clarinette en Si♭ 1", e.elements[0].libelle)
        assertTrue(e.elements[0].enchainer)
        assertEquals("Entracte", e.elements[2].titre)
        assertEquals("Valse en la mineur (reçue)", e.elements[6].titre)
    }

    @Test
    fun `une partie pas encore telechargee est un probleme, le tacet n'en est pas un`() {
        val repetition = etat(uuid("setlist:repetition-jeudi"))
        assertEquals(listOf(Marque.PRETE, Marque.PRETE, Marque.A_TELECHARGER), repetition.elements.map { it.marque })
        assertFalse(repetition.prete)
        assertEquals(1, repetition.problemes)
        assertEquals(1, repetition.aTelecharger)
        val fete = etat(uuid("setlist:fete-musique"))
        assertEquals(listOf(Marque.PRETE, Marque.PRETE, Marque.TACET), fete.elements.map { it.marque })
        assertTrue(fete.prete)
    }

    @Test
    fun `pas de partie pour moi, oeuvre supprimee, recue sur une autre tablette`() = runBlocking {
        val d = DonneesSetlist(
            titre = "Essai", ensemble = BIG_BAND, type = "autre",
            elements = listOf(
                // Au big band, Camille joue du saxophone alto : la Marche de Radetzky n'a pas de partie pour elle.
                ElementSetlist("e1", "oeuvre", oeuvre = RADETZKY),
                ElementSetlist("e2", "oeuvre", oeuvre = uuid("oeuvre:inconnue")),
                ElementSetlist("e3", "fichier", import = uuid("import:ailleurs"), titre = "Reçue ailleurs"),
                ElementSetlist("e4", "oeuvre", oeuvre = uuid("oeuvre:maple-leaf")),
            ),
        )
        val uuid = conteneur.ecritures.creerSetlist(d).uuid
        val e = source.etatSetlist(uuid).first()!!
        assertEquals(listOf(Marque.PAS_DE_PARTIE, Marque.SUPPRIMEE, Marque.RECUE_AILLEURS, Marque.PRETE), e.elements.map { it.marque })
        assertEquals(3, e.problemes)
        assertEquals(0, e.aTelecharger)
        assertEquals("le premier morceau jouable", "e4", e.premier?.cle)
    }

    /** Les clés que le NAS accepte pour chaque type d'élément (serveur/bibliotheque/setlists.py). */
    private val clesNas = mapOf(
        "oeuvre" to setOf("cle", "type", "oeuvre", "note", "enchainer"),
        "pause" to setOf("cle", "type", "texte"),
        "texte" to setOf("cle", "type", "texte"),
        "fichier" to setOf("cle", "type", "import", "titre"),
    )

    private fun verifierPourLeNas(donnees: JsonObject) {
        val elements = donnees["elements"] as JsonArray
        for (e in elements) {
            val o = e.jsonObject
            val type = o.getValue("type").jsonPrimitive.content
            assertTrue("clés refusées par le NAS : ${o.keys}", clesNas.getValue(type).containsAll(o.keys))
            assertFalse("le NAS refuse les valeurs nulles dans un élément : $o", o.values.any { it is JsonNull })
        }
        assertTrue(donnees.getValue("titre").jsonPrimitive.content.isNotBlank())
    }

    @Test
    fun `creer une setlist hors ligne`() = runBlocking {
        var d = DonneesSetlist(titre = "  Bal du 14 juillet ", ensemble = DonneesEssai.HARMONIE, type = "concert", date = "2027-07-14", heure = "21:00")
        d = EditionSetlist.ajouterOeuvre(d, RADETZKY)
        d = EditionSetlist.ajouterPause(d)
        d = EditionSetlist.ajouterTexte(d, "Feu d'artifice")
        d = EditionSetlist.ajouterRecue(d, DonneesEssai.RECUE, "Valse en la mineur")
        val uuid = EnregistrementSetlist(conteneur).creer(d)
        val ligne = conteneur.depot.ligne(uuid)!!
        assertEquals(1L, ligne.versionLocale)
        assertTrue("à envoyer au NAS", ligne.enAttente)
        assertEquals("Bal du 14 juillet", ligne.donnees.getValue("titre").jsonPrimitive.content)
        assertEquals("la personne de la tablette en est propriétaire", CAMILLE, ligne.donnees.getValue("proprietaire").jsonPrimitive.content)
        verifierPourLeNas(ligne.donnees)
        val lue = conteneur.bibliotheque.setlist(uuid).first()!!
        assertEquals(4, lue.elements.size)
        assertEquals("nbMorceaux du socle : les œuvres seulement", 1, lue.resume.nbMorceaux)
    }

    @Test
    fun `modifier l'ordre, ajouter une pause, en gardant ce que la synchro a change entre-temps`() = runBlocking {
        val avant = conteneur.depot.ligne(CONCERT_DU_JOUR)!!
        val origine = conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!.donnees
        var brouillon = EditionSetlist.deplacer(origine, 1, 0)
        brouillon = EditionSetlist.ajouterPause(brouillon, "Buvette", apres = "e4")
        brouillon = EditionSetlist.enchainer(brouillon, "e1", false)
        // Pendant ce temps, le lieu a changé (synchro, ou autre écran).
        conteneur.ecritures.modifier(CONCERT_DU_JOUR, JsonObject(mapOf("lieu" to kotlinx.serialization.json.JsonPrimitive("Église Saint-Martin"))))
        val intermediaire = conteneur.depot.ligne(CONCERT_DU_JOUR)!!
        assertEquals(avant.versionLocale + 1, intermediaire.versionLocale)

        val resultat = EnregistrementSetlist(conteneur).modifier(CONCERT_DU_JOUR, origine, brouillon)
        assertEquals(CONCERT_DU_JOUR, resultat)
        val apres = conteneur.depot.ligne(CONCERT_DU_JOUR)!!
        assertEquals("chaque écriture incrémente la version locale", intermediaire.versionLocale + 1, apres.versionLocale)
        assertTrue(apres.enAttente)
        verifierPourLeNas(apres.donnees)
        val lue = conteneur.bibliotheque.setlist(CONCERT_DU_JOUR).first()!!
        assertEquals(listOf("e2", "e1", "e3", "e4", "e8", "e5", "e6", "e7"), lue.donnees.elements.map { it.cle })
        assertEquals("Buvette", lue.donnees.elements[4].texte)
        assertEquals(false, lue.donnees.elements[1].enchainer)
        assertEquals("le lieu changé entre-temps n'est pas écrasé", "Église Saint-Martin", lue.donnees.lieu)

        // Enregistrer sans rien changer n'écrit rien.
        val version = apres.versionLocale
        EnregistrementSetlist(conteneur).modifier(CONCERT_DU_JOUR, lue.donnees, lue.donnees)
        assertEquals(version, conteneur.depot.ligne(CONCERT_DU_JOUR)!!.versionLocale)
    }

    @Test
    fun `dupliquer, et une setlist supprimee pendant l'edition n'est pas perdue`() = runBlocking {
        val copie = EnregistrementSetlist(conteneur).dupliquer(CONCERT_DU_JOUR)
        assertNotNull(copie)
        val lue = conteneur.bibliotheque.setlist(copie!!).first()!!
        assertEquals("Concert de Noël (copie)", lue.resume.titre)
        assertEquals(7, lue.donnees.elements.size)
        assertEquals(CAMILLE, lue.donnees.proprietaire)
        verifierPourLeNas(conteneur.depot.ligne(copie)!!.donnees)
        assertEquals(null, EnregistrementSetlist(conteneur).dupliquer(uuid("setlist:inconnue")))

        val origine = lue.donnees
        conteneur.ecritures.supprimer(copie)
        val nouvelle = EnregistrementSetlist(conteneur).modifier(copie, origine, origine.copy(titre = "Concert de Noël bis"))
        assertNotEquals(copie, nouvelle)
        assertEquals("Concert de Noël bis", conteneur.bibliotheque.setlist(nouvelle).first()!!.resume.titre)
    }
}
