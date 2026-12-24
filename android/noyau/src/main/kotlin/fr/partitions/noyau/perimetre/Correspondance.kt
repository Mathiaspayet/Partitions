package fr.partitions.noyau.perimetre

import fr.partitions.noyau.regles.Motifs
import fr.partitions.noyau.regles.Motifs.BLANC
import fr.partitions.noyau.regles.Motifs.LETTRE
import java.math.BigInteger

/**
 * « Ma partie » (architecture §7.1 et §7.2) : quelle partie d'une œuvre ouvrir pour une personne.
 *
 * Mêmes règles que `bibliotheque/correspondance.py` ; cas communs (égalités comprises) dans
 * contrats/correspondance.json. Les objets ont les champs des « donnees » de la synchro (§6.2), plus
 * « uuid » et « supprime » ; « utilisateur » est l'uuid du Profil.
 */
object Correspondance {
    /** Résultat de maPartie() quand la personne a choisi « je ne joue pas ce morceau ». */
    const val TACET = "tacet"

    val TYPES_INSTRUMENT = setOf("partie", "tablature")
    val TYPES_SANS_INSTRUMENT = setOf("grille", "lead_sheet", "paroles")

    /** Rangs du critère 3 (§7.2). */
    const val EXACT = 0
    const val COMBINE = 1
    const val VIDE = 2
    const val AUTRE = 3

    data class Instrument(
        val uuid: String,
        val transpositionDefaut: String = "",
        val cleDefaut: String = "",
        val ordre: Int = 0,
        val nom: String = "",
        /** Famille de pupitres montrée ensemble (§7.4, « Saxophones ») ; vide : l'instrument forme la sienne. */
        val groupe: String = "",
        val supprime: Boolean = false,
    )

    data class Partie(
        val uuid: String,
        val oeuvre: String?,
        val type: String = "partie",
        val instrument: String? = null,
        val transposition: String = "",
        val cle: String = "",
        val pupitre: String = "",
        val ordre: Int = 0,
        val remplaceePar: String? = null,
        val supprime: Boolean = false,
        /** Libellé écrit à la main et tonalité : seulement pour les libellés courts (§7.4). */
        val libelle: String = "",
        val tonalite: String = "",
    )

    data class Pupitre(
        val uuid: String,
        val ensemble: String?,
        val utilisateur: String?,
        val instrument: String?,
        val transposition: String = "",
        val cle: String = "",
        val pupitre: String = "",
        val principal: Boolean = false,
        val supprime: Boolean = false,
    )

    data class Choix(val utilisateur: String?, val oeuvre: String?, val ensemble: String?, val partie: String?, val supprime: Boolean = false)

    data class Repertoire(val ensemble: String?, val oeuvre: String?, val statut: String = "actuel", val supprime: Boolean = false)

    /** Tout ce qu'il faut pour résoudre « ma partie » (données locales de la tablette). */
    data class Donnees(
        val instruments: List<Instrument> = emptyList(),
        val parties: List<Partie> = emptyList(),
        val pupitres: List<Pupitre> = emptyList(),
        val choix: List<Choix> = emptyList(),
        val repertoires: List<Repertoire> = emptyList(),
    ) {
        val instrumentsParUuid: Map<String, Instrument> by lazy { instruments.associateBy { it.uuid } }
        val partiesParUuid: Map<String, Partie> by lazy { parties.associateBy { it.uuid } }
    }

    private val ROMAINS = mapOf("i" to "1", "ii" to "2", "iii" to "3", "iv" to "4")

    private val ORDINAL = Regex("^(${Motifs.CHIFFRE}+)(?:st|nd|rd|th|er|re|e|eme|ème|°|o|a)?\\.?$")
    private val SEPARATEURS = Regex("$BLANC*(?:&|\\+|/|-|,|(?<!$LETTRE)(?:et|and|und)(?!$LETTRE)|$BLANC)$BLANC*")

