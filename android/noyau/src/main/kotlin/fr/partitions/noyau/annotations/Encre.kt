package fr.partitions.noyau.annotations

import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.modeles.DessinLien
import fr.partitions.noyau.modeles.DessinSymbole
import fr.partitions.noyau.modeles.DessinTexte
import fr.partitions.noyau.modeles.DessinTrait
import fr.partitions.noyau.modeles.JsonApi
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.round

/**
 * Géométrie des annotations (architecture §5.5 et §12.8) : normalisation et lissage des traits au
 * stylet, gomme et sélection. Tout est exprimé dans le repère des annotations : x en fraction de la
 * largeur de la page, y en fraction de sa hauteur. Pour mesurer une distance « vraie », il faut le
 * rapport hauteur / largeur de la page (`rapport`) : un écart dy vaut dy × rapport largeurs de page.
 */

/** Contenu d'annotation écrit en entier (valeurs par défaut comprises), lu comme le reste de l'API. */
val JsonDessin: Json = Json(JsonApi) { encodeDefaults = true }

/** Un point de trait : position dans le repère et pression de 0 à 1 (1 si l'appareil n'en donne pas). */
data class PointEncre(val x: Double, val y: Double, val pression: Double = 1.0)

/** Une annotation telle que la gomme et la sélection la voient. */
data class AnnotationPlacee(val uuid: String, val type: String, val donnees: JsonObject)

object Encre {
    /** Nombre de décimales gardées (1/100 000 de page : bien moins d'un pixel). */
    const val DECIMALES = 5

    /** Deux points plus proches que ce pas (en largeur de page) sont fusionnés. */
    const val PAS_MIN = 0.0008

    /** Écart maximal (en largeur de page) toléré quand on retire les points inutiles d'un trait. */
    const val TOLERANCE = 0.0004

    private fun arrondir(v: Double): Double {
        val f = 100_000.0
        return round(v * f) / f
    }

    private fun borner(v: Double) = min(1.0, max(0.0, v))

    /**
     * Normalisation §5.5 : coordonnées ramenées dans la page (0 à 1), pression entre 0 et 1 (1 si
     * absente ou illisible), 5 décimales, sans points répétés à l'identique.
     */
    fun normaliser(points: List<PointEncre>): List<PointEncre> {
        val resultat = ArrayList<PointEncre>(points.size)
        for (p in points) {
            if (p.x.isNaN() || p.y.isNaN()) continue
            val pression = if (p.pression.isNaN()) 1.0 else borner(p.pression)
            val n = PointEncre(arrondir(borner(p.x)), arrondir(borner(p.y)), arrondir(pression))
            if (resultat.lastOrNull()?.let { it.x == n.x && it.y == n.y } == true) {
                resultat[resultat.size - 1] = n // même place : on garde la dernière pression
            } else {
                resultat.add(n)
            }
        }
        return resultat
    }

    /** Distance entre deux points, en largeurs de page. */
    fun distance(a: PointEncre, b: PointEncre, rapport: Double): Double = hypot(a.x - b.x, (a.y - b.y) * rapport)

