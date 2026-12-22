package fr.partitions.lecteur.imports

import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.Locale

/**
 * Fabrique le PDF d'UNE page qui sert à afficher une photo reçue sur la tablette (§12.11). Ce PDF
 * n'est jamais envoyé au NAS : c'est l'original qui part, et le NAS fabrique son propre PDF.
 *
 * Il est construit comme le NAS le fait avec img2pdf (§3.5), pour que les annotations faites sur la
 * reçue (coordonnées de 0 à 1 dans la page affichée, §5.5) tombent au même endroit sur la partie rangée :
 * - une photo JPEG est insérée TELLE QUELLE (aucun ré-encodage, aucune perte) et son orientation EXIF
 *   devient le `/Rotate` de la page ;
 * - une autre image (PNG, HEIC) est d'abord décodée, posée sur fond blanc et ré-encodée en JPEG
 *   (le décodeur applique déjà son orientation) ;
 * - taille de la page : celle de l'image à sa résolution (96 ppp si elle n'en donne pas).
 *
 * Écrit à la main (quelques objets PDF) : pas de bibliothèque, et ça marche aussi dans les tests.
 */
object PdfAffichage {
    /** Résolution supposée d'une image qui n'en donne pas (celle d'img2pdf). */
    const val PPP_DEFAUT = 96.0

    /** Ce qu'il faut savoir d'un JPEG pour l'insérer dans un PDF. */
    data class InfosJpeg(
        val largeur: Int,
        val hauteur: Int,
        /** 1 = niveaux de gris, 3 = couleur (RVB/YCbCr), 4 = CMJN. */
        val composantes: Int,
        val bitsParComposante: Int,
        /** Marqueur Adobe (APP14) : un JPEG CMJN d'Adobe a ses valeurs inversées. */
        val adobe: Boolean,
        /** Résolution horizontale et verticale, en points par pouce (null : inconnue). */
        val pppX: Double?,
        val pppY: Double?,
    )

    /** Rotation de page (`/Rotate`, en degrés, sens horaire) pour une orientation EXIF (1 à 8). */
    fun rotationExif(orientation: Int): Int = when (orientation) {
        3, 4 -> 180
        5, 6 -> 90
        7, 8 -> 270
        else -> 0 // 1 (normale), 2 (miroir seul) ou inconnue
    }

    /** Lit l'en-tête d'un JPEG (dimensions, composantes, résolution) sans décoder l'image. */
    fun lireJpeg(entree: InputStream): InfosJpeg {
        val d = DataInputStream(entree.buffered())
        if (d.readUnsignedByte() != 0xFF || d.readUnsignedByte() != 0xD8) throw IOException("Ce fichier n'est pas un JPEG.")
        var adobe = false
        var pppX: Double? = null
        var pppY: Double? = null
        while (true) {
            var marqueur = d.readUnsignedByte()
            if (marqueur != 0xFF) throw IOException("JPEG mal formé.")
            while (marqueur == 0xFF) marqueur = d.readUnsignedByte() // octets de remplissage
            if (marqueur == 0xD8 || marqueur == 0x01 || marqueur in 0xD0..0xD7) continue // sans longueur
            if (marqueur == 0xD9) throw IOException("JPEG sans image.")
            val longueur = d.readUnsignedShort() - 2
            if (longueur < 0) throw IOException("JPEG mal formé.")
            val estSof = marqueur in 0xC0..0xCF && marqueur != 0xC4 && marqueur != 0xC8 && marqueur != 0xCC
            when {
                estSof -> {
                    val bits = d.readUnsignedByte()
                    val hauteur = d.readUnsignedShort()
                    val largeur = d.readUnsignedShort()
                    val composantes = d.readUnsignedByte()
                    if (largeur <= 0 || hauteur <= 0) throw IOException("JPEG sans dimensions.")
                    return InfosJpeg(largeur, hauteur, composantes, bits, adobe, pppX, pppY)
                }
                marqueur == 0xE0 && longueur >= 12 -> { // JFIF : unités et densité
                    val segment = ByteArray(longueur).also { d.readFully(it) }
                    if (String(segment, 0, 5, Charsets.ISO_8859_1) == "JFIF\u0000") {
                        val unites = segment[7].toInt() and 0xFF
                        val x = ((segment[8].toInt() and 0xFF) shl 8) or (segment[9].toInt() and 0xFF)
                        val y = ((segment[10].toInt() and 0xFF) shl 8) or (segment[11].toInt() and 0xFF)
                        val facteur = when (unites) {
                            1 -> 1.0 // points par pouce
                            2 -> 2.54 // points par centimètre
                            else -> null
                        }
                        if (facteur != null && x > 0 && y > 0) {
                            pppX = x * facteur
                            pppY = y * facteur
                        }
                    }
                }
                marqueur == 0xEE && longueur >= 5 -> {
                    val segment = ByteArray(longueur).also { d.readFully(it) }
                    adobe = String(segment, 0, 5, Charsets.ISO_8859_1) == "Adobe"
                }
                else -> passer(d, longueur)
            }
        }
    }

