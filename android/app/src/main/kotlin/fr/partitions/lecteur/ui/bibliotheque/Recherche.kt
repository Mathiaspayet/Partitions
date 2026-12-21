package fr.partitions.lecteur.ui.bibliotheque

import fr.partitions.noyau.regles.Normalisation

/**
 * La recherche instantanée de la tablette, dans les données locales (aucun réseau).
 *
 * Les textes sont comparés après la normalisation du noyau (minuscules, sans accents ni
 * ponctuation) : « jesus » trouve « Jésus que ma joie demeure », « CARMEN prelude » trouve
 * « Carmen – Prélude », « oe » trouve « œ ».
 *
 * Règle : CHAQUE mot tapé doit être le début d'un mot du titre, du compositeur, de l'arrangeur…
 * (« strau » trouve « Strauss », « danube » trouve « Le Beau Danube bleu »).
 *
 * Ordre des résultats (le plus pertinent d'abord) :
 * 0. le titre commence par la recherche (« marche de r » → « Marche de Radetzky ») ;
 * 1. tous les mots sont dans le titre ;
 * 2. les mots sont répartis entre le titre et les autres champs (compositeur…) ;
 * puis, à égalité, l'ordre alphabétique (titre de tri, sans l'article).
 */
object Recherche {
    /** Les mots normalisés d'une recherche (« Jésus, que » → [jesus, que]). */
    fun mots(texte: String): List<String> = Normalisation.normaliser(texte).split(' ').filter { it.isNotEmpty() }

    /** Rang de pertinence (0 = le meilleur), ou null si le texte ne correspond pas à la recherche. */
    fun rang(recherche: List<String>, titre: String, autres: List<String> = emptyList()): Int? {
        if (recherche.isEmpty()) return 3
        val titreNormalise = Normalisation.normaliser(titre)
        val motsTitre = titreNormalise.split(' ').filter { it.isNotEmpty() }
        val motsAutres = autres.flatMap { mots(it) }
        // Chaque mot cherché doit commencer un mot du titre ou d'un autre champ.
        val tousTrouves = recherche.all { mot -> motsTitre.any { it.startsWith(mot) } || motsAutres.any { it.startsWith(mot) } }
        if (!tousTrouves) return null
        if (titreNormalise.startsWith(recherche.joinToString(" "))) return 0
        if (recherche.all { mot -> motsTitre.any { it.startsWith(mot) } }) return 1
        return 2
    }

    /**
     * Filtre et trie une liste selon la recherche `texte`. Une recherche vide garde tout, dans
     * l'ordre alphabétique de `tri`.
     */
    fun <T> filtrer(
        elements: List<T>,
        texte: String,
        titre: (T) -> String,
        autres: (T) -> List<String> = { emptyList() },
        tri: (T) -> String = { Normalisation.titreTri(titre(it)) },
    ): List<T> {
        val recherche = mots(texte)
        return elements
            .mapNotNull { e -> rang(recherche, titre(e), autres(e))?.let { r -> Triple(e, r, tri(e)) } }
            .sortedWith(compareBy({ it.second }, { it.third }))
            .map { it.first }
    }
}
