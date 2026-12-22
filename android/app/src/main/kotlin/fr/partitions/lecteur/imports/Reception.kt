package fr.partitions.lecteur.imports

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import android.media.ExifInterface
import android.net.Uri
import android.provider.OpenableColumns
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.UUID
import kotlin.math.max

/**
 * Un fichier à recevoir : son nom (affiché, puis envoyé au NAS), le type annoncé par l'appli qui le
 * partage (indicatif seulement) et de quoi le lire.
 */
class SourceRecue(val nom: String?, val typeAnnonce: String?, val ouvrir: () -> InputStream) {
    companion object {
        fun depuisFichier(fichier: File, nom: String = fichier.name, typeAnnonce: String? = null) =
            SourceRecue(nom, typeAnnonce) { fichier.inputStream() }

        /**
         * Un fichier partagé, choisi ou scanné (adresse `content://` ou `file://`). Il est lu tout de
         * suite après : l'autorisation de lecture donnée par l'autre appli ne dure pas.
         */
        fun depuisUri(contexte: Context, uri: Uri, nom: String? = null): SourceRecue {
            val resolveur = contexte.contentResolver
            val nomLu = nom ?: runCatching {
                resolveur.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                    if (c.moveToFirst() && !c.isNull(0)) c.getString(0) else null
                }
            }.getOrNull() ?: uri.lastPathSegment
            val type = runCatching { resolveur.getType(uri) }.getOrNull()
            return SourceRecue(nomLu, type) {
                resolveur.openInputStream(uri) ?: throw IOException("Le fichier partagé ne peut pas être ouvert.")
            }
        }
    }
}

/** Pourquoi un fichier n'a pas été ajouté aux partitions reçues. */
enum class MotifRefus {
    /** Ni PDF, ni JPEG, PNG ou HEIC. */
    TYPE,

    /** Fichier de 0 octet. */
    VIDE,

    /** Impossible de le lire (autorisation perdue, fichier introuvable…). */
    ILLISIBLE,

    /** Plus de place sur la tablette. */
    PLACE,

    /** Le même fichier est déjà dans les partitions reçues. */
    DEJA_RECUE,

    /** Le même fichier a déjà été reçu, puis rangé dans la bibliothèque (il n'est plus dans la liste). */
    DEJA_RANGEE,
}

/** Ce qu'a donné une réception : les partitions ajoutées et les fichiers refusés (avec leur motif). */
data class BilanReception(val recues: List<EnvoiImport>, val refus: List<Refus>) {
    /** `oeuvre` : pour [MotifRefus.DEJA_RANGEE], le titre de l'œuvre où la partition a été rangée (si elle est sur la tablette). */
    data class Refus(val nom: String, val motif: MotifRefus, val oeuvre: String? = null)

    val vide: Boolean get() = recues.isEmpty() && refus.isEmpty()
}

/** Décode une image (PNG, HEIC) pour fabriquer son PDF d'affichage ; null si l'appareil ne sait pas. */
fun interface DecodeurImage {
    fun decoder(fichier: File, type: TypeRecu): Bitmap?
}

/** Le décodeur de la tablette : ImageDecoder (applique l'orientation d'une photo HEIC), sinon BitmapFactory. */
object DecodeurImageAndroid : DecodeurImage {
    /** Plus grand côté du PDF d'affichage, en pixels : bien assez pour lire, sans saturer la mémoire. */
    const val COTE_MAX = 4096

    override fun decoder(fichier: File, type: TypeRecu): Bitmap? {
        val parImageDecoder = runCatching {
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(fichier)) { decodeur, info, _ ->
                decodeur.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val cote = max(info.size.width, info.size.height)
                if (cote > COTE_MAX) {
                    val f = COTE_MAX.toDouble() / cote
                    decodeur.setTargetSize((info.size.width * f).toInt().coerceAtLeast(1), (info.size.height * f).toInt().coerceAtLeast(1))
                }
            }
        }.getOrNull()
        if (parImageDecoder != null) return parImageDecoder
        return runCatching {
            val bornes = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(fichier.absolutePath, bornes)
            var echantillon = 1
            while (max(bornes.outWidth, bornes.outHeight) / echantillon > COTE_MAX) echantillon *= 2
            BitmapFactory.decodeFile(fichier.absolutePath, BitmapFactory.Options().apply { inSampleSize = echantillon })
        }.getOrNull()
    }
}

