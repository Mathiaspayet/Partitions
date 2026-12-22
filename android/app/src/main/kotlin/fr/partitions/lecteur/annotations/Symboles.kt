package fr.partitions.lecteur.annotations

import android.content.res.AssetManager
import android.graphics.Path
import java.util.concurrent.ConcurrentHashMap

/**
 * Les tampons musicaux (exigence A1, §5.5) : un dessin par symbole, lu dans
 * `assets/contrats/symboles/<nom>.svg` (copie exacte de `contrats/symboles`, seule source des dessins
 * pour la tablette, le lecteur web et l'export PDF). Format : viewBox 0 0 100 100, symbole centré sur
 * (50, 50), uniquement des chemins avec les commandes absolues M, L, Q, C et Z, règle « nonzero ».
 */
object Symboles {
    /** Les symboles, dans l'ordre de la palette, avec leur nom affiché. */
    val LIBELLES: List<Pair<String, String>> = listOf(
        "pp" to "Pianissimo",
        "p" to "Piano",
        "mp" to "Mezzo piano",
        "mf" to "Mezzo forte",
        "f" to "Forte",
        "ff" to "Fortissimo",
        "fff" to "Fortississimo",
        "sfz" to "Sforzando",
        "crescendo" to "Crescendo",
        "decrescendo" to "Decrescendo",
        "respiration" to "Respiration",
        "point_orgue" to "Point d'orgue",
        "accent" to "Accent",
        "regard" to "Regarder le chef",
        "fleche_haut" to "Flèche vers le haut",
        "fleche_bas" to "Flèche vers le bas",
        "cercle" to "Cercle",
        "doigte_1" to "Doigté 1",
        "doigte_2" to "Doigté 2",
        "doigte_3" to "Doigté 3",
        "doigte_4" to "Doigté 4",
        "doigte_5" to "Doigté 5",
        "diese" to "Dièse",
        "bemol" to "Bémol",
        "becarre" to "Bécarre",
    )

    val NOMS: List<String> = LIBELLES.map { it.first }

    fun libelle(nom: String): String = LIBELLES.firstOrNull { it.first == nom }?.second ?: nom

    /** Chemin de l'asset d'un symbole. */
    fun fichier(nom: String) = "contrats/symboles/$nom.svg"

    private val NOM_VALIDE = Regex("[a-z0-9_]+")
    private val CHEMIN = Regex("<path[^>]*\\sd=\"([^\"]*)\"")
    private val JETON = Regex("([MLQCZmlqcz])|(-?\\d*\\.?\\d+(?:[eE][-+]?\\d+)?)")

    /** Une commande d'un chemin SVG : sa lettre et ses nombres (coordonnées absolues du viewBox). */
    data class Commande(val lettre: Char, val nombres: List<Float>)

    /** Le symbole utilise une commande que le format ne permet pas (relative, arc…). */
    class SymboleIllisible(message: String) : IllegalArgumentException(message)

    /**
     * Lit les commandes des chemins d'un fichier SVG du format ci-dessus (même lecture que l'export PDF,
     * serveur/web/pdf/dessin.py). Une commande relative est refusée.
     */
    fun commandes(svg: String): List<List<Commande>> = CHEMIN.findAll(svg).map { m ->
        val resultat = ArrayList<Commande>()
        var lettre: Char? = null
        var nombres = ArrayList<Float>()
        for (jeton in JETON.findAll(m.groupValues[1])) {
            val commande = jeton.groups[1]?.value
            if (commande != null) {
                if (lettre != null) resultat.add(Commande(lettre, nombres))
                val c = commande[0]
                if (c.isLowerCase()) throw SymboleIllisible("Commande relative « $c » non prise en charge")
                lettre = c
                nombres = ArrayList()
            } else {
                nombres.add(jeton.value.toFloat())
            }
        }
        if (lettre != null) resultat.add(Commande(lettre, nombres))
        resultat as List<Commande>
    }.toList()

    /** Les commandes en un `Path` Android, dans le repère 0–100 du viewBox (règle « nonzero »). */
    fun versChemin(chemins: List<List<Commande>>): Path {
        val path = Path()
        path.fillType = Path.FillType.WINDING
        for (commandes in chemins) {
            for (c in commandes) {
                val n = c.nombres
                when (c.lettre) {
                    'M' -> {
                        if (n.size >= 2) path.moveTo(n[0], n[1])
                        // Les paires suivantes sont des « L » implicites.
                        var i = 2
                        while (i + 1 < n.size) {
                            path.lineTo(n[i], n[i + 1]); i += 2
                        }
                    }
                    'L' -> {
                        var i = 0
                        while (i + 1 < n.size) {
                            path.lineTo(n[i], n[i + 1]); i += 2
                        }
                    }
                    'Q' -> {
                        var i = 0
                        while (i + 3 < n.size) {
                            path.quadTo(n[i], n[i + 1], n[i + 2], n[i + 3]); i += 4
                        }
                    }
                    'C' -> {
                        var i = 0
                        while (i + 5 < n.size) {
                            path.cubicTo(n[i], n[i + 1], n[i + 2], n[i + 3], n[i + 4], n[i + 5]); i += 6
                        }
                    }
                    'Z' -> path.close()
                }
            }
        }
        return path
    }

    private val cache = ConcurrentHashMap<String, Path>()
    private val inconnus = ConcurrentHashMap.newKeySet<String>()

    /**
     * Le dessin d'un symbole (repère 0–100), ou null s'il est inconnu (annotation venue d'une version
     * plus récente de l'appli : on ne dessine rien plutôt que d'inventer, §6.7).
     */
    fun chemin(assets: AssetManager, nom: String): Path? {
        if (!NOM_VALIDE.matches(nom) || nom in inconnus) return null
        cache[nom]?.let { return it }
        val path = runCatching {
            val svg = assets.open(fichier(nom)).bufferedReader().use { it.readText() }
            versChemin(commandes(svg))
        }.getOrNull()
        if (path == null) {
            inconnus.add(nom)
            return null
        }
        cache[nom] = path
        return path
    }
}
