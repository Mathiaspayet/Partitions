package fr.partitions.lecteur.donnees

import java.io.File

/**
 * Les dossiers de l'appli sur la tablette (architecture §12.4), tous sous `filesDir` (jamais dans
 * `cacheDir`, que le système peut vider) :
 * - `fichiers/<sha256>.pdf` : les PDF de la bibliothèque (vérifiés) ;
 * - `envois/<uuid>.<ext>` : les partitions reçues sur la tablette (§12.11) ;
 * - `miniatures/<sha256>.jpg` : les vignettes de la bibliothèque ;
 * - `maj/` : l'APK de mise à jour en cours de téléchargement.
 */
class Dossiers(val racine: File) {
    val fichiers = File(racine, "fichiers")
    val envois = File(racine, "envois")
    val miniatures = File(racine, "miniatures")
    val maj = File(racine, "maj")

    /** Le PDF d'une empreinte (il n'existe que si le téléchargement a été vérifié). */
    fun pdf(sha256: String) = File(fichiers, "$sha256.pdf")

    fun miniature(sha256: String) = File(miniatures, "$sha256.jpg")

    /** Crée les dossiers manquants (sans rien effacer). */
    fun creer(): Dossiers {
        listOf(fichiers, envois, miniatures, maj).forEach { it.mkdirs() }
        return this
    }
}
