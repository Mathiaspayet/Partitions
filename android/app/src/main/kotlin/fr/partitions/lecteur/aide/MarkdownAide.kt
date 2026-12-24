package fr.partitions.lecteur.aide



/**
 * Le Markdown simple de l'aide (les fichiers `.md` du dossier `aide/`, partagés avec le site : architecture §8.2), lu de la même
 * façon que le serveur (`serveur/web/aide.py`) : titres `#` à `####`, paragraphes, listes à puces et
 * numérotées (une ligne en retrait continue l'élément), encadrés `>`, **gras**, *italique*, `code`,
 * liens `[texte](adresse)`. Tout le reste est du texte ordinaire.
 *
 * Sur la tablette, un lien vers un autre sujet (`scene.md`) ouvre ce sujet ; un lien vers le site ou
 * vers Internet n'est pas cliquable (l'aide se lit hors ligne) : seul son texte est gardé.
 */

/** Un morceau de texte et sa mise en forme. `sujet` : le sujet d'aide ouvert en le touchant. */
data class Segment(
    val texte: String,
    val gras: Boolean = false,
    val italique: Boolean = false,
    val code: Boolean = false,
    val sujet: String? = null,
)

/** Un bloc d'une page d'aide. */
sealed interface BlocAide {
    /** Un intertitre ; `niveau` de 2 (`##`) à 4 (`####`). */
    data class Titre(val niveau: Int, val texte: List<Segment>) : BlocAide

    data class Paragraphe(val texte: List<Segment>) : BlocAide

    data class Liste(val numerotee: Boolean, val elements: List<List<Segment>>) : BlocAide

    /** Une citation `>` : affichée en encadré. */
    data class Encadre(val texte: List<Segment>) : BlocAide
}

/** Une page d'aide : son titre (le premier `#`) et ses blocs. */
data class PageAide(val sujet: String, val titre: String, val blocs: List<BlocAide>)

object MarkdownAide {
    /** Nom de sujet valide (nom du fichier sans « .md ») : rien d'autre n'est ouvert. */
    val SUJET = Regex("^[a-z0-9-]+$")

    private val ENTETE = Regex("^(#{1,4})\\s+(.*)$")
    private val PUCE = Regex("^[-*]\\s+(.*)$")
    private val NUMERO = Regex("^\\d+[.)]\\s+(.*)$")
    private val CODE = Regex("`([^`]+)`")
    private val LIEN = Regex("\\[([^\\]]+)\\]\\(([^)\\s]+)\\)")
    private val GRAS = Regex("\\*\\*(.+?)\\*\\*")
    private val ITALIQUE = Regex("(?<![\\w*])\\*(?!\\s)(.+?)(?<!\\s)\\*(?![\\w*])")

    /** Lit une page : titre du premier `#` (ou `titreParDefaut`) et blocs. */
    fun lire(sujet: String, texte: String, titreParDefaut: String = sujet): PageAide {
        var titre = ""
        val blocs = ArrayList<BlocAide>()
        val paragraphe = ArrayList<String>()
        val citation = ArrayList<String>()
        var liste: Pair<Boolean, MutableList<String>>? = null

        fun fermerParagraphe() {
            if (paragraphe.isNotEmpty()) blocs += BlocAide.Paragraphe(enLigne(paragraphe.joinToString(" ")))
            paragraphe.clear()
        }
        fun fermerListe() {
            liste?.let { (numerotee, elements) -> blocs += BlocAide.Liste(numerotee, elements.map { enLigne(it) }) }
            liste = null
        }
        fun fermerCitation() {
            if (citation.isNotEmpty()) blocs += BlocAide.Encadre(enLigne(citation.joinToString(" ")))
            citation.clear()
        }
        fun fermerTout() {
            fermerParagraphe()
            fermerListe()
            fermerCitation()
        }

        for (brute in texte.replace("\r\n", "\n").split("\n")) {
            val ligne = brute.trim()
            if (ligne.isEmpty()) {
                fermerTout()
                continue
            }
            val entete = ENTETE.find(ligne)
            val puce = PUCE.find(ligne)
            val numero = NUMERO.find(ligne)
            when {
                entete != null -> {
                    fermerTout()
                    val niveau = entete.groupValues[1].length
                    val contenu = entete.groupValues[2].trim()
                    if (niveau == 1 && titre.isEmpty()) {
                        titre = contenu
                    } else {
                        blocs += BlocAide.Titre(niveau.coerceIn(2, 4), enLigne(contenu))
                    }
                }
                puce != null || numero != null -> {
                    fermerParagraphe()
                    fermerCitation()
                    val numerotee = puce == null
                    if (liste?.first != numerotee) {
                        fermerListe()
                        liste = numerotee to ArrayList()
                    }
                    liste!!.second += (puce ?: numero)!!.groupValues[1]
                }
                ligne.startsWith(">") -> {
                    fermerParagraphe()
                    fermerListe()
                    citation += ligne.trimStart('>').trim()
                }
                liste != null && (brute.startsWith("  ") || brute.startsWith("\t")) -> {
                    // Suite d'un élément de liste.
                    val elements = liste!!.second
                    elements[elements.lastIndex] = elements.last() + " " + ligne
                }
                else -> {
                    fermerListe()
                    fermerCitation()
                    paragraphe += ligne
                }
            }
        }
        fermerTout()
        return PageAide(sujet, titre.ifEmpty { titreParDefaut }, blocs)
    }

