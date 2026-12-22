package fr.partitions.lecteur.ui.setlists

import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist
import java.time.LocalDate
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.time.format.ResolverStyle

/**
 * Les règles d'édition d'une setlist sur la tablette (§5.4, §12.11), sans interface ni base : on
 * part d'un brouillon ([DonneesSetlist]) et chaque action rend un NOUVEAU brouillon. L'écran
 * d'édition garde le brouillon en mémoire ; « Enregistrer » l'écrit par l'API d'écriture locale
 * (voir [EnregistrementSetlist]).
 *
 * Contraintes du NAS respectées ici (bibliotheque/setlists.py, valider_elements) :
 * - chaque élément a une `cle` unique dans la setlist (« e1 », « e2 »…) ;
 * - un élément ne porte que les champs de son type : oeuvre (oeuvre, note, enchainer), pause
 *   (texte, facultatif), texte (texte, obligatoire), fichier (import, titre) ;
 * - au plus 500 éléments ; textes bornés (note 500, pause 200, texte 1 000, titre 200).
 */
object EditionSetlist {
    const val MAX_ELEMENTS = 500
    const val MAX_TITRE = 200
    const val MAX_LIEU = 200
    const val MAX_NOTES = 10_000
    const val MAX_NOTE = 500
    const val MAX_PAUSE = 200
    const val MAX_TEXTE = 1_000

    /** Types de setlist (§4.1), dans l'ordre où l'écran les propose. */
    val TYPES = listOf("concert", "repetition", "autre")

    private val CLE_NUMEROTEE = Regex("^e(\\d{1,9})$")

    /** Une clé neuve : « e » suivi du plus grand numéro déjà pris + 1 (jamais une clé réutilisée). */
    fun nouvelleCle(elements: List<ElementSetlist>): String {
        val prises = elements.map { it.cle }.toSet()
        var numero = (elements.mapNotNull { CLE_NUMEROTEE.matchEntire(it.cle)?.groupValues?.get(1)?.toIntOrNull() }.maxOrNull() ?: 0) + 1
        while ("e$numero" in prises) numero++
        return "e$numero"
    }

    /** Insère `element` juste après l'élément `apres` (à la fin si `apres` est null ou inconnu). */
    private fun inserer(d: DonneesSetlist, element: ElementSetlist, apres: String?): DonneesSetlist {
        if (d.elements.size >= MAX_ELEMENTS) return d
        val index = d.elements.indexOfFirst { it.cle == apres }
        val liste = d.elements.toMutableList()
        if (index < 0) liste.add(element) else liste.add(index + 1, element)
        return d.copy(elements = liste)
    }

    /** Ajoute un morceau (une œuvre de la bibliothèque locale). */
    fun ajouterOeuvre(d: DonneesSetlist, oeuvre: String, apres: String? = null): DonneesSetlist =
        inserer(d, ElementSetlist(cle = nouvelleCle(d.elements), type = "oeuvre", oeuvre = oeuvre), apres)

    /** Ajoute une partition reçue sur la tablette, pas encore rangée (élément « fichier »). */
    fun ajouterRecue(d: DonneesSetlist, import: String, titre: String, apres: String? = null): DonneesSetlist =
        inserer(d, ElementSetlist(cle = nouvelleCle(d.elements), type = "fichier", import = import, titre = titre.trim().take(MAX_TITRE)), apres)

    /** Insère une pause (« Entracte »…) ; sans texte, le lecteur affiche « Pause ». */
    fun ajouterPause(d: DonneesSetlist, texte: String = "", apres: String? = null): DonneesSetlist {
        val t = texte.trim().take(MAX_PAUSE)
        return inserer(d, ElementSetlist(cle = nouvelleCle(d.elements), type = "pause", texte = t.ifEmpty { null }), apres)
    }

    /** Insère un texte (« Présentation des musiciens ») ; un texte vide n'est pas ajouté. */
    fun ajouterTexte(d: DonneesSetlist, texte: String, apres: String? = null): DonneesSetlist {
        val t = texte.trim().take(MAX_TEXTE)
        if (t.isEmpty()) return d
        return inserer(d, ElementSetlist(cle = nouvelleCle(d.elements), type = "texte", texte = t), apres)
    }

