package fr.partitions.lecteur.aide

import android.content.res.AssetManager
import java.io.IOException

/** Un sujet de la liste de l'aide. */
data class SujetAide(val sujet: String, val titre: String)

/**
 * Les pages d'aide embarquées dans l'APK (les fichiers `.md` de `assets/aide`, copiés depuis `aide/` du dépôt à la
 * construction) : elles se lisent sans réseau.
 */
class SourceAide(private val assets: AssetManager) {
    companion object {
        /** L'ordre de lecture conseillé (le même que sur le site, §8.2) ; les autres sujets suivent. */
        /** Le même ordre que la page Aide du site (`serveur/web/aide.py`, SUJETS). */
        val ORDRE = listOf(
            "demarrer", "importer", "verifier", "formations", "setlists", "tablettes", "reglages-tablette",
            "lecture", "liseuse", "annotations", "pedale", "scene", "mise-a-jour", "tablette-pleine",
            "tablette-cassee", "ipad", "sauvegardes", "probleme",
        )
        private const val DOSSIER = "aide"
    }

    /** Les sujets présents, dans l'ordre conseillé. */
    fun sujets(): List<SujetAide> {
        val presents = (try { assets.list(DOSSIER) } catch (e: IOException) { null }).orEmpty()
            .filter { it.endsWith(".md") }
            .map { it.removeSuffix(".md") }
            .filter { MarkdownAide.SUJET.matches(it) }
        val tries = presents.sortedWith(compareBy({ ORDRE.indexOf(it).let { i -> if (i < 0) Int.MAX_VALUE else i } }, { it }))
        return tries.mapNotNull { s -> page(s)?.let { SujetAide(s, it.titre) } }
    }

    /** Une page, ou null si le sujet n'existe pas. */
    fun page(sujet: String): PageAide? {
        if (!MarkdownAide.SUJET.matches(sujet)) return null
        val texte = try {
            assets.open("$DOSSIER/$sujet.md").bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: IOException) {
            return null
        }
        return MarkdownAide.lire(sujet, texte)
    }
}
