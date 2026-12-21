package fr.partitions.lecteur.donnees

import fr.partitions.noyau.modeles.EtatServeur
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.UtilisateurDistant
import fr.partitions.noyau.synchro.ApiSynchro
import fr.partitions.noyau.synchro.ServeurSimule
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject

/**
 * Le NAS simulé du noyau ([ServeurSimule], mêmes règles que le serveur Django) vu par une tablette,
 * avec un aller-retour JSON comme sur le réseau. `pendant` s'exécute après le traitement d'un envoi,
 * avant la réponse (pour simuler une modification locale pendant l'envoi).
 */
class ApiServeurSimule(val serveur: ServeurSimule, val profil: String, val appareil: String = "tablette-essai") : ApiSynchro {
    var pendant: (() -> Unit)? = null

    override fun moi() = ReponseMoi(
        utilisateur = UtilisateurDistant(profil),
        serveur = EtatServeur(revision = serveur.compteur, seuil = serveur.seuil, epoque = serveur.epoque),
    )

    override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage {
        val texte = JsonApi.encodeToString(ReponseTirage.serializer(), serveur.tirer(depuis, limite, complet))
        return JsonApi.decodeFromString(ReponseTirage.serializer(), texte)
    }

    override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
        val corps = JsonApi.parseToJsonElement(JsonApi.encodeToString(RequeteEnvoi.serializer(), requete)).jsonObject
        val resultats = serveur.appliquer(
            corps["changements"]!!.jsonArray.map { it.jsonObject }, profil, appareil, "tablette", (corps["horloge_envoi"] as JsonPrimitive).content,
        )
        pendant?.invoke()
        return JsonApi.decodeFromString(ReponseEnvoi.serializer(), JsonObject(mapOf("resultats" to JsonArray(resultats))).toString())
    }

    override fun modifierMoi(requete: RequeteMoi) = moi()
}
