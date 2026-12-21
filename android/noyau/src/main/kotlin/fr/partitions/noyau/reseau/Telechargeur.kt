package fr.partitions.noyau.reseau

import okhttp3.Response
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.FileAlreadyExistsException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.Locale

/** Ce qui sait ouvrir un fichier du NAS à partir d'un octet donné (le [ClientApi], ou un faux en test). */
interface SourceFichiers {
    /** `Range: bytes=<debut>-` et `If-Range: "<etag>"` quand `debut` > 0 ; la réponse est rendue ouverte. */
    fun ouvrir(chemin: String, debut: Long = 0, etag: String? = null): Response
}

/**
 * Téléchargement des PDF (architecture §12.4) : `<sha256>.partiel`, reprise par `Range`, contrôle de la
 * taille puis du SHA-256, puis renommage en `<sha256>.pdf`. Un fichier n'est utilisé qu'une fois son
 * empreinte vérifiée. Un `.pdf` déjà présent n'est jamais écrasé (son nom est son empreinte).
 *
 * Un objet par synchro : il retient les fichiers altérés sur le NAS (409), qu'on ne redemande pas avant
 * la synchro suivante.
 *
 * @param placeLibre octets libres du stockage (`StatFs(filesDir).availableBytes` dans l'appli).
 */
