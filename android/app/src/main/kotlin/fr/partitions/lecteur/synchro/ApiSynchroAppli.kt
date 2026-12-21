package fr.partitions.lecteur.synchro

import fr.partitions.noyau.modeles.ReponseEnvoi
import fr.partitions.noyau.modeles.ReponseMoi
import fr.partitions.noyau.modeles.ReponseTirage
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.synchro.ApiSynchro

/**
 * L'API du NAS telle que le moteur du noyau la voit, avec deux ajouts propres à l'appli :
 * - elle signale l'avancement (connexion, envoi, tirage) pour la barre de progression ;
 * - le `PATCH /moi` de fin de synchro emporte aussi le périmètre choisi sur la tablette et le
 *   `versionCode` de l'appli (seule la tablette fixe son périmètre, §6.1).
 *
 * Elle ne change rien aux règles : chaque appel part tel quel vers le [client] (le ClientApi du noyau).
 */
internal class ApiSynchroAppli(
    private val client: ApiSynchro,
    private val perimetre: String,
    private val inclureAutreCompte: Boolean,
    private val versionCode: Long,
    private val avancer: (EtapeSynchro, Long, Long) -> Unit,
) : ApiSynchro {
    private var envoyes = 0L

    override fun moi(): ReponseMoi {
        avancer(EtapeSynchro.CONNEXION, 0, 0)
        return client.moi()
    }

    override fun envoyer(requete: RequeteEnvoi): ReponseEnvoi {
        avancer(EtapeSynchro.ENVOI, envoyes, 0)
        val reponse = client.envoyer(requete)
        envoyes += requete.changements.size
        return reponse
    }

    override fun tirer(depuis: Long, limite: Int, complet: Boolean): ReponseTirage {
        val reponse = client.tirer(depuis, limite, complet)
        // revision : jusqu'où cette page nous amène ; revision_serveur : la dernière révision du NAS.
        avancer(EtapeSynchro.TIRAGE, reponse.revision, maxOf(reponse.revision, reponse.revisionServeur))
        return reponse
    }

    override fun modifierMoi(requete: RequeteMoi): ReponseMoi = client.modifierMoi(
        requete.copy(perimetre = perimetre, inclureAutreCompte = inclureAutreCompte, versionApp = versionCode.toString()),
    )
}