    fun retirer(d: DonneesSetlist, cle: String): DonneesSetlist = d.copy(elements = d.elements.filterNot { it.cle == cle })

    /** Déplace l'élément de la position `de` à la position `vers` (glisser, ou boutons monter/descendre). */
    fun deplacer(d: DonneesSetlist, de: Int, vers: Int): DonneesSetlist {
        if (de !in d.elements.indices) return d
        val cible = vers.coerceIn(0, d.elements.lastIndex)
        if (cible == de) return d
        val liste = d.elements.toMutableList()
        val element = liste.removeAt(de)
        liste.add(cible, element)
        return d.copy(elements = liste)
    }

    private fun changer(d: DonneesSetlist, cle: String, transformation: (ElementSetlist) -> ElementSetlist) =
        d.copy(elements = d.elements.map { if (it.cle == cle) transformation(it) else it })

    /** Coche ou décoche « enchaîner » (le lecteur affiche « → enchaîner » à la fin du morceau). */
    fun enchainer(d: DonneesSetlist, cle: String, valeur: Boolean): DonneesSetlist =
        changer(d, cle) { if (it.type == "oeuvre") it.copy(enchainer = valeur) else it }

    /** La note d'un morceau (« reprise au signe », « solo de Sacha »). */
    fun modifierNote(d: DonneesSetlist, cle: String, note: String): DonneesSetlist =
        changer(d, cle) { if (it.type == "oeuvre") it.copy(note = note.trim().take(MAX_NOTE)) else it }

    /** Le texte d'une pause ou d'un texte ; un texte vidé garde son ancienne valeur (champ obligatoire). */
    fun modifierTexte(d: DonneesSetlist, cle: String, texte: String): DonneesSetlist = changer(d, cle) {
        val t = texte.trim()
        when (it.type) {
            "pause" -> it.copy(texte = t.take(MAX_PAUSE).ifEmpty { null })
            "texte" -> if (t.isEmpty()) it else it.copy(texte = t.take(MAX_TEXTE))
            else -> it
        }
    }

    /**
     * La copie d'une setlist (« Dupliquer ») : tout est gardé (formation, date, lieu, éléments),
     * le titre reçoit « (copie) » et la personne de la tablette en devient propriétaire.
     */
    fun dupliquer(d: DonneesSetlist, proprietaire: String?, suffixe: String = " (copie)"): DonneesSetlist {
        val base = d.titre.trim().ifEmpty { "Setlist" }
        return d.copy(titre = (base.take(MAX_TITRE - suffixe.length) + suffixe), proprietaire = proprietaire)
    }

    // ------------------------------------------------------------------------------------------
    // Champs du formulaire
    // ------------------------------------------------------------------------------------------

    private val FORMATS_DATE = listOf("d/M/uuuu", "d-M-uuuu", "d.M.uuuu", "uuuu-M-d").map { DateTimeFormatter.ofPattern(it).withResolverStyle(ResolverStyle.STRICT) }
    private val SANS_ANNEE = Regex("^(\\d{1,2})[/.-](\\d{1,2})$")
    private val HEURE = Regex("^(\\d{1,2})\\s*[:hH.]\\s*(\\d{0,2})$")

    /**
     * Lit une date tapée par la personne : « 21/12/2026 », « 21-12-2026 », « 2026-12-21 », ou
     * « 21/12 » (l'année de `aujourdHui`, ou la suivante si la date est déjà passée). Rend la date
     * au format du NAS (AAAA-MM-JJ), null pour un champ vide, ou [Invalide] si elle est illisible.
     */
    fun lireDate(texte: String, aujourdHui: LocalDate): Saisie<String?> {
        val t = texte.trim()
        if (t.isEmpty()) return Saisie.Valide(null)
        for (format in FORMATS_DATE) {
            val date = runCatching { LocalDate.parse(t, format) }.getOrNull()
            if (date != null && date.year in 1900..2200) return Saisie.Valide(date.toString())
        }
        SANS_ANNEE.matchEntire(t)?.let { m ->
            val jour = m.groupValues[1].toInt()
            val mois = m.groupValues[2].toInt()
            val date = runCatching { LocalDate.of(aujourdHui.year, mois, jour) }.getOrNull() ?: return Saisie.Invalide
            return Saisie.Valide((if (date.isBefore(aujourdHui)) date.plusYears(1) else date).toString())
        }
        return Saisie.Invalide
    }

