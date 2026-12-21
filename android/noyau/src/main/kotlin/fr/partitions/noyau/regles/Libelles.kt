package fr.partitions.noyau.regles

/**
 * Libellé automatique d'une partie (« Clarinette en Si♭ 1 », « Grille – Sol »), affiché quand
 * `Partie.libelle` est vide. Mêmes règles que `bibliotheque/libelles.py` ; cas dans
 * contrats/libelles.json.
 */
object Libelles {
    val NOMS_TRANSPOSITION = mapOf(
        "ut" to "Ut", "sib" to "Si♭", "mib" to "Mi♭", "fa" to "Fa", "la" to "La", "re" to "Ré",
        "sol" to "Sol", "reb" to "Ré♭", "lab" to "La♭", "mi" to "Mi",
    )
    val NOMS_CLE = mapOf("sol" to "clé de sol", "fa" to "clé de fa", "ut3" to "clé d'ut 3", "ut4" to "clé d'ut 4")
    val NOMS_TYPE = mapOf(
        "partie" to "Partie", "conducteur" to "Conducteur", "grille" to "Grille", "lead_sheet" to "Lead sheet",
        "paroles" to "Paroles", "tablature" to "Tablature", "autre" to "Autre",
    )

    /** L'instrument tel qu'il sert au libellé. */
    data class InstrumentLibelle(val nom: String, val cleDefaut: String = "")

    fun libelleAuto(
        type: String?,
        transposition: String?,
        cle: String?,
        pupitre: String?,
        tonalite: String?,
        instrument: InstrumentLibelle?,
    ): String {
        val typePartie = type?.takeIf { it.isNotEmpty() } ?: "partie"
        val trans = transposition ?: ""
        val c = cle ?: ""
        val pup = (pupitre ?: "").trim()
        val ton = (tonalite ?: "").trim()
        var texte: String
        if (typePartie == "partie") {
            texte = if (instrument != null) {
                val morceaux = mutableListOf(instrument.nom)
                if (trans.isNotEmpty() && trans != "ut" && trans != "autre") morceaux.add("en ${NOMS_TRANSPOSITION[trans] ?: trans}")
                if (pup.isNotEmpty()) morceaux.add(pup)
                if (c.isNotEmpty() && c in NOMS_CLE && c != instrument.cleDefaut) morceaux.add("(${NOMS_CLE[c]})")
                morceaux.joinToString(" ")
            } else {
                "Partie $pup".trim()
            }
        } else {
            texte = NOMS_TYPE[typePartie] ?: "Partie"
            if (instrument != null) texte = "$texte ${instrument.nom.lowercase()}"
            if (pup.isNotEmpty()) texte = "$texte $pup"
        }
        if (ton.isNotEmpty()) texte = "$texte – $ton"
        return texte
    }
}
