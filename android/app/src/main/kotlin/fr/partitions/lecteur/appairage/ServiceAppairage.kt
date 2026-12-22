package fr.partitions.lecteur.appairage

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.Appareil
import fr.partitions.noyau.appairage.Appairage
import fr.partitions.noyau.appairage.PolitiqueAdresses
import fr.partitions.noyau.modeles.ReponseAppairage
import fr.partitions.noyau.modeles.RequeteAppairage
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.withContext

/**
 * Relier la tablette au NAS (§6.6, §12.11) : adresse et code tapés, ou lus dans le QR code ou le lien
 * `partitions://appairer?…`. Les règles (normalisation du code, politique des adresses, lecture du
 * lien) sont celles du noyau ([Appairage], [PolitiqueAdresses]).
 *
 * Un ré-appairage garde TOUT (base locale, file d'envoi, fichiers) : seul le jeton change, et le moteur
 * décide s'il faut un tirage complet ([MoteurSynchro.apresAppairage]).
 *
 * Le jeton et le code ne vont jamais au journal.
 */
class ServiceAppairage(private val conteneur: Conteneur, private val client: () -> ClientApi) {
    /** Le résultat d'un essai. */
    sealed interface Resultat {
        data class Reussi(val nomAffiche: String, val nomTablette: String) : Resultat
        data class Echec(val message: String) : Resultat
    }

    /** Ce qu'un lien `partitions://appairer?…` (QR code) pré-remplit. */
    data class PreRemplissage(val adresse: String, val code: String, val adresses: List<String>, val message: String?)

    /**
     * Lit un lien d'appairage pour pré-remplir l'écran. Lien illisible : rien n'est pré-rempli et un
     * message dit quoi faire.
     */
    fun lireLien(lien: String?): PreRemplissage? {
        if (lien == null) return null
        return when (val lecture = Appairage.lireLienQr(lien)) {
            is Appairage.LectureLien.Valide -> PreRemplissage(
                adresse = lecture.adresses.firstOrNull() ?: "",
                code = Appairage.afficherCode(lecture.code),
                adresses = lecture.adresses,
                message = if (lecture.adresses.isEmpty()) TEXTE_LIEN_SANS_ADRESSE else null,
            )
            is Appairage.LectureLien.Invalide -> PreRemplissage("", "", emptyList(), TEXTE_LIEN_ILLISIBLE)
        }
    }

    /**
     * Essaie l'appairage : les adresses http de la maison d'abord, puis les https (§6.6 : le NAS ne relie
     * une tablette que depuis la maison, en direct ; par le proxy de DSM, il répond 403
     * `appairage_hors_maison`). Dans chaque groupe, `adresseSaisie` puis les autres adresses du lien.
     * S'arrête au premier NAS qui accepte ou refuse le code ; un NAS qui ne répond pas, ou qui refuse
     * parce que la demande ne vient pas de la maison, fait passer à l'adresse suivante. Si rien ne
     * marche, le refus « hors de la maison » l'emporte sur « le NAS ne répond pas ».
     */
    suspend fun appairer(adresseSaisie: String, codeSaisi: String, autresAdresses: List<String> = emptyList()): Resultat {
        val code = Appairage.normaliserCode(codeSaisi) ?: return Resultat.Echec(TEXTE_CODE_MAL_FORME)
        val c = client()
        val candidates = (listOf(adresseSaisie) + autresAdresses)
            .filter { it.isNotBlank() }
            .mapNotNull { PolitiqueAdresses.normaliser(it) }
            .distinct()
        if (candidates.isEmpty()) return Resultat.Echec(TEXTE_ADRESSE_MAL_FORMEE)
        val permises = ordreDesEssais(candidates.filter { c.choix.estPermise(it) })
        if (permises.isEmpty()) return Resultat.Echec(TEXTE_ADRESSE_REFUSEE)

        val requete = RequeteAppairage(
            code = code,
            nom = Appareil.modele(),
            modele = Appareil.modele(),
            versionApp = conteneur.versionCode.toString(),
        )
        return withContext(conteneur.io) {
            var injoignable = false
            var horsMaison: ErreurApi? = null
            for (adresse in permises) {
                val reponse = try {
                    c.appairer(adresse, requete)
                } catch (e: NasInjoignable) {
                    injoignable = true
                    continue
                } catch (e: ErreurApi) {
                    conteneur.journal("attention", "Appairage refusé par le NAS (${e.statut}, ${e.code}).")
                    if (e.code == CODE_HORS_MAISON) {
                        horsMaison = e
                        continue
                    }
                    return@withContext Resultat.Echec(texteErreur(e))
                } catch (e: IllegalArgumentException) {
                    continue
                }
                return@withContext enregistrer(reponse, adresse)
            }
            Resultat.Echec(
                when {
                    horsMaison != null -> texteErreur(horsMaison)
                    injoignable -> TEXTE_NAS_INJOIGNABLE
                    else -> TEXTE_ADRESSE_REFUSEE
                },
            )
        }
    }

