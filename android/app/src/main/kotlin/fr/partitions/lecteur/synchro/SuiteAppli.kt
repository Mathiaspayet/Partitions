package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.imports.SuiviRecues
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.EtatTablette
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.perimetre.Correspondance
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.noyau.synchro.OutilsJson
import fr.partitions.noyau.synchro.SuiteSynchro
import java.io.File
import java.io.IOException

/**
 * Ce que l'appli fait après le tirage du moteur (§12.3 règle 2, §12.4, §12.11), dans cet ordre :
 * 1. envoi des partitions reçues sur la tablette (`POST /api/v1/imports`, un fichier par requête) ;
 * 2. état des imports envoyés (`GET /api/v1/imports?uuids=…`) ;
 *    ces deux étapes, et le passage « rangée » d'une reçue après les téléchargements, sont celles du
 *    module imports ([SuiviRecues], propriétaire des reçues et de leurs messages) ;
 * 3. recalcul du périmètre et passe de retrait (jamais en scène) ;
 * 4. téléchargement des PDF manquants, dans l'ordre du noyau, avec reprise et contrôle de la place ; en
 *    données mobiles, seulement ce que la personne a demandé, le reste attend le Wi-Fi ([attenteWifi]) ;
 * 5. miniatures de la bibliothèque : le haut de la première page que montre chaque partie
 *    (`/fichiers/<sha>/pages/<n>.jpg?cadre=titre`) ;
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
    private val recues: SuiviRecues,
    /** « Tout télécharger maintenant » d'une setlist : ses PDF passent en tête des téléchargements. */
    private val setlistPrioritaire: String? = null,
    /** Le réseau en cours est-il payé au volume (données mobiles) ? Relu avant chaque fichier. */
    private val reseauFacture: () -> Boolean = { false },
    /** « Télécharger maintenant », demandé en sachant qu'on est en données mobiles : tout part. */
    private val memeFacture: Boolean = false,
) : SuiteSynchro {
    /** Renseignés pendant la passe, lus par l'orchestrateur à la fin. */
    @Volatile var placeManquante: Long? = null
        private set

    @Volatile var fichiersManquants: Int = 0
        private set

    @Volatile var attenteWifi: AttenteWifi? = null
        private set

    private val local = PerimetreLocal(base, depot)

    private fun maintenant() = horloges.maintenant()

    private fun date() = OutilsJson.texteDate(maintenant())

    override fun apresTirage(continuer: () -> Boolean): EtatTablette? {
        val peut = { continuer() && !arreter() }
        val utilisateur = depot.etat().utilisateur ?: return null

        envoyerRecues(peut)
        if (!peut()) return null
        suivreImports(peut)

        val calcul = local.calculer(utilisateur, perimetre, inclureAutreCompte, maintenant())
        noterFichiersVoulus(calcul)
        RetraitFichiers(base, dossiers, depot).appliquer(calcul, partiesOuvertes(), enScene(), maintenant())

        if (telecharger && peut()) {
            telechargerManquants(calcul, peut)
            miniatures(peut)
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
        val total = base.envois().parEtat(EtatsEnvoi.A_ENVOYER).size.toLong()
        if (total == 0L) return
        avancer(EtapeSynchro.RECUES, 0, total)
        passager("Envoi des partitions reçues") { recues.envoyer(peut) }
    }

    private fun suivreImports(peut: () -> Boolean) {
        passager("Suivi des partitions reçues") { recues.suivre(peut) }
    }

    /**
     * Les PDF de la setlist prioritaire, dans l'ordre où ils passent devant les autres : ma partie de
     * chaque morceau, puis les autres parties de ses œuvres. Rien n'est ajouté au périmètre du noyau : ses
     * téléchargements sont seulement réordonnés. Vide sans setlist prioritaire.
     */
    private fun empreintesPrioritaires(calcul: PerimetreLocal.Calcul): Set<String> {
        val setlist = calcul.donnees.setlists.firstOrNull { it.uuid == setlistPrioritaire && !it.supprime } ?: return emptySet()
        val d = calcul.donnees
        val ensemble = setlist.ensemble?.takeIf { it.isNotEmpty() }
        val miennes = setlist.oeuvres.mapNotNull { Correspondance.maPartie(d.correspondance, calcul.contexte.utilisateur, it, ensemble) }
        val autres = d.parties.filter { it.oeuvre in setlist.oeuvres }.map { it.uuid }
        return (miennes + autres).mapNotNull { d.fichiers[it]?.sha256 }.toCollection(LinkedHashSet())
    }

    /** Une reçue validée dans SA partie quitte « Reçues » une fois le PDF rangé téléchargé. */
    private fun rangerRecues() {
        recues.verifierRangees()
    }

    /**
     * Un refus passager du NAS sur les reçues (NAS occupé…) ne doit pas empêcher les téléchargements :
     * on le note et on réessaiera à la prochaine synchro. Un 401 ou un 426 remonte au moteur (synchro
     * suspendue sans rien effacer) ; une coupure réseau aussi.
     */
    private fun passager(etape: String, bloc: () -> Unit) {
        try {
            bloc()
        } catch (e: ErreurApi) {
            if (e.jetonRefuse || e.miseAJourRequise) throw e
            depot.journal("attention", "$etape : le NAS a répondu ${e.statut} (${e.code}) ; nouvel essai à la prochaine synchronisation.")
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
        val prioritaires = empreintesPrioritaires(calcul)
        val rang = prioritaires.withIndex().associate { (i, sha) -> sha to i }
        val manquants = calcul.voulus
            .filter { base.fichiers().parSha(it.sha256)?.etat != EtatsFichier.PRESENT }
            .sortedBy { rang[it.sha256] ?: Int.MAX_VALUE }
        if (manquants.isEmpty()) {
            placeManquante = null
            return
        }
        val telechargeur = Telechargeur(dossiers.fichiers, client, placeLibre)
        placeManquante = null
        for ((i, f) in manquants.withIndex()) {
            if (!peut()) return
            // Données mobiles : seulement ce qui a été demandé (cette setlist, ou tout). Les PDF de la
            // setlist sont en tête : au premier autre, tout ce qui reste attend le Wi-Fi.
            if (!memeFacture && f.sha256 !in prioritaires && reseauFacture()) {
                val reste = manquants.drop(i)
                attenteWifi = AttenteWifi(reste.size, reste.sumOf { it.taille })
                return
            }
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

    /**
     * Miniatures « titre » des PDF présents (§12.4), jamais calculées pendant la lecture. Refaites si la première page
     * montrée ou sa rotation a changé ; l'ancienne reste à l'écran tant que la nouvelle n'est pas entière.
     */
    private fun miniatures(peut: () -> Boolean) {
        val reglages = premieresPages()
        val aFaire = base.fichiers().tous()
            .filter { it.etat == EtatsFichier.PRESENT }
            .map { it.sha256 to client.cheminMiniatureTitre(it.sha256, reglages[it.sha256]?.first ?: 0, reglages[it.sha256]?.second ?: 0) }
            .filter { (sha, chemin) -> !dossiers.miniatureTitre(sha).isFile || reglageMemorise(sha) != chemin }
            // D'abord celles qui manquent : une page mal tournée se reconnaît déjà.
            .sortedBy { (sha, _) -> dossiers.miniatureTitre(sha).isFile }
        if (aFaire.isEmpty()) return
        dossiers.miniatures.mkdirs()
        var posees = 0
        try {
            for ((i, demande) in aFaire.withIndex()) {
                if (!peut() || (!memeFacture && reseauFacture())) return
                avancer(EtapeSynchro.MINIATURES, i.toLong(), aFaire.size.toLong())
                if (telechargerMiniature(demande.first, demande.second)) posees++
            }
        } catch (e: IOException) {
            return // NAS parti : les miniatures attendront la prochaine synchro
        } finally {
            if (posees > 0) dossiers.signalerMiniatures()
        }
    }

    private fun telechargerMiniature(sha: String, chemin: String): Boolean = client.ouvrir(chemin, 0, null).use { reponse ->
        if (reponse.code != 200) return false
        val partiel = File(dossiers.miniatures, "$sha-titre.jpg.partiel")
        partiel.outputStream().use { reponse.body.byteStream().copyTo(it) }
        // Une miniature est un cache : on la pose d'un coup (jamais à moitié écrite). Le réglage après elle : une coupure
        // entre les deux la fait seulement redemander.
        if (!partiel.renameTo(dossiers.miniatureTitre(sha))) {
            partiel.delete()
            return false
        }
        dossiers.reglageMiniature(sha).writeText(chemin)
        true
    }

    private fun reglageMemorise(sha: String): String? = dossiers.reglageMiniature(sha).takeIf { it.isFile }?.readText()

    /**
     * Pour chaque PDF, la première page que montre sa partie et sa rotation (même règle que `premiere_page` du serveur) :
     * le début de l'ordre de lecture s'il y en a un, sinon la page 0. Deux parties sur le même PDF : toujours la même des
     * deux, pour ne pas redemander l'image à chaque synchro. Une feuille double coupée par le NAS n'a rien de particulier :
     * chaque page du nouveau PDF ne montre déjà que sa moitié (§5.6.8).
     */
    private fun premieresPages(): Map<String, Pair<Int, Int>> = base.parties().toutes()
        .filter { !it.sync.supprime && it.sha256.isNotEmpty() }
        .sortedByDescending { it.uuid }
        .associate { ligne ->
            val d = runCatching { JsonApi.decodeFromString(DonneesPartie.serializer(), ligne.sync.donnees) }.getOrNull() ?: DonneesPartie()
            val derniere = if (d.fichier.nbPages > 0) d.fichier.nbPages - 1 else Int.MAX_VALUE
            val page = d.ordreLecture?.firstOrNull()?.takeIf { it in 0..derniere } ?: 0
            val rotation = d.pages.getOrNull(page)?.rotation?.takeIf { it in ROTATIONS } ?: 0
            ligne.sha256 to (page to rotation)
        }

    companion object {
        private val ROTATIONS = setOf(0, 90, 180, 270)
        const val TEXTE_ABIME = "Fichier abîmé sur le NAS : il sera retéléchargé à la prochaine synchronisation."
        const val TEXTE_ALTERE = "Ce fichier a changé sur le NAS depuis son import : vérifiez la page État du site."
        const val TEXTE_INTROUVABLE = "Ce fichier est introuvable sur le NAS : vérifiez qu'il n'est pas à la corbeille du site."
    }
}