    /** Saute `n` octets (skipNBytes n'existe qu'à partir d'Android 14). */
    private fun passer(d: DataInputStream, n: Int) {
        var reste = n
        while (reste > 0) {
            val sautes = d.skipBytes(reste)
            if (sautes <= 0) {
                if (d.read() < 0) throw IOException("JPEG tronqué.")
                reste -= 1
            } else {
                reste -= sautes
            }
        }
    }

    /**
     * Écrit dans `sortie` le PDF d'une page qui montre l'image JPEG `jpeg` (octets insérés tels quels),
     * tournée de `rotation` degrés (0, 90, 180 ou 270 : orientation EXIF).
     */
    fun depuisJpeg(jpeg: ByteArray, sortie: File, rotation: Int = 0) {
        val infos = lireJpeg(jpeg.inputStream())
        ecrire(jpeg, infos, rotation, sortie)
    }

    private fun nombre(valeur: Double): String =
        String.format(Locale.ROOT, "%.4f", valeur).trimEnd('0').trimEnd('.')

    /** Le PDF lui-même : catalogue, pages, une page, l'image et le dessin de l'image. */
    private fun ecrire(jpeg: ByteArray, infos: InfosJpeg, rotation: Int, sortie: File) {
        val largeurPts = infos.largeur * 72.0 / (infos.pppX ?: PPP_DEFAUT)
        val hauteurPts = infos.hauteur * 72.0 / (infos.pppY ?: PPP_DEFAUT)
        val espace = when (infos.composantes) {
            1 -> "/DeviceGray"
            4 -> "/DeviceCMYK"
            else -> "/DeviceRGB"
        }
        val decodage = if (infos.composantes == 4 && infos.adobe) " /Decode [1 0 1 0 1 0 1 0]" else ""
        val dessin = "q\n${nombre(largeurPts)} 0 0 ${nombre(hauteurPts)} 0 0 cm\n/Im0 Do\nQ\n".toByteArray(Charsets.ISO_8859_1)
        val rotationPage = ((rotation % 360) + 360) % 360

        val pdf = ByteArrayOutputStream(jpeg.size + 2048)
        val positions = ArrayList<Int>()
        fun texte(t: String) = pdf.write(t.toByteArray(Charsets.ISO_8859_1))
        fun objet(contenu: String) {
            positions += pdf.size()
            texte("${positions.size} 0 obj\n$contenu\nendobj\n")
        }
        fun objetFlux(dictionnaire: String, octets: ByteArray) {
            positions += pdf.size()
            texte("${positions.size} 0 obj\n$dictionnaire\nstream\n")
            pdf.write(octets)
            texte("\nendstream\nendobj\n")
        }

        texte("%PDF-1.4\n%\u00E2\u00E3\u00CF\u00D3\n")
        objet("<< /Type /Catalog /Pages 2 0 R >>")
        objet("<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
        objet(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${nombre(largeurPts)} ${nombre(hauteurPts)}]" +
                (if (rotationPage != 0) " /Rotate $rotationPage" else "") +
                " /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>",
        )
        objetFlux(
            "<< /Type /XObject /Subtype /Image /Width ${infos.largeur} /Height ${infos.hauteur} /ColorSpace $espace" +
                " /BitsPerComponent ${infos.bitsParComposante}$decodage /Filter /DCTDecode /Length ${jpeg.size} >>",
            jpeg,
        )
        objetFlux("<< /Length ${dessin.size} >>", dessin)
        val debutXref = pdf.size()
        texte("xref\n0 ${positions.size + 1}\n0000000000 65535 f \n")
        positions.forEach { texte(String.format(Locale.ROOT, "%010d 00000 n \n", it)) }
        texte("trailer\n<< /Size ${positions.size + 1} /Root 1 0 R >>\nstartxref\n$debutXref\n%%EOF\n")

        // Écrit à côté puis renommé : un PDF à moitié écrit n'est jamais pris pour un bon.
        val partiel = File(sortie.parentFile, sortie.name + ".partiel")
        partiel.writeBytes(pdf.toByteArray())
        if (!partiel.renameTo(sortie)) {
            partiel.delete()
            throw IOException("Le PDF d'affichage n'a pas pu être enregistré.")
        }
    }
}
