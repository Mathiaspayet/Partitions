package fr.partitions.lecteur.ui.setlists

import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/** L'édition d'une setlist sur la tablette (logique pure, sans écran). */
class EditionSetlistTest {
    private val base = DonneesSetlist(
        titre = "Concert de Noël",
        ensemble = "harmonie",
        type = "concert",
        date = "2026-12-21",
        heure = "20:30",
        lieu = "Salle des fêtes",
        elements = listOf(
            ElementSetlist("e1", "oeuvre", oeuvre = "radetzky", enchainer = true),
            ElementSetlist("e2", "oeuvre", oeuvre = "danube"),
            ElementSetlist("e3", "pause", texte = "Entracte"),
            ElementSetlist("e4", "oeuvre", oeuvre = "carmen"),
        ),
    )

    private fun cles(d: DonneesSetlist) = d.elements.map { it.cle }

    @Test
    fun `une cle neuve n'est jamais reutilisee`() {
        assertEquals("e5", EditionSetlist.nouvelleCle(base.elements))
        assertEquals("e1", EditionSetlist.nouvelleCle(emptyList()))
        // Même après avoir retiré le dernier : pas de « e4 » réutilisé tant qu'il reste un numéro plus grand.
        val sansE2 = EditionSetlist.retirer(base, "e2")
        assertEquals("e5", EditionSetlist.nouvelleCle(sansE2.elements))
        // Des clés venues du site (autres formes) ne gênent pas.
        assertEquals("e1", EditionSetlist.nouvelleCle(listOf(ElementSetlist("a", "pause"), ElementSetlist("x9", "pause"))))
    }

    @Test
    fun `ajouter a la fin ou juste apres l'element choisi`() {
        val fin = EditionSetlist.ajouterOeuvre(base, "ode")
        assertEquals(listOf("e1", "e2", "e3", "e4", "e5"), cles(fin))
        assertEquals(ElementSetlist("e5", "oeuvre", oeuvre = "ode"), fin.elements.last())
        val apres = EditionSetlist.ajouterOeuvre(base, "ode", apres = "e1")
        assertEquals(listOf("e1", "e5", "e2", "e3", "e4"), cles(apres))
        // Clé inconnue : à la fin.
        assertEquals("e5", EditionSetlist.ajouterOeuvre(base, "ode", apres = "zz").elements.last().cle)
    }

    @Test
    fun `pause, texte et partition recue`() {
        val pause = EditionSetlist.ajouterPause(base, "  ", apres = "e2").elements[2]
        assertEquals(ElementSetlist("e5", "pause"), pause)
        assertNull("pause sans texte : rien d'écrit (le lecteur affiche « Pause »)", pause.texte)
        assertEquals("Entracte", EditionSetlist.ajouterPause(base, " Entracte ").elements.last().texte)
        assertSame("un texte vide n'est pas ajouté", base, EditionSetlist.ajouterTexte(base, "   "))
        assertEquals("Présentation", EditionSetlist.ajouterTexte(base, "Présentation").elements.last().texte)
        val recue = EditionSetlist.ajouterRecue(base, "import-1", " Valse en la mineur ").elements.last()
        assertEquals(ElementSetlist("e5", "fichier", import = "import-1", titre = "Valse en la mineur"), recue)
        // Longueurs bornées comme le NAS.
        assertEquals(EditionSetlist.MAX_PAUSE, EditionSetlist.ajouterPause(base, "x".repeat(400)).elements.last().texte!!.length)
        assertEquals(EditionSetlist.MAX_TEXTE, EditionSetlist.ajouterTexte(base, "x".repeat(2000)).elements.last().texte!!.length)
    }

    @Test
    fun `retirer, deplacer, enchainer et noter`() {
        assertEquals(listOf("e1", "e3", "e4"), cles(EditionSetlist.retirer(base, "e2")))
        assertEquals(listOf("e2", "e3", "e1", "e4"), cles(EditionSetlist.deplacer(base, 0, 2)))
        assertEquals(listOf("e4", "e1", "e2", "e3"), cles(EditionSetlist.deplacer(base, 3, 0)))
        assertEquals("au-delà de la fin : à la fin", listOf("e2", "e3", "e4", "e1"), cles(EditionSetlist.deplacer(base, 0, 99)))
        assertSame(base, EditionSetlist.deplacer(base, 7, 0))
        assertSame(base, EditionSetlist.deplacer(base, 1, 1))

        assertEquals(false, EditionSetlist.enchainer(base, "e1", false).elements[0].enchainer)
        assertEquals(true, EditionSetlist.enchainer(base, "e2", true).elements[1].enchainer)
        assertNull("pas d'« enchaîner » sur une pause", EditionSetlist.enchainer(base, "e3", true).elements[2].enchainer)

        assertEquals("reprise au signe", EditionSetlist.modifierNote(base, "e2", " reprise au signe ").elements[1].note)
        assertEquals(EditionSetlist.MAX_NOTE, EditionSetlist.modifierNote(base, "e2", "n".repeat(900)).elements[1].note!!.length)
        assertEquals("Buvette", EditionSetlist.modifierTexte(base, "e3", "Buvette").elements[2].texte)
        assertNull(EditionSetlist.modifierTexte(base, "e3", "").elements[2].texte)
        val avecTexte = EditionSetlist.ajouterTexte(base, "Présentation")
        assertEquals("un texte vidé garde son ancienne valeur", "Présentation", EditionSetlist.modifierTexte(avecTexte, "e5", " ").elements[4].texte)
    }