/** Orientation EXIF d'une photo (1 = normale ; 6 = à tourner de 90° ; 0 : inconnue). */
fun orientationExif(fichier: File): Int =
    runCatching { ExifInterface(fichier.absolutePath).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL) }
        .getOrDefault(0)

/**
 * La réception d'une partition sur la tablette (§12.11) : partage depuis une autre appli, bouton
 * « Importer des fichiers » ou « Scanner ».
 *
 * Pour chaque fichier, AUSSITÔT :
 * 1. copie dans `filesDir/envois/<uuid>.<ext>` (avec son empreinte SHA-256), l'original n'est jamais modifié ;
 * 2. type reconnu à ses premiers octets (PDF, JPEG, PNG, HEIC) : tout autre fichier est refusé ;
 * 3. une image reçoit un PDF d'une page fabriqué pour l'affichage seulement (`<uuid>-affichage.pdf`,
 *    orientation EXIF appliquée, voir [PdfAffichage]) ; c'est l'original qui partira au NAS ;
 * 4. une ligne [EnvoiImport] est créée (état « à envoyer ») : la partition est lisible, annotable et
 *    ajoutable à une setlist tout de suite, sans réseau. La synchro l'enverra (voir [SuiviRecues]).
 *
 * Rien ici n'affiche de message : l'écran montre le [BilanReception].
 */
