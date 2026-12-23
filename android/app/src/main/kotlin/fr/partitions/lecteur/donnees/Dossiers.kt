package fr.partitions.lecteur.donnees

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File

/**
 * Les dossiers de l'appli sur la tablette (architecture §12.4), tous sous `filesDir` (jamais dans
 * `cacheDir`, que le système peut vider) :
 * - `fichiers/<sha256>.pdf` : les PDF de la bibliothèque (vérifiés) ;
 * - `envois/<uuid>.<ext>` : les partitions reçues sur la tablette (§12.11) ;
 * - `miniatures/<sha256>-titre.jpg` : le haut de la première page que montre la partie (titre et premières portées), et
 *   à côté `<sha256>-titre.txt`, la page et la rotation demandées ; `<sha256>.jpg` : l'ancienne vignette, encore montrée
 *   en attendant ;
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

    fun miniatureTitre(sha256: String) = File(miniatures, "$sha256-titre.jpg")

    /** Ce qui a été demandé au NAS pour [miniatureTitre] : une page tournée ou un ordre changé la fait retélécharger. */
    fun reglageMiniature(sha256: String) = File(miniatures, "$sha256-titre.txt")

    private val arrivages = MutableStateFlow(0)

    /** Change quand la synchro a posé de nouvelles miniatures : une liste déjà affichée les relit. */
    val miniaturesPosees: StateFlow<Int> = arrivages

    fun signalerMiniatures() {
        arrivages.value += 1
    }

    /** Crée les dossiers manquants (sans rien effacer). */
    fun creer(): Dossiers {
        listOf(fichiers, envois, miniatures, maj).forEach { it.mkdirs() }
        return this
    }
}