    /**
     * Garde le jeton (chiffré), l'identité de la tablette et les adresses ; rien d'autre ne change.
     *
     * Des adresses de la réponse, seules les https et celle qui vient de servir sont gardées, dans
     * l'ordre du NAS (défense en profondeur, §6.6) : une réponse venue en http ne peut pas glisser
     * l'adresse d'un autre appareil du réseau. Les autres adresses locales du NAS reviennent avec
     * `GET /moi` à la première synchro, une fois l'identité du NAS prouvée.
     */
    private suspend fun enregistrer(reponse: ReponseAppairage, adresseUtilisee: String): Resultat {
        conteneur.coffre.enregistrer(reponse.jeton)
        conteneur.reglages.modifier { it.copy(appareilUuid = reponse.appareil.uuid, appareilNom = reponse.appareil.nom) }
        val depot = conteneur.depot
        val adresses = adressesAGarder(reponse.adresses, adresseUtilisee)
        depot.ecrireEtat(depot.etat().copy(adresses = adresses))
        // Le moteur décide : même compte et même époque → on continue ; sinon tirage complet, sans jamais
        // supprimer une ligne en attente. Il efface aussi la marque « jeton refusé ».
        MoteurSynchro(depot, client(), conteneur.horloges).apresAppairage(reponse.utilisateur.uuid, reponse.epoque)
        conteneur.journal("info", "Tablette reliée au NAS (compte ${reponse.utilisateur.nomAffiche.ifBlank { "sans nom" }}).")
        return Resultat.Reussi(reponse.utilisateur.nomAffiche, reponse.appareil.nom)
    }

    companion object {
        /** Refus du NAS joint autrement qu'en direct depuis la maison (`contrats/erreurs.json`). */
        const val CODE_HORS_MAISON = "appairage_hors_maison"

        /** Les adresses http (de la maison) d'abord, puis les https ; l'ordre est gardé dans chaque groupe. */
        fun ordreDesEssais(adresses: List<String>): List<String> {
            val (http, autres) = adresses.partition { it.startsWith("http://") }
            return http + autres
        }

        /** Des adresses rendues par l'appairage : les https, dans l'ordre du NAS, et celle qui vient de servir. */
        fun adressesAGarder(rendues: List<String>, adresseUtilisee: String): List<String> =
            (rendues.mapNotNull { PolitiqueAdresses.normaliser(it) }.filter { it.startsWith("https://") || it == adresseUtilisee } + adresseUtilisee)
                .distinct()

        const val TEXTE_CODE_MAL_FORME =
            "Ce code n'est pas complet. Il a 8 caractères, comme ABCD-EFGH : recopiez celui affiché sur la page Tablettes du site."
        const val TEXTE_ADRESSE_MAL_FORMEE =
            "Cette adresse n'est pas lisible. Tapez l'adresse du NAS affichée sur la page Tablettes du site, par exemple 192.168.1.10:8050."
        const val TEXTE_ADRESSE_REFUSEE =
            "Cette adresse n'est pas acceptée : à la maison, utilisez l'adresse locale du NAS (192.168…) ; ailleurs, une adresse en https://."
        const val TEXTE_NAS_INJOIGNABLE =
            "Le NAS ne répond pas à cette adresse. Vérifiez que la tablette est sur le Wi-Fi de la maison et que le NAS est allumé, puis réessayez."
        const val TEXTE_LIEN_ILLISIBLE =
            "Ce lien d'appairage n'est pas lisible. Tapez l'adresse et le code affichés sur la page Tablettes du site."
        const val TEXTE_LIEN_SANS_ADRESSE =
            "Le lien ne contient pas d'adresse utilisable. Tapez l'adresse locale du NAS affichée sur la page Tablettes du site."

        /** Le message d'une erreur du NAS : ce qui s'est passé, puis ce qu'on peut faire (catalogue `contrats/erreurs.json`). */
        fun texteErreur(e: ErreurApi): String = listOf(e.texte, e.action).filter { it.isNotEmpty() }.joinToString(" ")
    }
}
