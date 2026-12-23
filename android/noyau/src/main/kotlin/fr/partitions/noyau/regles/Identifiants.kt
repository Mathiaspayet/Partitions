package fr.partitions.noyau.regles

import java.security.MessageDigest
import java.util.UUID

/**
 * Uuid déterministes (architecture §4.0.4), calculés à l'identique en Python, Kotlin et JavaScript.
 *
 * Les objets qu'une tablette peut créer hors ligne et qui doivent être uniques (favori, choix de
 * partie, lecture, morceau archivé) ont un uuid version 5 tiré de leurs références : deux appareils qui créent « le
 * même » favori sans réseau produisent le même uuid, donc une seule ligne sur le NAS.
 * Constantes et vecteurs : contrats/uuid.json.
 */
object Identifiants {
    val ESPACE_FAVORI: UUID = UUID.fromString("8fbeb775-afcd-5c21-86ae-a6909cdb4dc5")
    val ESPACE_CHOIX: UUID = UUID.fromString("c8acbc03-b999-5585-8926-30ff48da4f85")
    val ESPACE_LECTURE: UUID = UUID.fromString("636d3fb0-af70-5243-8ce9-9d728ba69333")
    val ESPACE_MORCEAU_ARCHIVE: UUID = UUID.fromString("a7c104e4-3c50-5ccb-956a-4202a3274acd")

    /** Un uuid en texte : 36 caractères, minuscules, avec tirets ; null donne « - ». */
    fun texte(valeur: String?): String = if (valeur == null) "-" else UUID.fromString(valeur).toString()

    fun favori(utilisateur: String, oeuvre: String): String =
        uuid5(ESPACE_FAVORI, "${texte(utilisateur)}:${texte(oeuvre)}").toString()

    /** ensemble = uuid de l'ensemble, ou null pour un choix valable partout. */
    fun choixPartie(utilisateur: String, oeuvre: String, ensemble: String?): String =
        uuid5(ESPACE_CHOIX, "${texte(utilisateur)}:${texte(oeuvre)}:${texte(ensemble)}").toString()

    fun lecture(utilisateur: String, partie: String): String =
        uuid5(ESPACE_LECTURE, "${texte(utilisateur)}:${texte(partie)}").toString()

    /** « Archivé pour moi dans cette formation » (§4.1). */
    fun morceauArchive(utilisateur: String, ensemble: String, oeuvre: String): String =
        uuid5(ESPACE_MORCEAU_ARCHIVE, "${texte(utilisateur)}:${texte(ensemble)}:${texte(oeuvre)}").toString()

    /** uuid version 5 (RFC 9562) : SHA-1 de l'espace (16 octets) suivi du texte en UTF-8. */
    fun uuid5(espace: UUID, nom: String): UUID {
        val sha1 = MessageDigest.getInstance("SHA-1")
        sha1.update(octets(espace))
        sha1.update(nom.toByteArray(Charsets.UTF_8))
        val hachage = sha1.digest().copyOf(16)
        hachage[6] = ((hachage[6].toInt() and 0x0f) or 0x50).toByte() // version 5
        hachage[8] = ((hachage[8].toInt() and 0x3f) or 0x80).toByte() // variante RFC
        var fort = 0L
        var faible = 0L
        for (i in 0 until 8) fort = (fort shl 8) or (hachage[i].toLong() and 0xff)
        for (i in 8 until 16) faible = (faible shl 8) or (hachage[i].toLong() and 0xff)
        return UUID(fort, faible)
    }

    private fun octets(uuid: UUID): ByteArray {
        val resultat = ByteArray(16)
        for (i in 0 until 8) resultat[i] = (uuid.mostSignificantBits ushr (8 * (7 - i))).toByte()
        for (i in 0 until 8) resultat[8 + i] = (uuid.leastSignificantBits ushr (8 * (7 - i))).toByte()
        return resultat
    }
}