    /** Lit une heure : « 20:30 », « 20h30 », « 20 h 30 », « 20h » → « 20:30 » / « 20:00 » ; vide → null. */
    fun lireHeure(texte: String): Saisie<String?> {
        val t = texte.trim()
        if (t.isEmpty()) return Saisie.Valide(null)
        val m = HEURE.matchEntire(t) ?: return Saisie.Invalide
        val heures = m.groupValues[1].toInt()
        val minutes = m.groupValues[2].ifEmpty { "0" }.toInt()
        if (heures > 23 || minutes > 59) return Saisie.Invalide
        return Saisie.Valide(LocalTime.of(heures, minutes).toString())
    }

    /** Date du NAS (AAAA-MM-JJ) → texte du formulaire (JJ/MM/AAAA). */
    fun texteDate(date: String?): String =
        date?.let { runCatching { LocalDate.parse(it.take(10)) }.getOrNull() }?.format(DateTimeFormatter.ofPattern("dd/MM/uuuu")) ?: ""

    /** Les problèmes qui empêchent d'enregistrer (aucun : la liste est vide). */
    fun problemes(d: DonneesSetlist): List<ProblemeSetlist> = buildList {
        if (d.titre.isBlank()) add(ProblemeSetlist.TITRE_VIDE)
        if (d.elements.size > MAX_ELEMENTS) add(ProblemeSetlist.TROP_D_ELEMENTS)
    }

    // ------------------------------------------------------------------------------------------
    // Enregistrement d'une modification : seuls les champs changés dans l'écran sont repris
    // ------------------------------------------------------------------------------------------

    /** Les champs (noms du NAS) que la personne a changés entre `origine` et `brouillon`. */
    fun champsModifies(origine: DonneesSetlist, brouillon: DonneesSetlist): Set<String> = buildSet {
        if (origine.titre != brouillon.titre) add("titre")
        if (origine.ensemble != brouillon.ensemble) add("ensemble")
        if (origine.type != brouillon.type) add("type")
        if (origine.date != brouillon.date) add("date")
        if (origine.heure != brouillon.heure) add("heure")
        if (origine.lieu != brouillon.lieu) add("lieu")
        if (origine.notes != brouillon.notes) add("notes")
        if (origine.elements != brouillon.elements) add("elements")
    }

    /**
     * La version à écrire : la setlist ACTUELLE de la base (elle a pu changer pendant l'édition, par
     * une synchro) à laquelle on applique seulement les champs changés dans l'écran. Ainsi une
     * modification faite ailleurs sur un autre champ (le lieu changé sur le NAS) n'est pas écrasée.
     */
    fun fusionner(actuelle: DonneesSetlist, origine: DonneesSetlist, brouillon: DonneesSetlist): DonneesSetlist {
        val champs = champsModifies(origine, brouillon)
        var r = actuelle
        if ("titre" in champs) r = r.copy(titre = brouillon.titre.trim())
        if ("ensemble" in champs) r = r.copy(ensemble = brouillon.ensemble)
        if ("type" in champs) r = r.copy(type = brouillon.type)
        if ("date" in champs) r = r.copy(date = brouillon.date)
        if ("heure" in champs) r = r.copy(heure = brouillon.heure)
        if ("lieu" in champs) r = r.copy(lieu = brouillon.lieu.trim())
        if ("notes" in champs) r = r.copy(notes = brouillon.notes.trim())
        if ("elements" in champs) r = r.copy(elements = brouillon.elements)
        return r
    }
}

/** Ce qui empêche d'enregistrer une setlist. */
enum class ProblemeSetlist { TITRE_VIDE, TROP_D_ELEMENTS }

/** Le résultat de la lecture d'un champ tapé. */
sealed interface Saisie<out T> {
    data class Valide<T>(val valeur: T) : Saisie<T>
    data object Invalide : Saisie<Nothing>
}
