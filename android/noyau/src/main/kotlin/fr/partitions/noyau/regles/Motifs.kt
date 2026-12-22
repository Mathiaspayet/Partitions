package fr.partitions.noyau.regles

import java.math.BigInteger

/**
 * Les classes de caractères des expressions régulières qui lisent un texte saisi ou venu du NAS.
 *
 * `\d`, `\s`, `\w` et `\b` ne veulent pas dire la même chose partout : ASCII sur la JVM (donc dans tous
 * nos tests), Unicode sur Android (moteur ICU) et en Python. Elles sont donc écrites en toutes lettres.
 * `(?U)`, qui les rend Unicode sur la JVM, est refusé par Android : l'appli tombait.
 */
internal object Motifs {
    /** Une espace, insécables comprises (« 1 – 3 » recopié d'un texte français) : le `\s` de Python. */
    const val BLANC = "[\\t-\\r\\u001C-\\u001F\\u0085\\p{Z}]"

    /** Une lettre, un chiffre ou « _ » : le `\w` de Python. */
    const val LETTRE = "[\\p{L}\\p{N}_]"

    /** Un chiffre décimal de n'importe quelle écriture : le `\d` de Python. À lire avec [entier]. */
    const val CHIFFRE = "\\p{Nd}"

    /**
     * Le nombre écrit avec des [CHIFFRE], comme `int()` de Python : `BigInteger(texte)` lève une erreur sur
     * les chiffres hors du plan de base (« 𝟏 », recopié d'un PDF) au lieu de les lire.
     */
    fun entier(chiffres: String): BigInteger =
        BigInteger(chiffres.codePoints().toArray().joinToString("") { Character.digit(it, 10).toString() })
}
