package fr.partitions.lecteur.synchro

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale

/** Mise en forme des nombres, tailles et dates pour l'affichage (français, sans jargon). */
object Formats {
    private val MOIS = DateTimeFormatter.ofPattern("MMMM", Locale.FRANCE)

    /** « 1 partition », « 3 partitions ». */
    fun nombre(n: Int, singulier: String, pluriel: String = singulier + "s"): String = "$n ${if (n <= 1) singulier else pluriel}"

    /** « 850 Mo », « 1,3 Go » (jamais « 0 Mo » pour un fichier non vide). */
    fun taille(octets: Long): String {
        if (octets <= 0) return "0 Mo"
        if (octets < 1_000_000_000L) return "${maxOf(1L, (octets + 999_999L) / 1_000_000L)} Mo"
        val dixiemes = (octets + 50_000_000L) / 100_000_000L
        return String.format(Locale.FRANCE, "%d,%d Go", dixiemes / 10, dixiemes % 10).replace(",0 Go", " Go")
    }

    /** « 18 h 02 ». */
    fun heure(instant: Instant, zone: ZoneId = ZoneId.systemDefault()): String {
        val t = instant.atZone(zone)
        return String.format(Locale.FRANCE, "%d h %02d", t.hour, t.minute)
    }

    /** « aujourd'hui à 18 h 02 », « hier à 9 h 15 », « le 1er décembre à 9 h 15 » ; avec l'année si ce n'est pas celle-ci. */
    fun moment(instant: Instant, maintenant: Instant, zone: ZoneId = ZoneId.systemDefault()): String {
        val jour = instant.atZone(zone).toLocalDate()
        val ajd = maintenant.atZone(zone).toLocalDate()
        val ecart = ChronoUnit.DAYS.between(jour, ajd)
        val date = when (ecart) {
            0L -> "aujourd'hui"
            1L -> "hier"
            else -> "le ${if (jour.dayOfMonth == 1) "1er" else jour.dayOfMonth} ${MOIS.format(jour)}" + if (jour.year == ajd.year) "" else " ${jour.year}"
        }
        return "$date à ${heure(instant, zone)}"
    }
}
