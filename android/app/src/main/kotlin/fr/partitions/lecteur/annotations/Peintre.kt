package fr.partitions.lecteur.annotations

import android.content.res.AssetManager
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.Point
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.contentOrNull
import kotlin.math.max
import kotlin.math.min

/**
 * Dessine les annotations (§5.5) sur un Canvas Android, en pixels de la vue de lecture, avec les mêmes
 * règles que le lecteur web (serveur/lecteur/static/lecteur/annotations.mjs) :
 * - trait et surligneur : chaque point suit la page (rotation comprise) ; largeur = épaisseur ×
 *   (0,5 + 0,5 × pression) × largeur de la page × échelle ; bouts et jonctions arrondis ; surligneur à
 *   35 % d'opacité par défaut ;
 * - texte et symbole : seul le point d'ancrage suit la page, le dessin reste droit à l'écran. Texte :
 *   (x, y) = coin haut gauche, « taille » = hauteur d'une ligne, police Noto Sans (corps = hauteur de
 *   ligne / (ascendante + descendante), ligne de base à l'ascendante sous le haut de la ligne).
 *   Symbole : (x, y) = centre, « taille » = hauteur de la boîte 100 × 100 du dessin ;
 * - lien : cadre pointillé discret, avec son libellé.
 *
 * Une donnée illisible ou un type inconnu (version plus récente de l'appli) ne dessine rien, sans erreur.
 */
