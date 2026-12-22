package fr.partitions.noyau.regles

import fr.partitions.noyau.regles.Motifs.BLANC
import fr.partitions.noyau.regles.Motifs.CHIFFRE

/**
 * Ordre de lecture d'une partie (architecture §5.3) : reprises, D.S., D.C.
 *
 * Saisi « 1-3, 1-2, 4 » (pages à partir de 1), rangé sous forme de liste d'index à partir de 0 :
 * [0, 1, 2, 0, 1, 3]. Mêmes règles que `bibliotheque/ordre_lecture.py` ; cas dans
 * contrats/ordre_lecture.json. Une « position » est un index dans cette liste.
 */
object OrdreLecture {
    const val NOMBRE_MAX_POSITIONS = 1000

    /** Erreur de saisie ; code : syntaxe, page_hors_limites, plage_inversee, trop_long. */
    class Erreur(val code: String, message: String) : IllegalArgumentException(message)

    private val ELEMENT = Regex("^($CHIFFRE+)(?:$BLANC*[-–—]$BLANC*($CHIFFRE+))?$")
    private val TIRET = Regex("$BLANC*([-–—])$BLANC*")
    private val SEPARATEUR = Regex("(?:$BLANC|[,;])+")

    private fun elements(texte: String): List<String> =
        TIRET.replace(texte.trim(), "$1").split(SEPARATEUR).filter { it.isNotEmpty() }

    /** « 1-3, 1-2, 4 » → [0, 1, 2, 0, 1, 3] ; texte vide ou null → null (ordre naturel). */
    fun lire(texte: String?, nbPages: Int): List<Int>? {
        if (texte == null || texte.isBlank()) return null
        val positions = ArrayList<Int>()
        for (element in elements(texte)) {
            val correspondance = ELEMENT.matchEntire(element)
                ?: throw Erreur(
                    "syntaxe",
                    "« $element » n'est pas compris. Écrivez des numéros de pages et des plages, par exemple « 1-3, 1-2, 4 ».",
                )
            // Python lit des entiers sans limite : un nombre trop long est forcément hors limites.
            val debut = Motifs.entier(correspondance.groupValues[1])
            val fin = correspondance.groupValues[2].takeIf { it.isNotEmpty() }?.let(Motifs::entier) ?: debut
            if (fin < debut) throw Erreur("plage_inversee", "La plage « $element » va à l'envers : écrivez « $fin-$debut ».")
            for (numero in listOf(debut, fin)) {
                if (numero < java.math.BigInteger.ONE || numero > nbPages.toBigInteger()) {
                    throw Erreur(
                        "page_hors_limites",
                        "La page $numero n'existe pas : cette partie a $nbPages page${if (nbPages > 1) "s" else ""}.",
                    )
                }
            }
            val d = debut.toInt()
            val f = fin.toInt()
            if (positions.size + (f - d + 1) > NOMBRE_MAX_POSITIONS) {
                throw Erreur("trop_long", "L'ordre de lecture dépasse $NOMBRE_MAX_POSITIONS pages : raccourcissez-le.")
            }
            for (page in d - 1 until f) positions.add(page)
        }
        return positions
    }

    /** [0, 1, 2, 0, 1, 3] → « 1-3, 1-2, 4 » ; null ou vide → « ». */
    fun ecrire(positions: List<Int>?): String {
        if (positions.isNullOrEmpty()) return ""
        val morceaux = ArrayList<String>()
        var debut = positions[0]
        var precedent = positions[0]
        for (index in positions.drop(1) + listOf<Int?>(null)) {
            if (index != null && index == precedent + 1) {
                precedent = index
                continue
            }
            morceaux.add(if (precedent != debut) "${debut + 1}-${precedent + 1}" else "${debut + 1}")
            if (index != null) {
                debut = index
                precedent = index
            }
        }
        return morceaux.joinToString(", ")
    }

    /** Les pages à lire : l'ordre de lecture, ou toutes les pages dans l'ordre. */
    fun positions(ordreLecture: List<Int>?, nbPages: Int): List<Int> =
        if (!ordreLecture.isNullOrEmpty()) ordreLecture.toList() else (0 until nbPages).toList()
}
