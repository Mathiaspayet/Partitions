package fr.partitions.lecteur.scene

import fr.partitions.lecteur.ui.navigation.RouteLecture
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * La place lue pendant la scène (§12.10), gardée dans DataStore (clé de module
 * [ControleurScene.CLE_PLACE]) pour la retrouver si l'appli s'arrête en plein concert : la bibliothèque
 * propose alors « Reprendre », sans jamais rouvrir le lecteur toute seule (une page qui fait planter
 * l'appli la ferait replanter à chaque lancement).
 *
 * `setlist`, `partie`, `recue`, `element`, `position` : de quoi rouvrir le lecteur au même endroit ;
 * `titre`, `repere`, `morceau`, `page` : de quoi le dire (« Concert de Noël – 3/5 Carmen, p. 2 »).
 */
@Serializable
data class PlaceScene(
    val setlist: String? = null,
    val partie: String? = null,
    val recue: String? = null,
    val element: String? = null,
    val position: Int? = null,
    /** Titre de la setlist, ou de l'œuvre lue hors setlist. */
    val titre: String = "",
    /** « 3/5 » dans une setlist. */
    val repere: String? = null,
    /** Titre du morceau, dans une setlist. */
    val morceau: String? = null,
    /** Page lue (1 = la première). */
    val page: Int? = null,
) {
    /** La route qui rouvre le lecteur à cette place. */
    fun route(): RouteLecture = RouteLecture(partie = partie, setlist = setlist, element = element, recue = recue, position = position)

    /** « Concert de Noël – 3/5 Carmen – Prélude, p. 2 » ; hors setlist « Marche de Radetzky, p. 3 ». */
    fun description(): String = buildString {
        append(titre)
        if (setlist != null) {
            val ou = listOfNotNull(repere, morceau).joinToString(" ")
            if (ou.isNotBlank()) append(" – ").append(ou)
        }
        if (page != null) append(", p. ").append(page)
    }

    fun encoder(): String = json.encodeToString(serializer(), this)

    companion object {
        private val json = Json { ignoreUnknownKeys = true }

        /** La place écrite, ou null (rien, ou un texte illisible : on ne propose rien plutôt que planter). */
        fun lire(texte: String?): PlaceScene? {
            if (texte.isNullOrBlank()) return null
            return try {
                json.decodeFromString(serializer(), texte).takeIf { it.setlist != null || it.partie != null || it.recue != null }
            } catch (e: Exception) {
                null
            }
        }
    }
}
