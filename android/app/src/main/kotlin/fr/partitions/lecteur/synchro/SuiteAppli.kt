package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.noyau.modeles.EtatTablette
import fr.partitions.noyau.modeles.ImportDistant
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.OutilsJson
import fr.partitions.noyau.synchro.SuiteSynchro
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.File
import java.io.IOException

/**
 * Ce que l'appli fait après le tirage du moteur (§12.3 règle 2, §12.4, §12.11), dans cet ordre :
 * 1. envoi des partitions reçues sur la tablette (`POST /api/v1/imports`, un fichier par requête) ;
 * 2. état des imports envoyés (`GET /api/v1/imports?uuids=…`) ;
 * 3. recalcul du périmètre et passe de retrait (jamais en scène) ;
 * 4. téléchargement des PDF manquants, dans l'ordre du noyau, avec reprise et contrôle de la place ;
 * 5. vignettes de la bibliothèque (`/fichiers/<sha>/pages/0.jpg?largeur=400`) ;
 * 6. calcul de l'état de la tablette, envoyé au NAS par le `PATCH /moi` du moteur.
 *
 * `continuer()` (donné par le moteur : faux en scène) est consulté avant chaque fichier ; `arreter()`
 * (le `isStopped` du travail en arrière-plan) aussi. Un 401 ou un 426 remonte au moteur, qui suspend la
 * synchro sans rien effacer ; une coupure réseau aussi (le partiel est gardé pour la reprise).
 */