    /** Distance d'un point au segment [a, b], en largeurs de page. */
    fun distanceSegment(p: Point, a: Point, b: Point, rapport: Double): Double {
        val ax = a.x
        val ay = a.y * rapport
        val bx = b.x
        val by = b.y * rapport
        val px = p.x
        val py = p.y * rapport
        val dx = bx - ax
        val dy = by - ay
        val longueur2 = dx * dx + dy * dy
        val t = if (longueur2 == 0.0) 0.0 else min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / longueur2))
        return hypot(px - (ax + t * dx), py - (ay + t * dy))
    }

    /**
     * Trait terminé → points à enregistrer : on fusionne les points trop serrés, on adoucit les
     * tremblements (moyenne 1-2-1, extrémités gardées), puis on retire les points alignés
     * (Ramer-Douglas-Peucker) et on normalise. Un trait d'un seul point (un « point » posé) reste un point.
     */
    fun lisser(points: List<PointEncre>, rapport: Double): List<PointEncre> {
        val propres = normaliser(points)
        if (propres.size <= 2) return propres
        // 1. Points trop serrés : on garde le premier et le dernier.
        val espaces = ArrayList<PointEncre>()
        espaces.add(propres.first())
        for (i in 1 until propres.size - 1) {
            if (distance(espaces.last(), propres[i], rapport) >= PAS_MIN) espaces.add(propres[i])
        }
        if (espaces.size > 1 && distance(espaces.last(), propres.last(), rapport) < PAS_MIN) espaces.removeAt(espaces.size - 1)
        espaces.add(propres.last())
        if (espaces.size <= 2) return normaliser(espaces)
        // 2. Moyenne 1-2-1 (positions et pression), extrémités inchangées.
        val doux = ArrayList<PointEncre>(espaces.size)
        doux.add(espaces.first())
        for (i in 1 until espaces.size - 1) {
            val a = espaces[i - 1]
            val b = espaces[i]
            val c = espaces[i + 1]
            doux.add(PointEncre((a.x + 2 * b.x + c.x) / 4, (a.y + 2 * b.y + c.y) / 4, (a.pression + 2 * b.pression + c.pression) / 4))
        }
        doux.add(espaces.last())
        // 3. Points inutiles retirés.
        return normaliser(simplifier(doux, rapport, TOLERANCE))
    }

    /** Ramer-Douglas-Peucker : garde les points qui s'écartent de plus de « tolerance » de la corde. */
    fun simplifier(points: List<PointEncre>, rapport: Double, tolerance: Double): List<PointEncre> {
        if (points.size <= 2) return points
        val garder = BooleanArray(points.size)
        garder[0] = true
        garder[points.size - 1] = true
        val pile = ArrayDeque<Pair<Int, Int>>()
        pile.addLast(0 to points.size - 1)
        while (pile.isNotEmpty()) {
            val (debut, fin) = pile.removeLast()
            var pire = -1
            var ecart = 0.0
            val a = Point(points[debut].x, points[debut].y)
            val b = Point(points[fin].x, points[fin].y)
            for (i in debut + 1 until fin) {
                // Une variation de pression marquée compte aussi : on garde le point.
                val d = distanceSegment(Point(points[i].x, points[i].y), a, b, rapport)
                val dp = abs(points[i].pression - (points[debut].pression + points[fin].pression) / 2)
                val e = max(d, if (dp > 0.15) Double.MAX_VALUE else 0.0)
                if (e > ecart) {
                    ecart = e
                    pire = i
                }
            }
            if (pire >= 0 && ecart > tolerance) {
                garder[pire] = true
                pile.addLast(debut to pire)
                pile.addLast(pire to fin)
            }
        }
        return points.filterIndexed { i, _ -> garder[i] }
    }

    /** Points au format de `Annotation.donnees.points` : [[x, y, pression], …]. */
    fun versListe(points: List<PointEncre>): List<List<Double>> = points.map { listOf(it.x, it.y, it.pression) }

    /** Lecture de `donnees.points` : un point sans pression vaut 1 ; un point illisible est ignoré. */
    fun depuisListe(points: List<List<Double>>): List<PointEncre> =
        points.filter { it.size >= 2 }.map { PointEncre(it[0], it[1], it.getOrNull(2) ?: 1.0) }

    /** Données d'un trait (ou d'un surligneur) prêtes pour une `Annotation`. */
    fun donneesTrait(points: List<PointEncre>, couleur: String, epaisseur: Double, opacite: Double = 1.0): JsonObject =
        JsonDessin.encodeToJsonElement(DessinTrait.serializer(), DessinTrait(versListe(points), couleur, epaisseur, opacite)).jsonObject
}

/**
 * Emprise des annotations (boîte englobante dans le repère) et sélection. Le texte n'est pas mesuré
 * ici (la police vit côté Android) : `largeurTexte(texte, taille)` donne sa largeur en fraction de la
 * largeur de page ; par défaut, une estimation de 0,6 × taille par caractère sur la ligne la plus longue.
 */