class Peintre(private val assets: AssetManager?, private val police: Typeface, private val eink: Boolean = false) {
    private val crayon = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val remplissage = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val ecriture = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = police }
    private val cadre = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val chemin = Path()

    companion object {
        /** Liens de saut, lasso, cadre d'une sélection : le même bleu que le lecteur web (annotations.mjs). */
        val BLEU_LIEN = Color.rgb(31, 58, 95)

        const val OPACITE_SURLIGNEUR = 0.35
        const val EPAISSEUR_TRAIT = 0.003
        const val EPAISSEUR_SURLIGNEUR = 0.015

        /** « #RRGGBB » → couleur Android (noir si la valeur est absente ou mal écrite). */
        fun couleur(texte: String?, defaut: Int = Color.BLACK): Int {
            if (texte == null || !Regex("#[0-9a-fA-F]{6}").matches(texte)) return defaut
            return (0xFF000000L or texte.substring(1).toLong(16)).toInt()
        }

        private fun nombre(o: JsonObject, cle: String, defaut: Double): Double {
            val v = (o[cle] as? JsonPrimitive)?.doubleOrNull ?: return defaut
            return if (v.isFinite()) v else defaut
        }

        private fun texte(o: JsonObject, cle: String): String? = (o[cle] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull

        /** Points [x, y, pression] valides d'un trait (pression 1 si absente). */
        fun points(o: JsonObject): List<DoubleArray> = (o["points"] as? JsonArray).orEmpty().mapNotNull { p ->
            val liste = p as? JsonArray ?: return@mapNotNull null
            if (liste.size < 2) return@mapNotNull null
            val x = (liste[0] as? JsonPrimitive)?.doubleOrNull ?: return@mapNotNull null
            val y = (liste[1] as? JsonPrimitive)?.doubleOrNull ?: return@mapNotNull null
            if (!x.isFinite() || !y.isFinite()) return@mapNotNull null
            val pression = (liste.getOrNull(2) as? JsonPrimitive)?.doubleOrNull?.takeIf { it.isFinite() } ?: 1.0
            doubleArrayOf(x, y, pression)
        }
    }

    /** Hauteur de ligne de la police pour un corps de 1 (ascendante + descendante, 1,362 pour Noto Sans). */
    private val ligneParCorps: Float
    private val ascendanteParCorps: Float

    init {
        ecriture.textSize = 1000f
        val m = ecriture.fontMetrics
        ligneParCorps = (m.descent - m.ascent) / 1000f
        ascendanteParCorps = -m.ascent / 1000f
    }

    private fun alpha(opacite: Double, attenuation: Float): Int = (255 * min(1.0, max(0.0, opacite)) * attenuation).toInt().coerceIn(0, 255)

    private fun ecran(page: PageAffichee, x: Double, y: Double): Point = page.versEcran(Point(x, y))

    /** Largeur de la page en points du repère (base des épaisseurs et des tailles, §5.5). */
    private fun largeur(page: PageAffichee) = page.tailleRepere.largeur

    /**
     * Dessine une annotation. `attenuation` < 1 rend l'annotation plus pâle (couche de l'autre compte,
     * en lecture seule) ; (dx, dy) la décale de cette quantité du repère (aperçu d'un déplacement).
     */
    fun dessiner(canvas: Canvas, type: String, dessin: JsonObject, page: PageAffichee, attenuation: Float = 1f, dx: Double = 0.0, dy: Double = 0.0) {
        sansErreur {
            when (type) {
                "trait" -> trait(canvas, dessin, page, false, attenuation, dx, dy)
                "surligneur" -> trait(canvas, dessin, page, true, attenuation, dx, dy)
                "texte" -> texte(canvas, dessin, page, attenuation, dx, dy)
                "symbole" -> symbole(canvas, dessin, page, attenuation, dx, dy)
                "lien" -> lien(canvas, dessin, page, attenuation, dx, dy)
                else -> Unit // type inconnu : ignoré (§6.7)
            }
        }
    }

    private fun trait(canvas: Canvas, d: JsonObject, page: PageAffichee, surligneur: Boolean, attenuation: Float, dx: Double, dy: Double) {
        val points = points(d)
        if (points.isEmpty()) return
        val ecrans = points.map { ecran(page, it[0] + dx, it[1] + dy) }
        val epaisseur = nombre(d, "epaisseur", if (surligneur) EPAISSEUR_SURLIGNEUR else EPAISSEUR_TRAIT)
        val opacite = nombre(d, "opacite", if (surligneur) OPACITE_SURLIGNEUR else 1.0)
        val encre = teinte(texte(d, "couleur"), surligneur)
        crayon.color = encre
        crayon.alpha = alpha(opacite, attenuation)
        remplissage.color = encre
        remplissage.alpha = crayon.alpha
        val pressions = points.map { it[2] }
        fun largeurPour(pression: Double) = Geometrie.largeurTrait(epaisseur, pression, largeur(page), page.echelle).toFloat()
        if (ecrans.size == 1) {
            canvas.drawCircle(ecrans[0].x.toFloat(), ecrans[0].y.toFloat(), largeurPour(pressions[0]) / 2, remplissage)
            return
        }
        val constante = pressions.all { kotlin.math.abs(it - pressions[0]) < 1e-3 }
        if (constante || opacite < 1.0 || attenuation < 1f) {
            // Une seule ligne : aucun recouvrement qui foncerait un surligneur aux jointures.
            crayon.strokeWidth = largeurPour(pressions.average())
            chemin.reset()
            chemin.moveTo(ecrans[0].x.toFloat(), ecrans[0].y.toFloat())
            for (p in ecrans.drop(1)) chemin.lineTo(p.x.toFloat(), p.y.toFloat())
            canvas.drawPath(chemin, crayon)
        } else {
            // Largeur variable : un segment à la fois, à la pression moyenne de ses deux bouts.
            for (i in 1 until ecrans.size) {
                crayon.strokeWidth = largeurPour((pressions[i - 1] + pressions[i]) / 2)
                canvas.drawLine(ecrans[i - 1].x.toFloat(), ecrans[i - 1].y.toFloat(), ecrans[i].x.toFloat(), ecrans[i].y.toFloat(), crayon)
            }
        }
    }

    /** Couleur affichée : celle de l'annotation, ramenée au noir ou au gris sur liseuse (§12.9). */
    private fun teinte(valeur: String?, surligneur: Boolean): Int =
        couleur(if (eink) Palettes.affichageEink(valeur, surligneur) else valeur)

    /** Corps (taille de police, en pixels) d'un texte dont la ligne mesure `hauteur` pixels. */
    fun corpsPourHauteur(hauteur: Float): Float = hauteur / ligneParCorps

    /** Largeur d'un texte en fraction de la largeur de page (pour la gomme et la sélection, noyau `Selection`). */
    fun largeurTexte(texte: String, taille: Double): Double {
        ecriture.textSize = corpsPourHauteur(1000f)
        val plusLongue = texte.split('\n').maxOfOrNull { ecriture.measureText(it) } ?: 0f
        return plusLongue / 1000.0 * taille
    }

    private fun texte(canvas: Canvas, d: JsonObject, page: PageAffichee, attenuation: Float, dx: Double, dy: Double) {
        val contenu = texte(d, "texte") ?: return
        if (contenu.isBlank()) return
        val ancre = ecran(page, nombre(d, "x", 0.0) + dx, nombre(d, "y", 0.0) + dy)
        val hauteur = Geometrie.tailleAnnotation(nombre(d, "taille", 0.025), largeur(page), page.echelle).toFloat()
        val corps = corpsPourHauteur(hauteur)
        ecriture.textSize = corps
        ecriture.color = teinte(texte(d, "couleur"), false)
        ecriture.alpha = alpha(1.0, attenuation)
        contenu.split('\n').forEachIndexed { n, ligne ->
            canvas.drawText(ligne, ancre.x.toFloat(), ancre.y.toFloat() + n * hauteur + ascendanteParCorps * corps, ecriture)
        }
    }

    private fun symbole(canvas: Canvas, d: JsonObject, page: PageAffichee, attenuation: Float, dx: Double, dy: Double) {
        val nom = texte(d, "symbole") ?: return
        val dessin = assets?.let { Symboles.chemin(it, nom) } ?: return
        val centre = ecran(page, nombre(d, "x", 0.0) + dx, nombre(d, "y", 0.0) + dy)
        val hauteur = Geometrie.tailleAnnotation(nombre(d, "taille", 0.04), largeur(page), page.echelle).toFloat()
        dessinerSymbole(canvas, dessin, centre.x.toFloat(), centre.y.toFloat(), hauteur, teinte(texte(d, "couleur"), false), alpha(1.0, attenuation))
    }

    /** Dessine un symbole (repère 0–100) centré sur (cx, cy), haut de `hauteur` pixels. */
    fun dessinerSymbole(canvas: Canvas, dessin: Path, cx: Float, cy: Float, hauteur: Float, teinte: Int, opacite: Int = 255) {
        val k = hauteur / 100f
        remplissage.color = teinte
        remplissage.alpha = opacite
        canvas.save()
        canvas.translate(cx - 50f * k, cy - 50f * k)
        canvas.scale(k, k)
        canvas.drawPath(dessin, remplissage)
        canvas.restore()
    }

    /** Rectangle d'écran d'un lien (tourné avec la page). */
    fun rectangleLien(d: JsonObject, page: PageAffichee, dx: Double = 0.0, dy: Double = 0.0): RectF? {
        val x = nombre(d, "x", Double.NaN) + dx
        val y = nombre(d, "y", Double.NaN) + dy
        val l = nombre(d, "largeur", 0.0)
        val h = nombre(d, "hauteur", 0.0)
        if (x.isNaN() || y.isNaN() || l <= 0 || h <= 0) return null
        val a = ecran(page, x, y)
        val b = ecran(page, x + l, y + h)
        return RectF(min(a.x, b.x).toFloat(), min(a.y, b.y).toFloat(), max(a.x, b.x).toFloat(), max(a.y, b.y).toFloat())
    }

    private fun lien(canvas: Canvas, d: JsonObject, page: PageAffichee, attenuation: Float, dx: Double, dy: Double) {
        val r = rectangleLien(d, page, dx, dy) ?: return
        val densite = max(1f, page.echelle.toFloat())
        val bleu = if (eink) Color.BLACK else BLEU_LIEN
        if (!eink) {
            remplissage.color = bleu
            remplissage.alpha = (255 * 0.10 * attenuation).toInt()
            canvas.drawRect(r, remplissage)
        }
        cadre.color = bleu
        cadre.alpha = (255 * (if (eink) 1.0 else 0.75) * attenuation).toInt()
        cadre.strokeWidth = if (eink) 2f * densite else 1.5f * densite
        cadre.pathEffect = DashPathEffect(floatArrayOf(5f * densite, 3f * densite), 0f)
        canvas.drawRect(r, cadre)
        cadre.pathEffect = null
        val libelle = texte(d, "libelle").orEmpty()
        if (libelle.isNotEmpty()) {
            val corps = max(11f * densite, min(18f * densite, r.height() * 0.5f))
            val p = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                typeface = Typeface.create(police, Typeface.BOLD)
                textSize = corps
                color = bleu
                alpha = (255 * 0.95 * attenuation).toInt()
            }
            canvas.save()
            canvas.clipRect(r)
            canvas.drawText(libelle, r.left + 4f * densite, r.top + 3f * densite - p.fontMetrics.ascent, p)
            canvas.restore()
        }
    }

    /** Un tracé en cours (gomme, lasso) : ligne fine, en pixels d'écran. */
    fun dessinerTrace(canvas: Canvas, points: List<android.graphics.PointF>, couleur: Int, largeur: Float, pointilles: Boolean, fermer: Boolean = false) {
        if (points.size < 2) return
        chemin.reset()
        chemin.moveTo(points[0].x, points[0].y)
        for (p in points.drop(1)) chemin.lineTo(p.x, p.y)
        if (fermer) chemin.close()
        cadre.color = couleur
        cadre.alpha = 255
        cadre.strokeWidth = largeur
        cadre.pathEffect = if (pointilles) DashPathEffect(floatArrayOf(largeur * 4, largeur * 3), 0f) else null
        canvas.drawPath(chemin, cadre)
        cadre.pathEffect = null
    }

    /** Un cadre pointillé autour d'une sélection ou d'un lien en cours de création. */
    fun dessinerCadre(canvas: Canvas, r: RectF, couleur: Int, largeur: Float) {
        cadre.color = couleur
        cadre.alpha = 255
        cadre.strokeWidth = largeur
        cadre.pathEffect = DashPathEffect(floatArrayOf(largeur * 4, largeur * 3), 0f)
        canvas.drawRect(r, cadre)
        cadre.pathEffect = null
    }
}
