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
 * `partitions://appairer?…`. Les règles (normalisation des codes, politique des adresses, lecture du
 * lien, ordre des essais) sont celles du noyau ([Appairage], [PolitiqueAdresses]).
 *
 * Deux codes, deux chemins qui ne se croisent jamais : le code de la maison (8 caractères) va avec
 * l'adresse locale, le code à distance (16 caractères) avec l'adresse https. Le second n'est JAMAIS envoyé
 * en http, même quand le https échoue ([Appairage.essais], et une dernière barrière dans [ClientApi.appairer]).
 *
 * Un ré-appairage garde TOUT (base locale, file d'envoi, fichiers) : seul le jeton change, et le moteur
 * décide s'il faut un tirage complet ([MoteurSynchro.apresAppairage]).
 *
 * Le jeton et les codes ne vont jamais au journal.
 */
class ServiceAppairage(private val conteneur: Conteneur, private val client: () -> ClientApi) {
    /** Le résultat d'un essai. */
    sealed interface Resultat {
        data class Reussi(val nomAffiche: String, val nomTablette: String) : Resultat
        data class Echec(val message: String) : Resultat
    }

    /**
     * Ce qu'un lien `partitions://appairer?…` (QR code) pré-remplit : l'adresse et le code du premier essai.
     * [lien] : tout ce que dit le lien, à redonner à [appairer] ; null s'il est illisible.
     */
    data class PreRemplissage(val adresse: String, val code: String, val lien: Appairage.LectureLien.Valide?, val message: String?)

    /**
     * Lit un lien d'appairage pour pré-remplir l'écran. Lien illisible : rien n'est pré-rempli et un
     * message dit quoi faire.
     */
    fun lireLien(lien: String?): PreRemplissage? {
        if (lien == null) return null
        return when (val lecture = Appairage.lireLienQr(lien)) {
            is Appairage.LectureLien.Valide -> {
                val premier = Appairage.essais(lecture.code, lecture.codeDistant, lecture.adresses).firstOrNull()
                PreRemplissage(
                    adresse = premier?.adresse ?: "",
                    code = Appairage.afficherCode(premier?.code ?: lecture.code),
                    lien = lecture,
                    message = if (premier == null) TEXTE_LIEN_SANS_ADRESSE else null,
                )
            }
            is Appairage.LectureLien.Invalide -> PreRemplissage("", "", null, TEXTE_LIEN_ILLISIBLE)
        }
    }

    /**
     * Essaie l'appairage, une adresse après l'autre ([essaisPour]) : avec le code à distance du QR code,
     * l'https d'abord, puis la maison avec le code court. S'arrête au premier NAS qui accepte, ou qui refuse
     * le code lui-même (les deux codes d'un lien n'en font qu'un : si l'un est faux ou périmé, l'autre
     * aussi). Tout le reste fait passer à l'adresse suivante : NAS qui ne répond pas, refus d'un code venu
     * par le mauvais chemin, trop d'essais venus d'Internet (comptés à part de ceux de la maison), réponse
     * d'un autre appareil. Si rien ne marche, le message est celui de l'essai qui en dit le plus ([Constat]).
     *
     * @param lien le lien lu par [lireLien] qui a pré-rempli l'écran, s'il y en a un.
     */
    suspend fun appairer(adresseSaisie: String, codeSaisi: String, lien: Appairage.LectureLien.Valide? = null): Resultat {
        val c = client()
        val preparation = when (val p = essaisPour(adresseSaisie, codeSaisi, lien, c.choix::estPermise)) {
            is Preparation.Refusee -> return Resultat.Echec(p.message)
            is Preparation.Prete -> p
        }
        return withContext(conteneur.io) {
            var constat: Constat? = null
            for ((adresse, code) in preparation.essais) {
                val requete = RequeteAppairage(
                    code = code,
                    nom = Appareil.modele(),
                    modele = Appareil.modele(),
                    versionApp = conteneur.versionCode.toString(),
                )
                val reponse = try {
                    c.appairer(adresse, requete)
                } catch (e: NasInjoignable) {
                    val nouveau = if (e.demandePartie) Constat(Constat.PERDUE, TEXTE_REPONSE_PERDUE) else Constat(Constat.INJOIGNABLE, texteInjoignable(preparation))
                    constat = nouveau.ou(constat)
                    continue
                } catch (e: ErreurApi) {
                    conteneur.journal("attention", "Appairage refusé par le NAS (${e.statut}, ${if (e.duNas) e.code else "réponse étrangère"}).")
                    if (e.duNas && e.code in REFUS_DU_CODE) {
                        // Une réponse s'est perdue juste avant : c'est nous qui avons usé ce code.
                        return@withContext Resultat.Echec(if (constat?.rang == Constat.PERDUE) constat.message else texteErreur(e))
                    }
                    constat = constatDuRefus(e, adresse).ou(constat)
                    continue
                } catch (e: IllegalArgumentException) {
                    continue // adresse que le client refuse : rien n'est parti
                }
                return@withContext enregistrer(reponse, adresse)
            }
            Resultat.Echec(constat?.message ?: TEXTE_ADRESSE_REFUSEE)
        }
    }

    private fun constatDuRefus(e: ErreurApi, adresse: String): Constat = when {
        !e.duNas -> Constat(if (PolitiqueAdresses.estHttps(adresse)) Constat.ETRANGERE_HTTPS else Constat.ETRANGERE_HTTP, textePasPartitions(e.statut))
        e.code == CODE_HORS_MAISON -> Constat(Constat.HORS_MAISON, texteErreur(e))
        // L'adresse était bien en https : c'est le proxy inversé du NAS qui ne le dit pas à Partitions.
        e.code == CODE_SANS_HTTPS -> Constat(Constat.SANS_HTTPS, e.texte + " " + ACTION_PROXY)
        else -> Constat(Constat.REFUS, texteErreur(e))
    }

    /** Ce qu'un essai manqué apprend ; le plus grand rang l'emporte sur ce que les autres ont dit. */
    private class Constat(val rang: Int, val message: String) {
        /** Le plus parlant des deux ; à égalité, le premier trouvé. */
        fun ou(precedent: Constat?): Constat = if (precedent != null && precedent.rang >= rang) precedent else this

        companion object {
            /** Un autre appareil répond à l'adresse de la maison : on est sûrement sur un autre Wi-Fi. */
            const val ETRANGERE_HTTP = 0
            const val INJOIGNABLE = 1
            /** Le proxy inversé répond, mais pas Partitions derrière lui. */
            const val ETRANGERE_HTTPS = 2
            const val HORS_MAISON = 3
            const val SANS_HTTPS = 4
            const val REFUS = 5
            const val PERDUE = 6
        }
    }

    private sealed interface Preparation {
        /** [maisonSeulement] : le code vient d'un lien sans code à distance, le NAS n'a pas d'adresse https à proposer. */
        class Prete(val essais: List<Appairage.Essai>, val maisonSeulement: Boolean) : Preparation
        class Refusee(val message: String) : Preparation
    }

    /**
     * Les essais à faire, ou le message qui dit quoi corriger (rien n'est envoyé alors).
     *
     * Tant que le code saisi est un de ceux du lien, l'autre code est connu lui aussi : chaque adresse reçoit
     * le sien (la personne peut remplacer l'adresse https par celle de la maison sans toucher au code). Un code
     * tapé à la main ne va qu'avec son genre d'adresse ; un mélange n'est pas envoyé. L'adresse saisie passe
     * avant celles du lien, dans chaque groupe.
     */
    private fun essaisPour(
        adresseSaisie: String,
        codeSaisi: String,
        lien: Appairage.LectureLien.Valide?,
        estPermise: (String) -> Boolean,
    ): Preparation {
        val court = Appairage.normaliserCode(codeSaisi)
        val distant = Appairage.normaliserCodeDistant(codeSaisi)
        val code = court ?: distant ?: return Preparation.Refusee(TEXTE_CODE_MAL_FORME)
        val saisie = PolitiqueAdresses.normaliser(adresseSaisie)
        val candidates = (listOfNotNull(saisie) + lien?.adresses.orEmpty()).distinct()
        val codeDuLien = lien != null && (code == lien.code || code == lien.codeDistant)
        val essais = if (codeDuLien && (lien.codeDistant != null || saisie == null || saisie in lien.adresses)) {
            Appairage.essais(lien.code, lien.codeDistant, candidates)
        } else {
            val enHttps = distant != null
            if (saisie != null && PolitiqueAdresses.estHttps(saisie) != enHttps) {
                return Preparation.Refusee(if (enHttps) TEXTE_CODE_LONG_SANS_HTTPS else TEXTE_CODE_COURT_EN_HTTPS)
            }
            candidates.filter { PolitiqueAdresses.estHttps(it) == enHttps }.map { Appairage.Essai(it, code) }
        }
        if (essais.isEmpty()) return Preparation.Refusee(TEXTE_ADRESSE_MAL_FORMEE)
        val permis = essais.filter { estPermise(it.adresse) }
        if (permis.isEmpty()) return Preparation.Refusee(TEXTE_ADRESSE_REFUSEE)
        return Preparation.Prete(permis, maisonSeulement = codeDuLien && lien.codeDistant == null)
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
        /** Le code de la maison est arrivé autrement qu'en direct depuis la maison (`contrats/erreurs.json`). */
        const val CODE_HORS_MAISON = "appairage_hors_maison"

        /** Le code à distance est arrivé sans que le NAS sache qu'il venait en https. */
        const val CODE_SANS_HTTPS = "appairage_sans_https"

        /** Refus du code lui-même : inutile d'essayer une autre adresse. */
        private val REFUS_DU_CODE = setOf("code_invalide", "code_expire")

        /** « http:// » suivi d'une adresse déjà complète : le début pré-rempli du champ, laissé devant ce qu'on a tapé ou collé. */
        private val DEBUT_EN_TROP = Regex("^\\s*https?://\\s*(?=https?://)", RegexOption.IGNORE_CASE)

        /** Ce que la personne tape dans le champ de l'adresse, sans le « http:// » pré-rempli resté devant une adresse complète. */
        fun adresseTapee(texte: String): String = texte.replaceFirst(DEBUT_EN_TROP, "")

        /** Des adresses rendues par l'appairage : les https, dans l'ordre du NAS, et celle qui vient de servir. */
        fun adressesAGarder(rendues: List<String>, adresseUtilisee: String): List<String> =
            (rendues.mapNotNull { PolitiqueAdresses.normaliser(it) }.filter { it.startsWith("https://") || it == adresseUtilisee } + adresseUtilisee)
                .distinct()

        const val TEXTE_CODE_MAL_FORME =
            "Ce code n'est pas complet. Recopiez-le depuis la page Tablettes du site : 8 caractères (ABCD-EFGH) avec " +
                "l'adresse de la maison, 16 caractères (ABCD-EFGH-JKMN-PQRS) avec l'adresse en https://."
        const val TEXTE_CODE_COURT_EN_HTTPS =
            "Ce code court (8 caractères) va avec l'adresse de la maison (192.168…). Avec une adresse en https://, " +
                "tapez le code long (16 caractères) affiché dans le même cadre qu'elle sur la page Tablettes du site."
        const val TEXTE_CODE_LONG_SANS_HTTPS =
            "Ce code long (16 caractères) va avec l'adresse en https://. Tapez-la en entier, avec https:// au début, " +
                "comme sur la page Tablettes du site ; à la maison, vous pouvez aussi taper l'adresse locale et le code court (8 caractères)."
        const val TEXTE_ADRESSE_MAL_FORMEE =
            "Cette adresse n'est pas lisible. Recopiez celle de la page Tablettes du site : à la maison, par exemple 192.168.1.10:8050 ; " +
                "ailleurs, par exemple https://partitions.exemple.fr."
        const val TEXTE_ADRESSE_REFUSEE =
            "Cette adresse n'est pas acceptée : à la maison, utilisez l'adresse locale du NAS (192.168…) ; ailleurs, " +
                "l'adresse en https:// avec le code long (16 caractères)."
        const val TEXTE_NAS_INJOIGNABLE =
            "Le NAS ne répond pas à cette adresse. Vérifiez que la tablette est sur le Wi-Fi de la maison et que le NAS est allumé, " +
                "puis réessayez. Ailleurs qu'à la maison, tapez l'adresse en https:// et le code long (16 caractères), si la page " +
                "Tablettes du site les affiche."
        const val TEXTE_NAS_INJOIGNABLE_MAISON_SEULEMENT =
            "Le NAS ne répond pas à cette adresse. Vérifiez que la tablette est sur le Wi-Fi de la maison et que le NAS est allumé, " +
                "puis réessayez. Ce QR code ne marche qu'à la maison : la page « Ajouter une tablette ou un téléphone » du site dit " +
                "comment en relier une d'ailleurs."
        const val TEXTE_NAS_INJOIGNABLE_HTTPS =
            "Le NAS ne répond pas à cette adresse. Vérifiez l'adresse, la connexion à Internet de la tablette et que le NAS est allumé, " +
                "puis réessayez. À la maison, tapez plutôt l'adresse locale (192.168…) et le code court (8 caractères)."
        const val TEXTE_NAS_INJOIGNABLE_PARTOUT =
            "Le NAS ne répond ni par Internet, ni sur le réseau de la maison. Vérifiez qu'il est allumé et que la tablette est connectée " +
                "(Wi-Fi ou 4G), puis réessayez."
        const val TEXTE_REPONSE_PERDUE =
            "La connexion s'est coupée avant la réponse du NAS : le code a peut-être déjà servi. Affichez un nouveau code sur la page " +
                "Tablettes du site, puis recommencez. Rien n'est perdu sur la tablette."
        const val TEXTE_LIEN_ILLISIBLE =
            "Ce lien d'appairage n'est pas lisible. Tapez l'adresse et le code affichés sur la page Tablettes du site."
        const val TEXTE_LIEN_SANS_ADRESSE =
            "Le lien ne contient pas d'adresse utilisable. Tapez l'adresse locale du NAS affichée sur la page Tablettes du site."

        /** Suite du refus `appairage_sans_https` quand l'adresse était bien en https (guide d'installation, « En cas de souci »). */
        const val ACTION_PROXY =
            "L'adresse tapée est pourtant la bonne : il manque un réglage dans le proxy inversé du NAS (guide d'installation, " +
                "« En cas de souci »). En attendant, reliez la tablette à la maison, avec l'adresse locale et le code court (8 caractères)."

        /** Une réponse est arrivée, mais pas de Partitions : proxy sans l'appli derrière lui, box, autre appareil. */
        fun textePasPartitions(statut: Int): String =
            "Ce n'est pas Partitions qui répond à cette adresse (réponse $statut). Vérifiez l'adresse affichée sur la page Tablettes du site ; " +
                "si elle est juste, le NAS est peut-être en train de démarrer : réessayez dans quelques minutes."

        /** Le message d'un NAS muet, selon les adresses essayées et ce que le lien permettait. */
        private fun texteInjoignable(preparation: Preparation.Prete): String {
            val enHttps = preparation.essais.count { PolitiqueAdresses.estHttps(it.adresse) }
            return when (enHttps) {
                0 -> if (preparation.maisonSeulement) TEXTE_NAS_INJOIGNABLE_MAISON_SEULEMENT else TEXTE_NAS_INJOIGNABLE
                preparation.essais.size -> TEXTE_NAS_INJOIGNABLE_HTTPS
                else -> TEXTE_NAS_INJOIGNABLE_PARTOUT
            }
        }

        /** Le message d'une erreur du NAS : ce qui s'est passé, puis ce qu'on peut faire (catalogue `contrats/erreurs.json`). */
        fun texteErreur(e: ErreurApi): String = listOf(e.texte, e.action).filter { it.isNotEmpty() }.joinToString(" ")
    }
}
