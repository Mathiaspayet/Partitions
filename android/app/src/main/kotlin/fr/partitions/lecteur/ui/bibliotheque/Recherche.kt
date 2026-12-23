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
 * L'apostrophe ne gêne jamais : « L'Homme à la moto » se trouve par « l'homme », « lhomme » et « homme », « J'veux du
 * soleil » par « jveux » et « veux » ; et « l'homme » trouve aussi « Un homme et une femme ».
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

    /** Toutes les formes d'apostrophe : celle du clavier, la typographique, et leurs voisines des titres recopiés. */
    private val APOSTROPHES = Regex("['’‘ʼ`´′]")

    /** Ce qui reste d'un petit mot devant une apostrophe : facultatif dans une recherche, s'il est suivi d'un autre mot. */
    private val ELISIONS = setOf("l", "d", "j", "m", "t", "s", "c", "n", "qu")

    /** Les mots d'un texte où l'on cherche : séparés à l'apostrophe (« j », « veux »), et collés (« jveux »). */
    private fun motsOuChercher(texte: String): List<String> {
        val separes = mots(texte)
        return if (APOSTROPHES.containsMatchIn(texte)) separes + mots(texte.replace(APOSTROPHES, "")) else separes
    }

    /** Rang de pertinence (0 = le meilleur), ou null si le texte ne correspond pas à la recherche. */
    fun rang(recherche: List<String>, titre: String, autres: List<String> = emptyList()): Int? {
        if (recherche.isEmpty()) return 3
        val motsTitre = motsOuChercher(titre)
        val motsAutres = autres.flatMap { motsOuChercher(it) }
        val cherches = recherche.filterIndexed { i, mot -> i == recherche.lastIndex || mot !in ELISIONS }
        // Chaque mot cherché doit commencer un mot du titre ou d'un autre champ.
        val tousTrouves = cherches.all { mot -> motsTitre.any { it.startsWith(mot) } || motsAutres.any { it.startsWith(mot) } }
        if (!tousTrouves) return null
        val debut = recherche.joinToString(" ")
        if (Normalisation.normaliser(titre).startsWith(debut) || Normalisation.normaliser(titre.replace(APOSTROPHES, "")).startsWith(debut)) return 0
        if (cherches.all { mot -> motsTitre.any { it.startsWith(mot) } }) return 1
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