    @Test
    fun `dupliquer garde tout et change le titre et la proprietaire`() {
        val copie = EditionSetlist.dupliquer(base.copy(proprietaire = "sacha"), "camille")
        assertEquals("Concert de Noël (copie)", copie.titre)
        assertEquals("camille", copie.proprietaire)
        assertEquals(base.elements, copie.elements)
        assertEquals(base.date, copie.date)
        assertEquals(base.ensemble, copie.ensemble)
        val long = EditionSetlist.dupliquer(base.copy(titre = "t".repeat(200)), "camille")
        assertEquals(EditionSetlist.MAX_TITRE, long.titre.length)
        assertTrue(long.titre.endsWith(" (copie)"))
        assertEquals("Setlist (copie)", EditionSetlist.dupliquer(base.copy(titre = " "), null).titre)
    }

    @Test
    fun `dates et heures tapees a la main`() {
        val jour = LocalDate.of(2026, 12, 21)
        assertEquals(Saisie.Valide("2026-12-24"), EditionSetlist.lireDate("24/12/2026", jour))
        assertEquals(Saisie.Valide("2026-12-24"), EditionSetlist.lireDate(" 24-12-2026 ", jour))
        assertEquals(Saisie.Valide("2026-12-24"), EditionSetlist.lireDate("2026-12-24", jour))
        assertEquals(Saisie.Valide("2026-12-24"), EditionSetlist.lireDate("24/12", jour))
        assertEquals("date passée sans année : l'an prochain", Saisie.Valide("2027-06-21"), EditionSetlist.lireDate("21/6", jour))
        assertEquals(Saisie.Valide("2027-01-03"), EditionSetlist.lireDate("3/1", jour))
        assertEquals(Saisie.Valide(null), EditionSetlist.lireDate("", jour))
        assertEquals(Saisie.Invalide, EditionSetlist.lireDate("31/02/2027", jour))
        assertEquals(Saisie.Invalide, EditionSetlist.lireDate("demain", jour))
        assertEquals("21/12/2026", EditionSetlist.texteDate("2026-12-21"))
        assertEquals("", EditionSetlist.texteDate(null))

        assertEquals(Saisie.Valide("20:30"), EditionSetlist.lireHeure("20:30"))
        assertEquals(Saisie.Valide("20:30"), EditionSetlist.lireHeure("20h30"))
        assertEquals(Saisie.Valide("20:30"), EditionSetlist.lireHeure("20 h 30"))
        assertEquals(Saisie.Valide("20:00"), EditionSetlist.lireHeure("20h"))
        assertEquals(Saisie.Valide("09:05"), EditionSetlist.lireHeure("9.05"))
        assertEquals(Saisie.Valide(null), EditionSetlist.lireHeure(" "))
        assertEquals(Saisie.Invalide, EditionSetlist.lireHeure("25:00"))
        assertEquals(Saisie.Invalide, EditionSetlist.lireHeure("le soir"))
    }

    @Test
    fun `ce qui empeche d'enregistrer`() {
        assertEquals(emptyList<ProblemeSetlist>(), EditionSetlist.problemes(base))
        assertEquals(listOf(ProblemeSetlist.TITRE_VIDE), EditionSetlist.problemes(base.copy(titre = "  ")))
        val trop = base.copy(elements = (1..501).map { ElementSetlist("e$it", "pause") })
        assertEquals(listOf(ProblemeSetlist.TROP_D_ELEMENTS), EditionSetlist.problemes(trop))
        // On ne peut pas dépasser 500 en ajoutant.
        val plein = base.copy(elements = (1..500).map { ElementSetlist("e$it", "pause") })
        assertSame(plein, EditionSetlist.ajouterOeuvre(plein, "ode"))
    }

    @Test
    fun `seuls les champs changes dans l'ecran ecrasent la version actuelle`() {
        val brouillon = EditionSetlist.ajouterPause(base.copy(titre = "Concert de Noël 2026 "), "Buvette")
        assertEquals(setOf("titre", "elements"), EditionSetlist.champsModifies(base, brouillon))
        // Pendant l'édition, une synchro a changé le lieu et l'heure sur le NAS.
        val actuelle = base.copy(lieu = "Église Saint-Martin", heure = "20:00")
        val fusion = EditionSetlist.fusionner(actuelle, base, brouillon)
        assertEquals("Concert de Noël 2026", fusion.titre)
        assertEquals("Église Saint-Martin", fusion.lieu)
        assertEquals("20:00", fusion.heure)
        assertEquals(brouillon.elements, fusion.elements)
        // Rien changé : la version actuelle telle quelle.
        assertEquals(actuelle, EditionSetlist.fusionner(actuelle, base, base))
    }
}
