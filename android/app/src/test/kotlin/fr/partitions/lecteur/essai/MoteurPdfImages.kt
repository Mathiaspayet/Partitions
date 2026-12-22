package fr.partitions.lecteur.essai

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import fr.partitions.lecteur.pdf.DocumentPdf
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.arr
import fr.partitions.noyau.double
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.int
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import java.io.File
import java.security.MessageDigest

/**
 * Le moteur PDF des tests (PdfRenderer n'existe pas sous Robolectric) : il reconnaît les PDF de
 * contrats/pdf à leur empreinte et « rend » leurs pages à partir des PNG de référence de
 * contrats/pdf/rendus (100 ppp), avec la même matrice que le vrai moteur.
 * Tout autre fichier est « illisible », comme un PDF abîmé.
 */
class MoteurPdfImages : MoteurPdf {
    private class Pdf(val nom: String, val tailles: List<Taille>, val rendus: List<File>)

    private val ppp: Double
    private val parEmpreinte: Map<String, Pdf>

    init {
        val index = Contrats.lire("pdf/rendus/index.json")
        ppp = index["ppp"].double!!
        parEmpreinte = PdfEssai.NOMS.associate { nom ->
            val tailles = PdfEssai.pages(nom).map { p -> p["taille"].arr.let { Taille(it[0].double!!, it[1].double!!) } }
            val rendus = index["rendus"].arr.filter { it.obj["pdf"].str == nom }
                .sortedBy { it.obj["page"].int!! }
                .map { File(Contrats.dossier, "pdf/rendus/" + it.obj["png"].str) }
            empreinte(File(Contrats.dossier, "pdf/$nom")) to Pdf(nom, tailles, rendus)
        }
    }

    override suspend fun ouvrir(fichier: File): DocumentPdf {
        val pdf = (if (fichier.isFile) parEmpreinte[empreinte(fichier)] else null)
            ?: throw PdfIllisible(PdfIllisible.TEXTE)
        return Document(pdf)
    }

    private inner class Document(private val pdf: Pdf) : DocumentPdf {
        override val nombrePages: Int get() = pdf.tailles.size

        override suspend fun taille(page: Int): Taille = pdf.tailles.getOrNull(page) ?: throw PdfIllisible("Page $page absente.")

        override suspend fun rendre(page: Int, cible: Bitmap, matrice: Matrix) {
            val png = BitmapFactory.decodeFile(pdf.rendus.getOrNull(page)?.absolutePath ?: throw PdfIllisible("Page $page absente."))
            cible.eraseColor(Color.WHITE)
            Canvas(cible).apply {
                concat(matrice)
                // Les PNG sont à `ppp` points par pouce ; la matrice attend des points PDF (72 par pouce).
                scale((72.0 / ppp).toFloat(), (72.0 / ppp).toFloat())
                drawBitmap(png, 0f, 0f, Paint(Paint.FILTER_BITMAP_FLAG))
            }
            png.recycle()
        }

        override fun close() = Unit
    }

    companion object {
        fun empreinte(fichier: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            fichier.inputStream().use { entree ->
                val tampon = ByteArray(64 * 1024)
                while (true) {
                    val n = entree.read(tampon)
                    if (n < 0) break
                    md.update(tampon, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
