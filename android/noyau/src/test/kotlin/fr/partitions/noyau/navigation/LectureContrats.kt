package fr.partitions.noyau.navigation

import fr.partitions.noyau.arr
import fr.partitions.noyau.bool
import fr.partitions.noyau.double
import fr.partitions.noyau.estNul
import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.int
import fr.partitions.noyau.liste
import fr.partitions.noyau.obj
import fr.partitions.noyau.str
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/** Conversion des entrées des contrats de navigation (JSON) en objets du noyau, partagée par les tests. */
object LectureContrats {
    fun mode(j: JsonElement?): ModePage = ModePage(j.obj["type"].str!!, j.obj["avance"].int ?: 1)

    fun pagesDefilement(j: JsonElement?): List<PageDefilement>? =
        if (j.estNul) null else j.liste().map { PageDefilement(it.obj["hauteur"].double!!, it.obj["y0"].double!!, it.obj["y1"].double!!) }

    fun defilement(j: JsonElement?): Defilement? =
        if (j.estNul) null else Defilement(j.obj["hauteur_ecran"].double, pagesDefilement(j.obj["pages"]))

    fun contexte(entree: JsonObject): ContextePartie =
        ContextePartie(entree["positions"].liste().map { it.int!! }, mode(entree["mode"]), defilement(entree["defilement"]))

    fun commande(j: JsonElement): Commande {
        val o = j.obj
        return when (val type = o["type"].str) {
            "suivante" -> Commande.Suivante
            "precedente" -> Commande.Precedente
            "retour" -> Commande.Retour
            "morceau_suivant" -> Commande.MorceauSuivant
            "morceau_precedent" -> Commande.MorceauPrecedent
            "lien" -> Commande.Lien(o["depuis"].int!!, o["cible_page"].int!!, o["cible_y"].double)
            "aller_a" -> if ("element" in o) Commande.AllerAElement(o["element"].str, o["position"].int) else Commande.AllerA(o["position"].int!!, o["y"].double)
            else -> error("Commande inconnue : $type")
        }
    }

    fun retour(r: EtatLecture?): Map<String, Any?>? = r?.let { mapOf("position" to it.position, "demi" to it.demi, "decalage" to it.decalage) }

    fun ecran(elements: List<ElementEcran>): List<List<Any?>> = elements.map {
        if (it.place == "defilement") listOf(it.position, it.page, it.place, it.y) else listOf(it.position, it.page, it.place)
    }

    fun bool(j: JsonElement?, defaut: Boolean = false) = j.bool ?: defaut

    fun listeEntiers(j: JsonElement?): List<Int>? = if (j.estNul) null else j.arr.map { it.int!! }
}