    /** « 1 & 2 » → {1, 2} ; « I-II » → {1, 2} ; « solo » → {solo} ; « » → {}. */
    fun ensemblePupitres(texte: String?): Set<String> {
        val t = (texte ?: "").trim().lowercase()
        if (t.isEmpty()) return emptySet()
        val elements = HashSet<String>()
        for (brut in SEPARATEURS.split(t)) {
            var morceau = brut.trim()
            if (morceau.isEmpty()) continue
            val romain = ROMAINS[morceau]
            if (romain != null) {
                morceau = romain
            } else {
                val ordinal = ORDINAL.matchEntire(morceau)
                if (ordinal != null) morceau = Motifs.entier(ordinal.groupValues[1]).toString()
            }
            elements.add(morceau)
        }
        return elements
    }

    fun categoriePupitre(pupitrePartie: String?, pupitrePersonne: String?): Int {
        val partie = ensemblePupitres(pupitrePartie)
        val personne = ensemblePupitres(pupitrePersonne)
        if (partie.isEmpty() || personne.isEmpty()) return VIDE
        if (partie == personne) return EXACT
        if (partie.containsAll(personne) && personne.size < partie.size) return COMBINE
        return AUTRE
    }

    /** La transposition du pupitre, sinon celle par défaut de son instrument, sinon « ut ». */
    fun transpositionEffective(pupitre: Pupitre, instruments: Map<String, Instrument>): String {
        if (pupitre.transposition.isNotEmpty()) return pupitre.transposition
        return instruments[pupitre.instrument]?.transpositionDefaut?.takeIf { it.isNotEmpty() } ?: "ut"
    }

    /** Ni à la corbeille, ni remplacée, ni conducteur. */
    fun estCandidate(partie: Partie) = !partie.supprime && partie.remplaceePar.isNullOrEmpty() && partie.type != "conducteur"

    fun estPartieInstrument(partie: Partie) = partie.type in TYPES_INSTRUMENT || !partie.instrument.isNullOrEmpty()

    /** §7.1 : la partie peut-elle être celle de ce pupitre ? */
    fun correspond(partie: Partie, pupitre: Pupitre, instruments: Map<String, Instrument>): Boolean {
        if (!estCandidate(partie) || pupitre.supprime) return false
        val transposition = transpositionEffective(pupitre, instruments)
        if (estPartieInstrument(partie)) {
            if (partie.instrument.isNullOrEmpty() || partie.instrument != pupitre.instrument) return false
            if (partie.transposition.isNotEmpty() && partie.transposition != transposition) return false
            if (categoriePupitre(partie.pupitre, pupitre.pupitre) == AUTRE) return false
            return partie.cle.isEmpty() || pupitre.cle.isEmpty() || partie.cle == pupitre.cle
        }
        if (partie.type in TYPES_SANS_INSTRUMENT) {
            return partie.transposition.isEmpty() || partie.transposition == transposition
        }
        return false
    }

    /** Clé de tri des couples (pupitre, partie) : la plus petite gagne (§7.2, critères 1 à 9). */
    private class Cle(val valeurs: List<Comparable<*>>) : Comparable<Cle> {
        @Suppress("UNCHECKED_CAST")
        override fun compareTo(other: Cle): Int {
            for (i in valeurs.indices) {
                val a = valeurs[i] as Comparable<Any>
                val c = a.compareTo(other.valeurs[i])
                if (c != 0) return c
            }
            return 0
        }
    }

    /**
     * Critère 6 : la partie sans pupitre (faite pour tous), puis « 1 », « 1 & 2 », « 2 », puis « solo ».
     * Les textes se comparent par unités UTF-16, comme en Python.
     */
    private fun rangNumero(pupitrePartie: String): Cle {
        val elements = ensemblePupitres(pupitrePartie)
        val (numeros, autres) = elements.partition { e -> e.all { it in '0'..'9' } }
        return Cle(
            listOf(
                if (elements.isEmpty()) 0 else if (numeros.isNotEmpty()) 1 else 2,
                numeros.map(::BigInteger).minOrNull() ?: BigInteger.ZERO,
                numeros.size,
                autres.sorted().joinToString(" "),
            ),
        )
    }