class Telechargeur(
    private val dossier: File,
    private val source: SourceFichiers,
    private val placeLibre: () -> Long,
    private val marge: Long = MARGE,
    private val extension: String = "pdf",
) {
    companion object {
        const val MARGE = 500L * 1024 * 1024
        const val ESSAIS = 3
        private const val TAMPON = 64 * 1024

        /** « 1,3 » pour 1,3 Go (arrondi au dixième supérieur, jamais « 0 »). */
        fun enGo(octets: Long): String {
            val dixiemes = maxOf(1L, (octets + 100_000_000L - 1) / 100_000_000L)
            return String.format(Locale.FRANCE, "%d,%d", dixiemes / 10, dixiemes % 10).removeSuffix(",0")
        }

        fun sha256(fichier: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            fichier.inputStream().use { entree ->
                val tampon = ByteArray(TAMPON)
                while (true) {
                    val n = entree.read(tampon)
                    if (n < 0) break
                    md.update(tampon, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }

    /** L'issue d'un téléchargement. */
    sealed interface Issue {
        /** Le fichier est là, empreinte vérifiée. */
        data class Pret(val fichier: File) : Issue

        /** Arrêt : la place manque (message visible). */
        data class PlaceInsuffisante(val manque: Long) : Issue {
            val message: String get() = "Place insuffisante : il manque ${enGo(manque)} Go."
        }

        /** Empreinte fausse trois fois de suite : erreur visible. */
        data object Abime : Issue {
            const val MESSAGE = "Fichier abîmé sur le NAS."
        }

        /** 409 `fichier_altere` : pas de nouvel essai avant la synchro suivante. */
        data object Altere : Issue

        /** 503 `fichier_indisponible` : le partiel est gardé, on réessaiera plus tard. */
        data class Indisponible(val reessayerDansS: Long?) : Issue

        /** 404 : le NAS n'a pas (ou plus) ce fichier. */
        data object Introuvable : Issue

        /** Coupure réseau ou NAS éteint : le partiel est gardé pour la reprise. */
        data class Interrompu(val cause: IOException?) : Issue

        /** Autre refus du NAS (rare). */
        data class Refus(val erreur: ErreurApi) : Issue
    }

    private val alteres = mutableSetOf<String>()

    fun fichier(sha256: String) = File(dossier, "$sha256.$extension")

    fun partiel(sha256: String) = File(dossier, "$sha256.partiel")

    fun present(sha256: String) = fichier(sha256).isFile

    /**
     * Télécharge un fichier (s'il n'est pas déjà là). Un 401 ou un 426 remonte en [ErreurApi] : c'est le
     * moteur qui suspend la synchro, sans rien effacer.
     */
    fun telecharger(sha256: String, taille: Long, chemin: String = "/fichiers/$sha256"): Issue {
        val final = fichier(sha256)
        if (final.isFile) return Issue.Pret(final)
        if (sha256 in alteres) return Issue.Altere
        dossier.mkdirs()
        val partiel = partiel(sha256)
        repeat(ESSAIS) {
            var debut = if (partiel.isFile) partiel.length() else 0L
            if (debut > taille) {
                partiel.delete() // partiel plus long que le fichier : inutilisable
                debut = 0
            }
            val manque = (taille - debut) + marge - placeLibre()
            if (manque > 0) return Issue.PlaceInsuffisante(manque)

            val reponse = try {
                source.ouvrir(chemin, debut, if (debut > 0) sha256 else null)
            } catch (e: IOException) {
                return Issue.Interrompu(e)
            }
            val ajout: Boolean
            reponse.use {
                when (it.code) {
                    206 -> {
                        if (debutDePlage(it) != debut) {
                            partiel.delete() // plage inattendue : on repart de zéro au prochain essai
                            return@repeat
                        }
                        ajout = true
                    }
                    200 -> ajout = false // fichier entier (If-Range ne concorde plus) : on tronque
                    416 -> {
                        partiel.delete()
                        return@repeat
                    }
                    409 -> {
                        alteres += sha256
                        return Issue.Altere
                    }
                    503 -> return Issue.Indisponible(it.header("Retry-After")?.toLongOrNull())
                    404 -> return Issue.Introuvable
                    else -> {
                        val erreur = ErreurApi.depuis(it)
                        if (erreur.jetonRefuse || erreur.miseAJourRequise) throw erreur
                        return Issue.Refus(erreur)
                    }
                }
                try {
                    FileOutputStream(partiel, ajout).use { sortie -> it.body.byteStream().copyTo(sortie, TAMPON) }
                } catch (e: IOException) {
                    return Issue.Interrompu(e) // ce qui est arrivé reste dans le partiel
                }
            }
            val longueur = partiel.length()
            if (longueur < taille) return Issue.Interrompu(null)
            if (longueur > taille || !sha256(partiel).equals(sha256, ignoreCase = true)) {
                partiel.delete() // empreinte fausse : on recommence (au plus 3 essais)
                return@repeat
            }
            return Issue.Pret(installer(partiel, final))
        }
        return Issue.Abime
    }

    /** Lien dur puis effacement du partiel : jamais d'écrasement d'un fichier existant. */
    private fun installer(partiel: File, final: File): File {
        try {
            Files.createLink(final.toPath(), partiel.toPath())
        } catch (e: FileAlreadyExistsException) {
            // Déjà là (même empreinte, donc même contenu) : rien à faire.
        } catch (e: UnsupportedOperationException) {
            if (!final.exists()) Files.move(partiel.toPath(), final.toPath(), StandardCopyOption.ATOMIC_MOVE)
        } catch (e: IOException) {
            if (!final.exists()) Files.move(partiel.toPath(), final.toPath(), StandardCopyOption.ATOMIC_MOVE)
        }
        if (partiel.exists()) partiel.delete()
        return final
    }

    private fun debutDePlage(reponse: Response): Long? =
        reponse.header("Content-Range")?.removePrefix("bytes ")?.substringBefore('-')?.trim()?.toLongOrNull()

    /** Un fichier à télécharger, dans l'ordre voulu (§12.4). */
    data class AFaire(val sha256: String, val taille: Long)

    /** Le résultat d'une passe : issue de chaque fichier tenté, et la raison de l'arrêt éventuel. */
    data class Passe(val issues: Map<String, Issue>, val arret: Issue?) {
        val prets: Int get() = issues.values.count { it is Issue.Pret }
    }

    /**
     * Télécharge la liste dans l'ordre ; `arrete` est consulté entre deux fichiers (le `isStopped` du
     * worker). La passe s'arrête net si la place manque ou si le NAS ne répond plus.
     */
    fun telechargerTout(liste: List<AFaire>, arrete: () -> Boolean = { false }, progression: (Int, Int) -> Unit = { _, _ -> }): Passe {
        val issues = LinkedHashMap<String, Issue>()
        for ((i, f) in liste.withIndex()) {
            if (arrete()) return Passe(issues, null)
            val issue = telecharger(f.sha256, f.taille)
            issues[f.sha256] = issue
            progression(i + 1, liste.size)
            if (issue is Issue.PlaceInsuffisante || issue is Issue.Interrompu) return Passe(issues, issue)
        }
        return Passe(issues, null)
    }
}