internal class SuiteAppli(
    private val base: BaseLecteur,
    private val depot: Depot,
    private val dossiers: Dossiers,
    private val horloges: Horloges,
    private val client: ClientApi,
    private val perimetre: String,
    private val inclureAutreCompte: Boolean,
    private val placeLibre: () -> Long,
    private val telecharger: Boolean,
    private val partiesOuvertes: () -> Set<String>,
    private val enScene: () -> Boolean,
    private val arreter: () -> Boolean,
    private val enAttente: () -> Int,
    private val avancer: (EtapeSynchro, Long, Long) -> Unit,
) : SuiteSynchro {
    /** Renseignés pendant la passe, lus par l'orchestrateur à la fin. */
    @Volatile var placeManquante: Long? = null
        private set

    @Volatile var fichiersManquants: Int = 0
        private set

    private val local = PerimetreLocal(base, depot)

    private fun maintenant() = horloges.maintenant()

    private fun date() = OutilsJson.texteDate(maintenant())

    override fun apresTirage(continuer: () -> Boolean): EtatTablette? {
        val peut = { continuer() && !arreter() }
        val utilisateur = depot.etat().utilisateur ?: return null

        envoyerRecues(peut)
        if (!peut()) return null
        suivreImports()

        val calcul = local.calculer(utilisateur, perimetre, inclureAutreCompte, maintenant())
        noterFichiersVoulus(calcul)
        RetraitFichiers(base, dossiers, depot).appliquer(calcul, partiesOuvertes(), enScene(), maintenant())

        if (telecharger && peut()) {
            telechargerManquants(calcul, peut)
            vignettes(peut)
        }
        rangerRecues()

        val final = calcul.copy(presents = local.presents())
        fichiersManquants = final.manquants.size
        return EtatTablette(
            setlists = local.setlistsAVenir(final),
            fichiersManquants = fichiersManquants,
            placeLibre = placeLibre(),
            enAttente = enAttente(),
            rejets = depot.rejets().size,
        )
    }

    // ------------------------------------------------------------------------------------------
    // Partitions reçues (§12.11)
    // ------------------------------------------------------------------------------------------

    private fun envoyerRecues(peut: () -> Boolean) {
        val dao = base.envois()
        val aEnvoyer = dao.parEtat(EtatsEnvoi.A_ENVOYER)
        for ((i, envoi) in aEnvoyer.withIndex()) {
            if (!peut()) return
            avancer(EtapeSynchro.RECUES, i.toLong(), aEnvoyer.size.toLong())
            val fichier = File(dossiers.racine, envoi.chemin)
            if (!fichier.isFile) {
                dao.ecrire(envoi.copy(derniereErreur = "Le fichier n'est plus sur la tablette."))
                continue
            }
            try {
                val reponse = client.envoyerImport(envoi.uuid, fichier, envoi.nom, envoi.typeMime, envoi.uuidPartie)
                dao.ecrire(
                    envoi.copy(
                        etat = EtatsEnvoi.ENVOYEE, etatNas = reponse.import.etat.ifEmpty { null }, envoyeLe = date(),
                        essais = envoi.essais + 1, derniereErreur = null,
                    ),
                )
                depot.journal("info", "Partition reçue envoyée au NAS : ${envoi.nom}")
            } catch (e: ErreurApi) {
                if (e.jetonRefuse || e.miseAJourRequise) throw e
                dao.ecrire(refusImport(envoi, e))
                depot.journal("attention", "Envoi d'une partition reçue refusé (${e.statut}, ${e.code}) : ${envoi.nom}")
            }
        }
    }

    private fun suivreImports() {
        val dao = base.envois()
        val suivis = dao.parEtat(EtatsEnvoi.ENVOYEE)
        // Au plus 200 uuid par demande (§6.1) : on reste bien en dessous.
        for (paquet in suivis.chunked(100)) {
            val reponse = try {
                client.imports(paquet.map { it.uuid })
            } catch (e: ErreurApi) {
                if (e.jetonRefuse || e.miseAJourRequise) throw e
                depot.journal("attention", "État des imports illisible (${e.statut}, ${e.code}).")
                return
            }
            val parUuid = reponse.imports.associateBy { it.uuid }
            for (envoi in paquet) parUuid[envoi.uuid]?.let { dao.ecrire(etatRecue(envoi, it)) }
        }
    }

    /** Une reçue validée dans SA partie disparaît des reçues une fois le PDF rangé téléchargé. */
    private fun rangerRecues() {
        val dao = base.envois()
        for (envoi in dao.parEtat(EtatsEnvoi.ENVOYEE)) {
            if (envoi.etatNas != ETAT_VALIDE || envoi.uuidPartie !in liste(envoi.parties)) continue
            val partie = depot.ligne(envoi.uuidPartie) ?: continue
            val sha = ((partie.donnees["fichier"] as? JsonObject)?.get("sha256") as? JsonPrimitive)?.contentOrNull ?: continue
            if (base.fichiers().parSha(sha)?.etat == EtatsFichier.PRESENT) {
                dao.ecrire(envoi.copy(etat = EtatsEnvoi.RANGEE, message = null))
                depot.journal("info", "Partition reçue rangée sur le NAS : ${envoi.nom}")
            }
        }
    }

    // ------------------------------------------------------------------------------------------
    // Périmètre et téléchargements (§12.4)
    // ------------------------------------------------------------------------------------------

    /** Une ligne `fichier_local` pour chaque PDF voulu ; un PDF « présent » disparu du disque est à retélécharger. */
    private fun noterFichiersVoulus(calcul: PerimetreLocal.Calcul) {
        val dao = base.fichiers()
        for (f in calcul.voulus) {
            val actuel = dao.parSha(f.sha256)
            when {
                actuel == null -> dao.ecrire(FichierLocal(f.sha256, f.taille))
                actuel.etat == EtatsFichier.RETIRE -> dao.ecrire(actuel.copy(etat = EtatsFichier.A_TELECHARGER, taille = f.taille))
                actuel.etat == EtatsFichier.PRESENT && !dossiers.pdf(f.sha256).isFile ->
                    dao.ecrire(actuel.copy(etat = EtatsFichier.A_TELECHARGER, verifieLe = null))
            }
        }
    }

    private fun telechargerManquants(calcul: PerimetreLocal.Calcul, peut: () -> Boolean) {
        val manquants = calcul.voulus.filter { base.fichiers().parSha(it.sha256)?.etat != EtatsFichier.PRESENT }
        if (manquants.isEmpty()) {
            placeManquante = null
            return
        }
        val telechargeur = Telechargeur(dossiers.fichiers, client, placeLibre)
        placeManquante = null
        for ((i, f) in manquants.withIndex()) {
            if (!peut()) return
            avancer(EtapeSynchro.FICHIERS, i.toLong(), manquants.size.toLong())
            val issue = telechargeur.telecharger(f.sha256, f.taille, client.cheminFichier(f.sha256))
            noter(f, issue)
            when (issue) {
                is Telechargeur.Issue.PlaceInsuffisante -> {
                    placeManquante = issue.manque
                    depot.journal("attention", issue.message)
                    return
                }
                // Coupure au milieu : le partiel est gardé, la prochaine synchro reprendra là où on s'est arrêté.
                is Telechargeur.Issue.Interrompu -> {
                    depot.journal("info", "Téléchargement interrompu (${issue.cause?.javaClass?.simpleName ?: "fin de connexion"}) : reprise à la prochaine synchro.")
                    return
                }
                else -> Unit
            }
        }
        avancer(EtapeSynchro.FICHIERS, manquants.size.toLong(), manquants.size.toLong())
    }

    private fun noter(f: Perimetre.Fichier, issue: Telechargeur.Issue) {
        val dao = base.fichiers()
        val actuel = dao.parSha(f.sha256) ?: FichierLocal(f.sha256, f.taille)
        val nouveau = when (issue) {
            is Telechargeur.Issue.Pret ->
                actuel.copy(etat = EtatsFichier.PRESENT, verifieLe = date(), erreur = null, essais = 0, horsPerimetreDepuis = null)
            Telechargeur.Issue.Abime -> {
                depot.journal("erreur", "Empreinte fausse trois fois de suite : ${f.sha256}")
                actuel.copy(etat = EtatsFichier.ABIME, erreur = TEXTE_ABIME, essais = actuel.essais + 1)
            }
            Telechargeur.Issue.Altere -> actuel.copy(etat = EtatsFichier.ALTERE, erreur = TEXTE_ALTERE, essais = actuel.essais + 1)
            Telechargeur.Issue.Introuvable -> actuel.copy(erreur = TEXTE_INTROUVABLE, essais = actuel.essais + 1)
            is Telechargeur.Issue.Refus -> actuel.copy(erreur = issue.erreur.texte, essais = actuel.essais + 1)
            // Passagers : on réessaiera sans rien afficher.
            is Telechargeur.Issue.Indisponible, is Telechargeur.Issue.Interrompu, is Telechargeur.Issue.PlaceInsuffisante -> actuel
        }
        if (nouveau != actuel || dao.parSha(f.sha256) == null) dao.ecrire(nouveau)
    }

    /** Vignettes des PDF présents (petites images de la bibliothèque), jamais calculées pendant la lecture. */
    private fun vignettes(peut: () -> Boolean) {
        val aFaire = base.fichiers().tous()
            .filter { it.etat == EtatsFichier.PRESENT && !dossiers.miniature(it.sha256).isFile }
            .map { it.sha256 }
        dossiers.miniatures.mkdirs()
        for ((i, sha) in aFaire.withIndex()) {
            if (!peut()) return
            avancer(EtapeSynchro.MINIATURES, i.toLong(), aFaire.size.toLong())
            try {
                client.ouvrir(client.cheminMiniature(sha, 0, LARGEUR_VIGNETTE), 0, null).use { reponse ->
                    if (reponse.code == 200) {
                        val partiel = File(dossiers.miniatures, "$sha.jpg.partiel")
                        partiel.outputStream().use { reponse.body.byteStream().copyTo(it) }
                        // Une vignette est un cache : on la pose d'un coup (jamais à moitié écrite).
                        if (!partiel.renameTo(dossiers.miniature(sha))) partiel.delete()
                    }
                }
            } catch (e: IOException) {
                return // NAS parti : les vignettes attendront la prochaine synchro
            }
        }
    }

    companion object {
        const val LARGEUR_VIGNETTE = 400
        const val ETAT_VALIDE = "valide"
        const val ETAT_ECARTE = "ecarte"
        const val ETAT_ERREUR = "erreur"

        const val TEXTE_ABIME = "Fichier abîmé sur le NAS : il sera retéléchargé à la prochaine synchronisation."
        const val TEXTE_ALTERE = "Ce fichier a changé sur le NAS depuis son import : vérifiez la page État du site."
        const val TEXTE_INTROUVABLE = "Ce fichier est introuvable sur le NAS : vérifiez qu'il n'est pas à la corbeille du site."

        const val TEXTE_PLUSIEURS_PARTIES = "Rangée en plusieurs parties sur le NAS."
        const val TEXTE_AUTRE_PARTIE = "Rangée sur le NAS dans une autre partie."
        const val TEXTE_DOUBLON = "Déjà dans la bibliothèque."
        const val TEXTE_ECARTEE = "Écartée sur le NAS."
        const val TEXTE_ERREUR_NAS = "Le NAS n'a pas réussi à lire ce fichier : vérifiez-le sur la page Imports du site."

        private val LISTE = ListSerializer(String.serializer())

        fun liste(texte: String): List<String> = runCatching { JsonApi.decodeFromString(LISTE, texte) }.getOrDefault(emptyList())

        private fun texteListe(valeurs: List<String>) = JsonApi.encodeToString(LISTE, valeurs)

        /**
         * Ce que devient une reçue d'après l'état de son import sur le NAS (§12.11) :
         * - validée dans SA partie : elle reste « envoyée » jusqu'à ce que le PDF rangé soit téléchargé ;
         * - validée autrement, écartée ou doublon : elle reste, avec un message, et ses annotations restent
         *   sur la tablette jusqu'à ce que la personne la supprime ;
         * - en cours d'analyse ou à vérifier : rien ne change.
         */
        fun etatRecue(envoi: EnvoiImport, distant: ImportDistant): EnvoiImport {
            val maj = envoi.copy(
                etatNas = distant.etat.ifEmpty { null },
                oeuvres = texteListe(distant.oeuvres),
                parties = texteListe(distant.parties),
                doublonParties = texteListe(distant.doublonParties),
            )
            return when {
                distant.etat == ETAT_VALIDE && envoi.uuidPartie in distant.parties -> maj.copy(message = null)
                distant.etat == ETAT_VALIDE -> maj.copy(
                    etat = EtatsEnvoi.A_REVOIR,
                    message = if (distant.parties.size > 1) TEXTE_PLUSIEURS_PARTIES else TEXTE_AUTRE_PARTIE,
                )
                distant.etat == ETAT_ECARTE && distant.doublonParties.isNotEmpty() -> maj.copy(etat = EtatsEnvoi.A_REVOIR, message = TEXTE_DOUBLON)
                distant.etat == ETAT_ECARTE -> maj.copy(etat = EtatsEnvoi.A_REVOIR, message = TEXTE_ECARTEE)
                distant.etat == ETAT_ERREUR -> maj.copy(message = TEXTE_ERREUR_NAS)
                else -> maj.copy(message = null)
            }
        }

        /**
         * Un envoi refusé par le NAS. Trop gros, type refusé ou demande invalide : ça ne passera pas
         * mieux la prochaine fois, la reçue reste « à revoir » avec le message. Sinon (NAS occupé…),
         * on réessaiera à la prochaine synchro.
         */
        fun refusImport(envoi: EnvoiImport, erreur: ErreurApi): EnvoiImport {
            val texte = listOf(erreur.texte, erreur.action).filter { it.isNotEmpty() }.joinToString(" ")
            return if (erreur.statut in setOf(400, 413, 415, 422)) {
                envoi.copy(etat = EtatsEnvoi.A_REVOIR, message = texte, essais = envoi.essais + 1, derniereErreur = texte)
            } else {
                envoi.copy(essais = envoi.essais + 1, derniereErreur = texte)
            }
        }
    }
}