class Reception(
    private val conteneur: Conteneur,
    private val decodeur: DecodeurImage = DecodeurImageAndroid,
    private val orientation: (File) -> Int = ::orientationExif,
    private val nouvelUuid: () -> String = { UUID.randomUUID().toString() },
) {
    companion object {
        /** Une réception à la fois (le contrôle « déjà reçue » doit voir les précédentes). */
        private val VERROU = Mutex()

        /** Suffixe du PDF d'affichage d'une image reçue. */
        const val SUFFIXE_AFFICHAGE = "-affichage.pdf"

        /** Nom donné à un fichier qui arrive sans nom. */
        fun nomParDefaut(type: TypeRecu?) = "Partition reçue" + (type?.let { ".${it.extension}" } ?: "")

        /** Nom affiché et envoyé : sans chemin, sans caractères de contrôle, 200 caractères au plus. */
        fun nettoyerNom(nom: String?, type: TypeRecu?): String {
            val propre = nom.orEmpty().substringAfterLast('/').substringAfterLast('\\')
                .filter { !it.isISOControl() }.trim().take(200)
            return propre.ifEmpty { nomParDefaut(type) }
        }
    }

    private val dossiers get() = conteneur.dossiers

    /** Reçoit des fichiers. Ceux qui ne conviennent pas sont refusés un par un, sans bloquer les autres. */
    suspend fun recevoir(sources: List<SourceRecue>): BilanReception = withContext(conteneur.io) {
        VERROU.withLock {
            dossiers.creer()
            val recues = ArrayList<EnvoiImport>()
            val refus = ArrayList<BilanReception.Refus>()
            for (source in sources) {
                when (val resultat = recevoirUn(source)) {
                    is Resultat.Recue -> recues += resultat.envoi
                    is Resultat.Refusee -> refus += BilanReception.Refus(resultat.nom, resultat.motif, resultat.oeuvre)
                }
            }
            BilanReception(recues, refus)
        }
    }

    private sealed interface Resultat {
        data class Recue(val envoi: EnvoiImport) : Resultat
        data class Refusee(val nom: String, val motif: MotifRefus, val oeuvre: String? = null) : Resultat
    }

    private fun refuser(nom: String, motif: MotifRefus, partiel: File?, detail: String? = null, oeuvre: String? = null): Resultat {
        partiel?.delete()
        conteneur.journal(NiveauxJournal.INFO, "Fichier reçu refusé ($motif) : $nom" + (detail?.let { " — $it" } ?: ""))
        return Resultat.Refusee(nom, motif, oeuvre)
    }

    /** Le titre de l'œuvre où le NAS a rangé une reçue, si elle est sur la tablette (sinon null). */
    private fun oeuvreRangee(envoi: EnvoiImport): String? {
        val base = conteneur.base
        val partie = envoi.uuidPartie?.let { base.parties().parUuid(it) }?.takeIf { !it.sync.supprime }?.oeuvre
        return (lireListe(envoi.oeuvres) + listOfNotNull(partie))
            .firstNotNullOfOrNull { o -> base.oeuvres().parUuid(o)?.takeIf { !it.sync.supprime }?.titre }
    }

    private suspend fun recevoirUn(source: SourceRecue): Resultat {
        val uuid = nouvelUuid()
        val nomProvisoire = nettoyerNom(source.nom, null)
        val partiel = File(dossiers.envois, "$uuid.reception")

        // 1. Copie immédiate, empreinte calculée au passage.
        val empreinte = MessageDigest.getInstance("SHA-256")
        val entete = ByteArray(TypeRecu.OCTETS_ENTETE)
        var lus = 0
        val taille: Long
        try {
            source.ouvrir().use { entree ->
                partiel.outputStream().use { sortie ->
                    val tampon = ByteArray(64 * 1024)
                    var total = 0L
                    while (true) {
                        val n = entree.read(tampon)
                        if (n < 0) break
                        if (lus < entete.size) {
                            val k = minOf(n, entete.size - lus)
                            System.arraycopy(tampon, 0, entete, lus, k)
                            lus += k
                        }
                        empreinte.update(tampon, 0, n)
                        sortie.write(tampon, 0, n)
                        total += n
                    }
                    taille = total
                }
            }
        } catch (e: IOException) {
            val plein = dossiers.envois.usableSpace < 1024L * 1024L
            return refuser(nomProvisoire, if (plein) MotifRefus.PLACE else MotifRefus.ILLISIBLE, partiel, e.message)
        } catch (e: SecurityException) {
            return refuser(nomProvisoire, MotifRefus.ILLISIBLE, partiel, e.message)
        }
        if (taille == 0L) return refuser(nomProvisoire, MotifRefus.VIDE, partiel)

        // 2. Type reconnu aux premiers octets.
        val type = TypeRecu.detecter(entete, lus) ?: return refuser(nomProvisoire, MotifRefus.TYPE, partiel, "type annoncé : ${source.typeAnnonce}")
        val nom = nettoyerNom(source.nom, type)
        val sha256 = empreinte.digest().joinToString("") { "%02x".format(it) }

        // Le même fichier déjà reçu (et pas supprimé) : on ne le duplique pas. S'il a déjà été rangé (il a
        // quitté la liste « Reçues »), le message parle de la bibliothèque, pas de la liste.
        val deja = conteneur.base.envois().tous().filter { it.sha256 == sha256 && it.etat != EtatsEnvoi.SUPPRIMEE }
        if (deja.any { it.etat != EtatsEnvoi.RANGEE }) return refuser(nom, MotifRefus.DEJA_RECUE, partiel)
        deja.firstOrNull()?.let { rangee -> return refuser(nom, MotifRefus.DEJA_RANGEE, partiel, oeuvre = oeuvreRangee(rangee)) }

        // 3. La copie prend son nom définitif (un nom neuf : rien n'est écrasé).
        val copie = File(dossiers.envois, "$uuid.${type.extension}")
        if (copie.exists() || !partiel.renameTo(copie)) return refuser(nom, MotifRefus.ILLISIBLE, partiel, "renommage impossible")

        // 4. De quoi l'afficher.
        var cheminAffichage: String? = null
        var nbPages = 0
        if (type == TypeRecu.PDF) {
            nbPages = runCatching { conteneur.moteurPdf.ouvrir(copie).use { it.nombrePages } }.getOrElse {
                // Protégé ou abîmé pour Android : gardé quand même, le NAS saura peut-être le lire.
                conteneur.journal(NiveauxJournal.ATTENTION, "PDF reçu illisible sur la tablette : $nom")
                0
            }
        } else {
            val affichage = File(dossiers.envois, uuid + SUFFIXE_AFFICHAGE)
            val fait = runCatching { fabriquerAffichage(copie, type, affichage) }.getOrElse {
                conteneur.journal(NiveauxJournal.ATTENTION, "Aperçu impossible pour la photo reçue $nom : ${it.message}")
                false
            }
            if (fait) {
                cheminAffichage = relatif(affichage)
                nbPages = 1
            }
        }

        // 5. La ligne EnvoiImport : la partition est dans « Reçues », prête à lire et à envoyer.
        val envoi = EnvoiImport(
            uuid = uuid,
            uuidPartie = nouvelUuid(),
            nom = nom,
            typeMime = type.mime,
            taille = taille,
            sha256 = sha256,
            chemin = relatif(copie),
            cheminAffichage = cheminAffichage,
            nbPages = nbPages,
            etat = EtatsEnvoi.A_ENVOYER,
            creeLe = OutilsJson.texteDate(conteneur.horloges.maintenant()),
        )
        conteneur.base.envois().ecrire(envoi)
        conteneur.journal(NiveauxJournal.INFO, "Partition reçue : $nom (${type.libelle}, $taille octets)")
        return Resultat.Recue(envoi)
    }

    private fun relatif(fichier: File): String = fichier.relativeTo(dossiers.racine).invariantSeparatorsPath

    /** Le PDF d'affichage d'une image : JPEG inséré tel quel, sinon image décodée puis ré-encodée. */
    private fun fabriquerAffichage(copie: File, type: TypeRecu, sortie: File): Boolean {
        if (type == TypeRecu.JPEG) {
            PdfAffichage.depuisJpeg(copie.readBytes(), sortie, PdfAffichage.rotationExif(orientation(copie)))
            return true
        }
        val image = decodeur.decoder(copie, type) ?: return false
        try {
            PdfAffichage.depuisJpeg(enJpeg(image), sortie, 0)
        } finally {
            image.recycle()
        }
        return true
    }

    /** Image posée sur fond blanc (la transparence d'un PNG devient blanche) puis encodée en JPEG. */
    private fun enJpeg(image: Bitmap): ByteArray {
        val fond = Bitmap.createBitmap(image.width, image.height, Bitmap.Config.ARGB_8888)
        try {
            Canvas(fond).apply {
                drawColor(Color.WHITE)
                drawBitmap(image, 0f, 0f, null)
            }
            val sortie = ByteArrayOutputStream()
            if (!fond.compress(Bitmap.CompressFormat.JPEG, 92, sortie)) throw IOException("Encodage JPEG impossible.")
            return sortie.toByteArray()
        } finally {
            fond.recycle()
        }
    }
}

/** La partition reçue s'ouvre-t-elle sur la tablette ? (PDF lisible par Android, ou photo avec son aperçu). */
val EnvoiImport.lisibleSurTablette: Boolean
    get() = if (typeMime == TypeRecu.PDF.mime) nbPages > 0 else cheminAffichage != null

/** Extensions retirées du nom pour l'affichage. */
private val EXTENSIONS_CONNUES = setOf("pdf", "jpg", "jpeg", "png", "heic", "heif")

/** Le titre affiché d'une reçue : son nom sans l'extension (« Valse.pdf » → « Valse »). */
val EnvoiImport.titre: String
    get() {
        val point = nom.lastIndexOf('.')
        return if (point > 0 && nom.substring(point + 1).lowercase() in EXTENSIONS_CONNUES) nom.substring(0, point) else nom
    }
