package fr.partitions.lecteur.ui.oeuvre

import fr.partitions.lecteur.Conteneur
import fr.partitions.noyau.regles.Identifiants
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive

/**
 * Les choix faits depuis la fiche d'une œuvre (§7.2), écrits hors ligne par l'API d'écriture locale
 * du socle : la synchro les enverra au NAS. `ensemble` : la formation d'où l'on vient (le choix ne
 * vaut que pour elle), ou null (le choix vaut partout).
 */
class ActionsOeuvre(private val conteneur: Conteneur) {

    /** « Toujours celle-ci » : cette partie devient ma partie pour cette œuvre. */
    suspend fun choisir(oeuvre: String, ensemble: String?, partie: String) {
        conteneur.ecritures.choisirPartie(oeuvre, ensemble, partie)
    }

    /** « Je ne joue pas ce morceau » (tacet). */
    suspend fun tacet(oeuvre: String, ensemble: String?) {
        conteneur.ecritures.choisirPartie(oeuvre, ensemble, null)
    }

    /**
     * « Je joue ce morceau » : retire les choix « tacet » qui s'appliquent ici (celui de la formation,
     * puis celui valable partout), pour que l'appli retrouve ma partie d'après mon pupitre. Les autres
     * choix (une partie précise) ne sont pas touchés. Rend le nombre de choix retirés.
     */
    suspend fun annulerTacet(oeuvre: String, ensemble: String?): Int {
        val moi = conteneur.bibliotheque.moi().first() ?: return 0
        val uuids = listOfNotNull(ensemble?.let { Identifiants.choixPartie(moi, oeuvre, it) }, Identifiants.choixPartie(moi, oeuvre, null))
        var retires = 0
        for (uuid in uuids) {
            val ligne = withContext(conteneur.io) { conteneur.depot.ligne(uuid) } ?: continue
            if (ligne.supprime) continue
            val partie = ligne.donnees["partie"]
            val estTacet = partie == null || partie is JsonNull || (partie as? JsonPrimitive)?.content.isNullOrEmpty()
            if (estTacet) {
                conteneur.ecritures.supprimer(uuid)
                retires++
            }
        }
        return retires
    }
}
