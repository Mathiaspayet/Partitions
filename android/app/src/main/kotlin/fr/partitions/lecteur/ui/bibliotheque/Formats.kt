package fr.partitions.lecteur.ui.bibliotheque

import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Les dates et heures affichées par la bibliothèque, en français courant : « Aujourd'hui »,
 * « Demain », « lundi 28 décembre », « 20 h 30 ». Fonctions pures (testées sans interface).
 */
object Formats {
    private val FRANCAIS = Locale.FRENCH
    private val JOUR = DateTimeFormatter.ofPattern("EEEE d MMMM", FRANCAIS)
    private val JOUR_ANNEE = DateTimeFormatter.ofPattern("EEEE d MMMM uuuu", FRANCAIS)
    private val JOUR_COURT = DateTimeFormatter.ofPattern("d MMMM", FRANCAIS)
    private val JOUR_COURT_ANNEE = DateTimeFormatter.ofPattern("d MMMM uuuu", FRANCAIS)

    /** « 20:30 » → « 20 h 30 » ; « 20:00 » → « 20 h » ; texte illisible : tel quel. */
    fun heure(texte: String?): String? {
        if (texte.isNullOrBlank()) return null
        val h = runCatching { LocalTime.parse(texte.take(5)) }.getOrNull() ?: return texte
        return if (h.minute == 0) "${h.hour} h" else "${h.hour} h ${"%02d".format(h.minute)}"
    }

    /** Le jour d'une setlist : « Aujourd'hui », « Demain », « Hier », « lundi 28 décembre » (+ l'année si ce n'est pas celle-ci). */
    fun jour(date: LocalDate?, aujourdHui: LocalDate): String {
        if (date == null) return "Sans date"
        return when (date) {
            aujourdHui -> "Aujourd'hui"
            aujourdHui.plusDays(1) -> "Demain"
            aujourdHui.minusDays(1) -> "Hier"
            else -> (if (date.year == aujourdHui.year) JOUR else JOUR_ANNEE).format(date).replaceFirstChar { it.uppercase(FRANCAIS) }
        }
    }

    /** « Mercredi 23 décembre », en haut de l'accueil. */
    fun dateDuJour(date: LocalDate): String = JOUR.format(date).replace(" 1 ", " 1er ").replaceFirstChar { it.uppercase(FRANCAIS) }

    /**
     * Quand joue-t-on la setlist à la une ? « Ce soir, 20 h 30 », « Aujourd'hui, 15 h », « Demain, 20 h », « Lundi 21 juin,
     * 18 h ». L'année n'est dite qu'à un an et plus : avant, le jour suffit.
     */
    fun quand(date: LocalDate, heure: String?, aujourdHui: LocalDate): String {
        val leSoir = runCatching { LocalTime.parse(heure.orEmpty().take(5)).hour >= 18 }.getOrDefault(false)
        val jour = when {
            date == aujourdHui && leSoir -> "Ce soir"
            date == aujourdHui || date == aujourdHui.plusDays(1) -> jour(date, aujourdHui)
            else -> dateDuJour(date) + if (date < aujourdHui.plusYears(1)) "" else " ${date.year}"
        }
        return listOfNotNull(jour, heure(heure)).joinToString(", ")
    }

    /** « Aujourd'hui à 20 h 30 · Salle des fêtes » (les morceaux absents sont sautés). */
    fun quandEtOu(date: LocalDate?, heure: String?, lieu: String?, aujourdHui: LocalDate): String {
        val quand = jour(date, aujourdHui) + (heure(heure)?.let { " à $it" } ?: "")
        return listOfNotNull(quand, lieu?.trim()?.takeIf { it.isNotEmpty() }).joinToString(" · ")
    }

    /** Un moment passé, relatif à `maintenant` : « aujourd'hui à 17 h 30 », « hier à 9 h », « le 18 décembre à 20 h 15 ». */
    fun moment(instant: Instant, maintenant: Instant, zone: ZoneId = ZoneId.systemDefault()): String {
        val local = instant.atZone(zone)
        val jour = local.toLocalDate()
        val aujourdHui = maintenant.atZone(zone).toLocalDate()
        val h = heure(local.toLocalTime().toString())
        val date = when (jour) {
            aujourdHui -> "aujourd'hui"
            aujourdHui.minusDays(1) -> "hier"
            else -> "le " + (if (jour.year == aujourdHui.year) JOUR_COURT else JOUR_COURT_ANNEE).format(jour)
        }
        return "$date à $h"
    }

    /** Lecture tolérante d'une date ISO 8601 (null si illisible). */
    fun instant(texte: String?): Instant? = texte?.let { runCatching { Instant.parse(it) }.getOrNull() }
}
