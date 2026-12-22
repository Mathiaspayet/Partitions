package fr.partitions.noyau.tournepage

import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/**
 * Tourne-page minuté (T5, architecture §12.7). Mêmes règles que `bibliotheque/navigation.py` ; cas
 * dans contrats/minutage.json.
 */
object TourneMinute {
    const val VITESSE_MIN = 50.0
    const val VITESSE_MAX = 200.0

    /** Filage inutilisable ; code : sequence, debut, horloge, retour_en_arriere, saut, incomplet, interrompu. */
    class ErreurMinutage(val code: String, message: String) : IllegalArgumentException(message)

    /** Un évènement du filage : debut et ecran donnent la première et la dernière position affichées. */
    data class Evenement(val t: Long, val type: String, val premiere: Int = 0, val derniere: Int = 0)

    private fun repartir(durees: LongArray, premiere: Int, derniere: Int, temps: Long) {
        val nombre = derniere - premiere + 1
        val base = Math.floorDiv(temps, nombre.toLong())
        val reste = Math.floorMod(temps, nombre.toLong())
        for (d in 0 until nombre) durees[premiere + d] = base + if (d < reste) 1 else 0
    }

    /**
     * Durées d'un filage : le temps passé sur un écran est attribué, à parts égales, aux positions qui
     * le quittent quand la première position affichée avance ; « fin » partage le temps du dernier
     * écran. Lève [ErreurMinutage] si le filage ne vaut rien.
     */
    fun apprendre(positions: List<Int>, evenements: List<Evenement>): Minutage {
        val n = positions.size
        val durees = LongArray(n)
        var courant: Int? = null
        var derniere = 0
        var tCourant = 0L
        var tPrecedent: Long? = null
        for (e in evenements) {
            if (tPrecedent != null && e.t < tPrecedent) throw ErreurMinutage("horloge", "L'horloge du filage a reculé : recommencez le filage.")
            tPrecedent = e.t
            if (e.type == "debut") {
                if (courant != null) throw ErreurMinutage("sequence", "Le filage a été lancé deux fois : recommencez.")
                if (e.premiere != 0) throw ErreurMinutage("debut", "Un filage commence à la première page : revenez au début.")
                courant = 0
                derniere = e.derniere
                tCourant = e.t
                continue
            }
            val c = courant ?: throw ErreurMinutage("sequence", "Le filage n'a pas été lancé.")
            if (e.type == "interruption") throw ErreurMinutage("interrompu", "Le filage a été interrompu : recommencez-le sans arrêt.")
            if (e.type == "fin") {
                if (derniere != n - 1) throw ErreurMinutage("incomplet", "Le filage s'est arrêté avant la dernière page : recommencez-le.")
                repartir(durees, c, n - 1, e.t - tCourant)
                return Minutage(positions.toList(), durees.toList())
            }
            if (e.premiere < c) throw ErreurMinutage("retour_en_arriere", "Le filage est revenu en arrière : recommencez-le sans arrêt.")
            if (e.premiere > derniere + 1) throw ErreurMinutage("saut", "Le filage a sauté des pages : recommencez-le en tournant page par page.")
            if (e.premiere > c) {
                repartir(durees, c, e.premiere - 1, e.t - tCourant)
                courant = e.premiere
                tCourant = e.t
            }
            derniere = max(derniere, e.derniere)
        }
        throw ErreurMinutage("incomplet", "Le filage ne s'est pas terminé : recommencez-le jusqu'au bout.")
    }

    /** Le minutage enregistré vaut-il pour cet ordre de lecture ? */
    fun valide(minutage: Minutage?, positions: List<Int>): Boolean =
        minutage != null && minutage.positions == positions && minutage.dureesMs.size == positions.size && minutage.dureesMs.all { it >= 0 }

    /**
     * Lit `Lecture.minutage` tel qu'il arrive du NAS (JSON) : null s'il manque ou s'il est mal formé
     * (une durée qui n'est pas un entier, par exemple), sans jamais lever d'erreur.
     */
    fun lire(json: JsonElement?): Minutage? {
        if (json !is JsonObject) return null
        val positions = (json["positions"] as? JsonArray)?.map { (it as? JsonPrimitive)?.takeIf { p -> !p.isString }?.longOrNull?.toInt() ?: return null } ?: return null
        val durees = (json["durees_ms"] as? JsonArray)?.map { (it as? JsonPrimitive)?.takeIf { p -> !p.isString && p.content != "true" && p.content != "false" }?.longOrNull ?: return null } ?: return null
        return Minutage(positions, durees)
    }

