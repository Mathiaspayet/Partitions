package fr.partitions.noyau.regles

import java.text.Normalizer

/**
 * Normalisation des textes (recherche, synonymes d'instruments, titre de tri).
 *
 * Mêmes règles que `bibliotheque/normalisation.py` côté serveur ; cas partagés dans
 * `contrats/normalisation.json`.
 *
 * normaliser(« Clarinette en Si♭ 1 ») → « clarinette en sib 1 »
 * titreTri(« Le Beau Danube bleu, op. 314 ») → « beau danube bleu op 000314 »
 */
object Normalisation {
    /** Lettres que la décomposition Unicode ne sépare pas de leur accent. */
    val REMPLACEMENTS: Map<String, String> = mapOf(
        "♭" to "b", "♯" to "#", "♮" to "",
        "œ" to "oe", "Œ" to "oe", "æ" to "ae", "Æ" to "ae", "ß" to "ss",
        "ø" to "o", "Ø" to "o", "ł" to "l", "Ł" to "l", "đ" to "d", "Đ" to "d", "ı" to "i",
    )

    /** Articles retirés en tête du titre de tri (après normalisation). */
    val ARTICLES: Set<String> = setOf(
        "le", "la", "les", "l", "un", "une", "des",
        "the", "a", "an",
        "der", "die", "das", "ein", "eine",
        "il", "lo", "gli", "uno", "una",
        "el", "los", "las",
    )

    /** « 9 » → « 000009 » : le titre de tri range « n° 9 » avant « n° 10 ». */
    const val LONGUEUR_NOMBRES = 6

    private val NOMBRE = Regex("\\d+")

    /**
     * Minuscules, sans accents, ponctuation remplacée par une espace, espaces réduites.
     * Restent les lettres a-z, les chiffres, « # » et toute autre lettre (grec, cyrillique…).
     */
    fun normaliser(texte: String?): String {
        if (texte.isNullOrEmpty()) return ""
        val remplace = StringBuilder()
        var i = 0
        while (i < texte.length) {
            val point = texte.codePointAt(i)
            val caractere = String(Character.toChars(point))
            remplace.append(REMPLACEMENTS[caractere] ?: caractere)
            i += Character.charCount(point)
        }
        val decompose = Normalizer.normalize(remplace, Normalizer.Form.NFKD)
        val sansAccents = StringBuilder()
        var j = 0
        while (j < decompose.length) {
            val point = decompose.codePointAt(j)
            if (!estMarqueCombinante(point)) sansAccents.appendCodePoint(point)
            j += Character.charCount(point)
        }
        val minuscules = sansAccents.toString().lowercase()
        val resultat = StringBuilder()
        var k = 0
        while (k < minuscules.length) {
            val point = minuscules.codePointAt(k)
            val garde = (point in 'a'.code..'z'.code) || (point in '0'.code..'9'.code) || point == '#'.code ||
                Character.isLetter(point)
            if (garde) resultat.appendCodePoint(point) else resultat.append(' ')
            k += Character.charCount(point)
        }
        return resultat.toString().split(' ').filter { it.isNotEmpty() }.joinToString(" ")
    }

    /** Clé de tri d'un titre : normalisé, sans article en tête, nombres complétés à 6 chiffres. */
    fun titreTri(titre: String?): String {
        var mots = normaliser(titre).split(' ').filter { it.isNotEmpty() }
        if (mots.size > 1 && mots[0] in ARTICLES) mots = mots.drop(1)
        return NOMBRE.replace(mots.joinToString(" ")) { it.value.padStart(LONGUEUR_NOMBRES, '0') }
    }

    /** Équivalent de unicodedata.combining() de Python : marques combinantes (accents). */
    private fun estMarqueCombinante(point: Int): Boolean = when (Character.getType(point)) {
        Character.NON_SPACING_MARK.toInt(), Character.ENCLOSING_MARK.toInt(), Character.COMBINING_SPACING_MARK.toInt() -> true
        else -> false
    }
}
