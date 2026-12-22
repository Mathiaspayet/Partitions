package fr.partitions.lecteur.integration

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import fr.partitions.lecteur.essai.MoteurPdfImages
import fr.partitions.lecteur.pdf.DocumentPdf
import fr.partitions.lecteur.pdf.MoteurPdf
import fr.partitions.lecteur.pdf.PdfIllisible
import fr.partitions.noyau.geometrie.Taille
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.nio.file.Files
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/**
 * Le moteur PDF de l'essai de bout en bout : PdfRenderer n'existe pas sous Robolectric, et les PDF
 * reçus du vrai serveur (extraits sans perte du jeu d'essai) ne sont pas ceux de `contrats/pdf`. Ils
 * sont donc rendus par pypdfium2 — PDFium, le même moteur que PdfRenderer sur la tablette — dans le
 * Python du serveur : chaque page en PNG à 100 ppp (une fois par fichier), puis dessinée avec la
 * matrice du lecteur, exactement comme [MoteurPdfImages].
 */
class MoteurPdfPdfium(private val python: String) : MoteurPdf {
    private class Rendus(val tailles: List<Taille>, val pages: List<File>)

    private val cache: File = Files.createTempDirectory("partitions-rendus").toFile()
    private val rendus = ConcurrentHashMap<String, Rendus>()

    /** Nombre de fichiers rendus par PDFium (pour vérifier que le lecteur a bien lu les PDF téléchargés). */
    val fichiersRendus: Int get() = rendus.size

    override suspend fun ouvrir(fichier: File): DocumentPdf {
        if (!fichier.isFile) throw PdfIllisible(PdfIllisible.TEXTE)
        val empreinte = MoteurPdfImages.empreinte(fichier)
        val r = rendus.getOrPut(empreinte) { rendre(fichier, File(cache, empreinte)) }
        return object : DocumentPdf {
            override val nombrePages: Int get() = r.tailles.size

            override suspend fun taille(page: Int): Taille = r.tailles.getOrNull(page) ?: throw PdfIllisible("Page $page absente.")

            override suspend fun rendre(page: Int, cible: Bitmap, matrice: Matrix) {
                val png = BitmapFactory.decodeFile(r.pages.getOrNull(page)?.absolutePath ?: throw PdfIllisible("Page $page absente."))
                cible.eraseColor(Color.WHITE)
                Canvas(cible).apply {
                    concat(matrice)
                    scale((72.0 / PPP).toFloat(), (72.0 / PPP).toFloat())
                    drawBitmap(png, 0f, 0f, Paint(Paint.FILTER_BITMAP_FLAG))
                }
                png.recycle()
            }

            override fun close() = Unit
        }
    }

    /** Rend toutes les pages de [pdf] dans [dossier] (`<n>.png`) et lit leurs tailles en points PDF. */
    private fun rendre(pdf: File, dossier: File): Rendus {
        dossier.mkdirs()
        val code = """
            import json, sys, pypdfium2
            doc = pypdfium2.PdfDocument(sys.argv[1])
            tailles = []
            for i in range(len(doc)):
                page = doc[i]
                tailles.append(list(page.get_size()))
                page.render(scale=$PPP / 72, draw_annots=True).to_pil().convert("RGB").save(f"{sys.argv[2]}/{i}.png")
            print(json.dumps(tailles))
        """.trimIndent()
        val p = ProcessBuilder(python, "-I", "-c", code, pdf.absolutePath, dossier.absolutePath).redirectErrorStream(true).start()
        val sortie = p.inputStream.bufferedReader().readText()
        if (!p.waitFor(120, TimeUnit.SECONDS) || p.exitValue() != 0) throw PdfIllisible("PDFium n'a pas pu lire ${pdf.name} : $sortie")
        val tailles = Json.parseToJsonElement(sortie.trim().lines().last()).jsonArray.map {
            val (l, h) = it.jsonArray.map { v -> v.jsonPrimitive.double }
            Taille(l, h)
        }
        return Rendus(tailles, tailles.indices.map { File(dossier, "$it.png") })
    }

    fun effacer() {
        cache.deleteRecursively()
    }

    companion object {
        const val PPP = 100
    }
}