    private fun cleDeClassement(pupitre: Pupitre, partie: Partie, instruments: Map<String, Instrument>): Cle {
        val transposition = transpositionEffective(pupitre, instruments)
        val instrument = instruments[pupitre.instrument]
        val rangPupitre = categoriePupitre(partie.pupitre, pupitre.pupitre)
        return Cle(
            listOf(
                if (pupitre.principal) 0 else 1,
                if (estPartieInstrument(partie)) 0 else 1,
                rangPupitre,
                if (partie.transposition.isNotEmpty() && partie.transposition == transposition) 0 else 1,
                if (partie.cle.isNotEmpty() && partie.cle == pupitre.cle) 0 else 1,
                // Seulement si mon pupitre n'a pas de numéro ; sinon le critère 3 l'a suivi : ici, toutes à égalité.
                rangNumero(if (rangPupitre == VIDE) partie.pupitre else ""),
                partie.ordre,
                instrument?.ordre ?: 0,
                pupitre.uuid.lowercase(),
                partie.uuid.lowercase(),
            ),
        )
    }

    /** Suit « remplacee_par » jusqu'à la version en cours (au plus 50 sauts). */
    fun derniereVersion(uuidPartie: String?, parties: Map<String, Partie>): Partie? {
        var partie = parties[uuidPartie]
        repeat(50) {
            if (partie == null || partie!!.remplaceePar.isNullOrEmpty()) return partie
            partie = parties[partie!!.remplaceePar]
        }
        return partie
    }

    private fun choix(liste: List<Choix>, utilisateur: String, oeuvre: String, ensemble: String?): Choix? =
        liste.firstOrNull {
            !it.supprime && it.utilisateur == utilisateur && it.oeuvre == oeuvre &&
                (it.ensemble?.takeIf { e -> e.isNotEmpty() }) == (ensemble?.takeIf { e -> e.isNotEmpty() })
        }

    /**
     * §7.2 : l'uuid de la partie à ouvrir, [TACET], ou null si rien ne correspond (le lecteur n'ouvre
     * jamais une autre partie de lui-même).
     */
    fun maPartie(donnees: Donnees, utilisateur: String, oeuvre: String, ensemble: String? = null): String? {
        val instruments = donnees.instrumentsParUuid
        val parties = donnees.parties.filter { it.oeuvre == oeuvre }

        // 1 et 2 : choix mémorisé dans ce contexte, puis « partout ».
        val contextes = if (!ensemble.isNullOrEmpty()) listOf(ensemble, null) else listOf(null)
        for (contexte in contextes) {
            val element = choix(donnees.choix, utilisateur, oeuvre, contexte) ?: continue
            if (element.partie.isNullOrEmpty()) return TACET
            val choisie = derniereVersion(element.partie, donnees.partiesParUuid)
            if (choisie != null && !choisie.supprime) return choisie.uuid
        }

        // 3 : pupitres à considérer.
        var pupitres = donnees.pupitres.filter { it.utilisateur == utilisateur && !it.supprime }
        if (!ensemble.isNullOrEmpty()) {
            pupitres = pupitres.filter { it.ensemble == ensemble }
        } else {
            val ensemblesOeuvre = donnees.repertoires.filter { it.oeuvre == oeuvre && !it.supprime }.mapNotNull { it.ensemble }.toSet()
            val dansRepertoire = pupitres.filter { it.ensemble in ensemblesOeuvre }
            if (dansRepertoire.isNotEmpty()) pupitres = dansRepertoire
        }

        var meilleur: Pair<Cle, String>? = null
        for (pupitre in pupitres) {
            for (partie in parties) {
                if (!correspond(partie, pupitre, instruments)) continue
                val cle = cleDeClassement(pupitre, partie, instruments)
                if (meilleur == null || cle < meilleur.first) meilleur = cle to partie.uuid
            }
        }
        return meilleur?.second
    }
}