class Selection(
    private val rapport: Double,
    private val largeurTexte: (String, Double) -> Double = { texte, taille ->
        0.6 * taille * (texte.split('\n').maxOfOrNull { it.length } ?: 0)
    },
) {
    init {
        require(rapport > 0) { "Le rapport hauteur / largeur de la page doit être positif." }
    }

    /** Boîte englobante [x0, y0, x1, y1] d'une annotation, ou null si ses données sont illisibles. */
    fun emprise(a: AnnotationPlacee): Boite? = runCatching {
        when (a.type) {
            "trait", "surligneur" -> {
                val d = JsonApi.decodeFromJsonElement(DessinTrait.serializer(), a.donnees)
                val points = Encre.depuisListe(d.points)
                if (points.isEmpty()) return null
                val demi = d.epaisseur / 2
                Boite(
                    points.minOf { it.x } - demi, points.minOf { it.y } - demi / rapport,
                    points.maxOf { it.x } + demi, points.maxOf { it.y } + demi / rapport,
                )
            }
            "texte" -> {
                val d = JsonApi.decodeFromJsonElement(DessinTexte.serializer(), a.donnees)
                val lignes = max(1, d.texte.split('\n').size)
                Boite(d.x, d.y, d.x + largeurTexte(d.texte, d.taille), d.y + lignes * d.taille / rapport)
            }
            "symbole" -> {
                val d = JsonApi.decodeFromJsonElement(DessinSymbole.serializer(), a.donnees)
                val demi = d.taille / 2
                Boite(d.x - demi, d.y - demi / rapport, d.x + demi, d.y + demi / rapport)
            }
            "lien" -> {
                val d = JsonApi.decodeFromJsonElement(DessinLien.serializer(), a.donnees)
                Boite(d.x, d.y, d.x + d.largeur, d.y + d.hauteur)
            }
            else -> null
        }
    }.getOrNull()

    /** L'annotation est-elle touchée par la gomme posée en « p » (rayon en largeur de page) ? */
    fun touchee(a: AnnotationPlacee, p: Point, rayon: Double): Boolean {
        if (a.type == "trait" || a.type == "surligneur") {
            val d = runCatching { JsonApi.decodeFromJsonElement(DessinTrait.serializer(), a.donnees) }.getOrNull() ?: return false
            val points = Encre.depuisListe(d.points).map { Point(it.x, it.y) }
            if (points.isEmpty()) return false
            val marge = rayon + d.epaisseur / 2
            if (points.size == 1) return Encre.distanceSegment(p, points[0], points[0], rapport) <= marge
            return points.zipWithNext().any { (u, v) -> Encre.distanceSegment(p, u, v, rapport) <= marge }
        }
        val b = emprise(a) ?: return false
        // Distance du point à la boîte, en largeurs de page.
        val dx = max(0.0, max(b.x0 - p.x, p.x - b.x1))
        val dy = max(0.0, max(b.y0 - p.y, p.y - b.y1)) * rapport
        return hypot(dx, dy) <= rayon
    }

    /**
     * Gomme : uuid des annotations touchées par le trajet de la gomme (chaque annotation est effacée en
     * entier : c'est un objet synchronisé à part, §5.5). Le trajet est échantillonné entre ses points.
     */
    fun gommer(annotations: List<AnnotationPlacee>, trajet: List<Point>, rayon: Double): List<String> {
        if (trajet.isEmpty()) return emptyList()
        val echantillons = ArrayList<Point>()
        echantillons.add(trajet.first())
        for ((a, b) in trajet.zipWithNext()) {
            val longueur = hypot(b.x - a.x, (b.y - a.y) * rapport)
            val pas = max(1, (longueur / max(rayon, 1e-4)).toInt() + 1)
            for (k in 1..pas) echantillons.add(Point(a.x + (b.x - a.x) * k / pas, a.y + (b.y - a.y) * k / pas))
        }
        return annotations.filter { a -> echantillons.any { touchee(a, it, rayon) } }.map { it.uuid }
    }

    /** Le point est-il dans le polygone (lasso) ? Règle pair-impair. */
    fun dansPolygone(p: Point, polygone: List<Point>): Boolean {
        var dedans = false
        var j = polygone.size - 1
        for (i in polygone.indices) {
            val a = polygone[i]
            val b = polygone[j]
            if ((a.y > p.y) != (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) dedans = !dedans
            j = i
        }
        return dedans
    }

    /**
     * Sélection au lasso : un trait est pris si la moitié au moins de ses points est dans le lasso ;
     * un texte, un symbole ou un lien si le centre de son emprise y est.
     */
    fun selectionner(annotations: List<AnnotationPlacee>, lasso: List<Point>): List<String> {
        if (lasso.size < 3) return emptyList()
        return annotations.filter { a ->
            if (a.type == "trait" || a.type == "surligneur") {
                val d = runCatching { JsonApi.decodeFromJsonElement(DessinTrait.serializer(), a.donnees) }.getOrNull()
                val points = d?.let { Encre.depuisListe(it.points) }.orEmpty()
                points.isNotEmpty() && points.count { dansPolygone(Point(it.x, it.y), lasso) } * 2 >= points.size
            } else {
                val b = emprise(a)
                b != null && dansPolygone(Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2), lasso)
            }
        }.map { it.uuid }
    }

    /**
     * Déplace des annotations sélectionnées de (dx, dy) (repère des annotations). Le déplacement est
     * réduit pour que toutes restent dans la page. Renvoie les nouvelles données, par uuid.
     */
    fun deplacer(annotations: List<AnnotationPlacee>, dx: Double, dy: Double): Map<String, JsonObject> {
        val emprises = annotations.mapNotNull { emprise(it) }
        var ddx = dx
        var ddy = dy
        if (emprises.isNotEmpty()) {
            val x0 = emprises.minOf { it.x0 }
            val x1 = emprises.maxOf { it.x1 }
            val y0 = emprises.minOf { it.y0 }
            val y1 = emprises.maxOf { it.y1 }
            ddx = min(max(ddx, -max(0.0, x0)), max(0.0, 1.0 - x1))
            ddy = min(max(ddy, -max(0.0, y0)), max(0.0, 1.0 - y1))
        }
        fun r(v: Double) = round(v * 100_000.0) / 100_000.0
        return annotations.associate { a ->
            val nouvelles: JsonObject = when (a.type) {
                "trait", "surligneur" -> {
                    val d = JsonApi.decodeFromJsonElement(DessinTrait.serializer(), a.donnees)
                    val points = d.points.map { p -> listOf(r(p[0] + ddx), r(p[1] + ddy)) + p.drop(2) }
                    garderInconnus(a.donnees, JsonDessin.encodeToJsonElement(DessinTrait.serializer(), d.copy(points = points)).jsonObject)
                }
                "texte" -> {
                    val d = JsonApi.decodeFromJsonElement(DessinTexte.serializer(), a.donnees)
                    garderInconnus(a.donnees, JsonDessin.encodeToJsonElement(DessinTexte.serializer(), d.copy(x = r(d.x + ddx), y = r(d.y + ddy))).jsonObject)
                }
                "symbole" -> {
                    val d = JsonApi.decodeFromJsonElement(DessinSymbole.serializer(), a.donnees)
                    garderInconnus(a.donnees, JsonDessin.encodeToJsonElement(DessinSymbole.serializer(), d.copy(x = r(d.x + ddx), y = r(d.y + ddy))).jsonObject)
                }
                "lien" -> {
                    val d = JsonApi.decodeFromJsonElement(DessinLien.serializer(), a.donnees)
                    garderInconnus(a.donnees, JsonDessin.encodeToJsonElement(DessinLien.serializer(), d.copy(x = r(d.x + ddx), y = r(d.y + ddy))).jsonObject)
                }
                else -> a.donnees
            }
            a.uuid to nouvelles
        }
    }

    /** Une version plus récente de l'appli a pu ajouter des champs : on les garde tels quels (§6.7). */
    private fun garderInconnus(avant: JsonObject, apres: JsonObject) = JsonObject(avant + apres)
}