    /**
     * Délai (ms) entre l'arrivée sur l'écran et la prochaine pression automatique, ou null (pas de
     * minutage valable, dernier écran, défilement). Vitesse en %, ramenée entre 50 et 200.
     */
    fun delai(minutage: Minutage?, c: ContextePartie, etat: EtatLecture, vitesse: Double = 100.0, fractionCoupure: Double = 0.5): Double? {
        if (!valide(minutage, c.positions)) return null
        if (c.mode.type == ModePage.DEFILEMENT || Navigation.auBout(c, etat)) return null
        val v = min(max(vitesse, VITESSE_MIN), VITESSE_MAX)
        fun duree(position: Int) = minutage!!.dureesMs[position] * 100.0 / v
        val p = etat.position
        return when (c.mode.type) {
            ModePage.DEUX_PAGES -> (p until p + c.mode.avance).sumOf { duree(it) }
            ModePage.DEMI_PAGE -> {
                val fraction = min(max(fractionCoupure, 0.0), 1.0)
                if (etat.demi) (1.0 - fraction) * duree(p) else fraction * duree(p)
            }
            else -> duree(p)
        }
    }

    /** Part de la boîte (repère de lecture) au-dessus de la coupure, ramenée dans la boîte. */
    fun fractionCoupure(boiteLecture: Boite, coupure: Double): Double {
        val y0 = boiteLecture.y0
        val y1 = boiteLecture.y1
        if (y1 <= y0) return 0.5
        return (min(max(coupure, y0), y1) - y0) / (y1 - y0)
    }

    /** Remplissage de la barre (0 à 1) ; e-ink : 10 crans. null sans délai. */
    fun barre(ecoule: Double, delai: Double?, profil: String = "classique"): Double? {
        if (delai == null || delai <= 0) return null
        if (profil == "eink") return min(max(floor(ecoule * 10 / delai), 0.0), 10.0) / 10
        return min(max(ecoule / delai, 0.0), 1.0)
    }

    data class Pression(val t: Double, val commande: Commande)
    data class Tourne(val t: Double, val origine: String, val position: Int, val demi: Boolean)

    /**
     * Déroulé du tourne-page minuté : chaque écran lance son délai ; une pression manuelle passe
     * toujours avant et recale le minutage. Renvoie les pressions jusqu'à « jusqua » compris.
     * fractions : par index de page, la part de la boîte au-dessus de la coupure (0,5 si absente).
     */
    fun simuler(
        minutage: Minutage?,
        c: ContextePartie,
        depart: EtatLecture,
        pressions: List<Pression>,
        jusqua: Double,
        vitesse: Double = 100.0,
        fractions: List<Double?> = emptyList(),
    ): List<Tourne> {
        var etat = depart
        var tEcran = 0.0
        val aVenir = pressions.sortedBy { it.t }.toMutableList()
        val resultat = ArrayList<Tourne>()
        while (true) {
            val page = c.positions[etat.position]
            val fraction = fractions.getOrNull(page) ?: 0.5
            val d = delai(minutage, c, etat, vitesse, fraction)
            val tAuto = if (d != null) tEcran + d else Double.POSITIVE_INFINITY
            val tManuel = aVenir.firstOrNull()?.t ?: Double.POSITIVE_INFINITY
            if (min(tAuto, tManuel) > jusqua) return resultat
            val origine: String
            if (tManuel <= tAuto) {
                val p = aVenir.removeAt(0)
                etat = Navigation.appliquer(c, etat, p.commande).etat
                tEcran = tManuel
                origine = "manuel"
            } else {
                etat = Navigation.appliquer(c, etat, Commande.Suivante).etat
                tEcran = tAuto
                origine = "auto"
            }
            resultat.add(Tourne(tEcran, origine, etat.position, etat.demi))
        }
    }
}