    /** Le sujet visé par un lien (« scene.md » → « scene »), ou null (site, Internet, autre). */
    fun sujetDuLien(cible: String): String? =
        cible.takeIf { it.endsWith(".md") }?.removeSuffix(".md")?.takeIf { SUJET.matches(it) }

    /** La mise en forme dans une ligne : code, liens, gras, italique (dans cet ordre, comme le site). */
    fun enLigne(texte: String): List<Segment> {
        val sortie = ArrayList<Segment>()
        decouper(texte, CODE, { sortie += Segment(it.groupValues[1], code = true) }) { hors ->
            decouper(hors, LIEN, { m -> sortie += styles(m.groupValues[1], Segment("", sujet = sujetDuLien(m.groupValues[2]))) }) { reste ->
                sortie += styles(reste, Segment(""))
            }
        }
        return fusionner(sortie)
    }

    /** Gras puis italique, en gardant le style hérité (`base`). */
    private fun styles(texte: String, base: Segment): List<Segment> {
        val sortie = ArrayList<Segment>()
        decouper(texte, GRAS, { m -> sortie += italiques(m.groupValues[1], base.copy(gras = true)) }) { reste ->
            sortie += italiques(reste, base)
        }
        return sortie
    }

    private fun italiques(texte: String, base: Segment): List<Segment> {
        val sortie = ArrayList<Segment>()
        decouper(texte, ITALIQUE, { m -> sortie += base.copy(texte = m.groupValues[1], italique = true) }) { reste ->
            sortie += base.copy(texte = reste)
        }
        return sortie
    }

    /** Parcourt `texte` : `trouve` pour chaque correspondance de `motif`, `entre` pour le texte entre deux. */
    private inline fun decouper(texte: String, motif: Regex, trouve: (MatchResult) -> Unit, entre: (String) -> Unit) {
        var debut = 0
        for (m in motif.findAll(texte)) {
            if (m.range.first > debut) entre(texte.substring(debut, m.range.first))
            trouve(m)
            debut = m.range.last + 1
        }
        if (debut < texte.length) entre(texte.substring(debut))
    }

    /** Recolle les morceaux voisins de même style et retire les vides. */
    private fun fusionner(segments: List<Segment>): List<Segment> {
        val sortie = ArrayList<Segment>()
        for (s in segments) {
            if (s.texte.isEmpty()) continue
            val dernier = sortie.lastOrNull()
            if (dernier != null && dernier.copy(texte = "") == s.copy(texte = "")) {
                sortie[sortie.lastIndex] = dernier.copy(texte = dernier.texte + s.texte)
            } else {
                sortie += s
            }
        }
        return sortie
    }

    /** Le texte brut d'une suite de segments (pour les tests et les résumés). */
    fun texte(segments: List<Segment>) = segments.joinToString("") { it.texte }
}
