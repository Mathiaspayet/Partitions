package fr.partitions.noyau.synchro

import fr.partitions.noyau.modeles.Changement
import fr.partitions.noyau.modeles.EtatTablette
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.ObjetSynchro
import fr.partitions.noyau.modeles.RequeteEnvoi
import fr.partitions.noyau.modeles.RequeteMoi
import fr.partitions.noyau.modeles.ResultatChangement
import fr.partitions.noyau.modeles.Statuts
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.NasInjoignable
import kotlinx.coroutines.sync.Mutex
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.IOException
import java.util.UUID
import kotlin.math.max

/** Comment s'est terminée une synchro. */
enum class IssueSynchro {
    TERMINEE,
    DEJA_EN_COURS, // une autre synchro tournait : celle-ci s'est arrêtée aussitôt
    SCENE, // mode scène : arrêt propre, rien n'est montré
    JETON_REFUSE, // 401 : « Tablette déconnectée du NAS : la ré-appairer » ; rien n'est effacé
    MAJ_REQUISE, // version_app_minimale : la lecture continue, la synchro attend la mise à jour
    NAS_INJOIGNABLE, // éteint ou hors de portée : tout reste disponible hors ligne
    ERREUR,
}

data class BilanSynchro(
    val issue: IssueSynchro,
    val resultats: List<ResultatChangement> = emptyList(),
    val message: String? = null,
) {
    /** Nombre de changements par statut (applique, conflit, refuse). */
    val statuts: Map<String, Int> get() = resultats.groupingBy { it.statut }.eachCount()
}

/**
 * Ce que l'appli fait après le tirage (§12.3 règle 2) : état des imports envoyés, recalcul du
 * périmètre, téléchargements. Elle appelle `continuer()` avant chaque fichier et s'arrête s'il
 * renvoie faux (mode scène). Elle renvoie l'état à envoyer au NAS par PATCH /moi (ou null).
 */
fun interface SuiteSynchro {
    fun apresTirage(continuer: () -> Boolean): EtatTablette?
}

/**
 * Moteur de synchro de la tablette (architecture §12.3, §6.2 à §6.5). Mêmes règles que le modèle de
 * référence `TabletteSimulee` du banc Python (`serveur/bibliotheque/tests/test_echanges_banc.py`),
 * rejoué ici sur `contrats/synchro/tablettes.json`.
 *
 * Règles d'or : un changement n'est jamais perdu (il est acquitté, rebasé, renvoyé ou gardé dans les
 * rejets) ; une ligne en attente n'est jamais écrasée par le tirage ; un 401 n'efface rien.
 */
class MoteurSynchro(
    private val depot: Depot,
    private val api: ApiSynchro,
    private val horloges: Horloges = Horloges.SYSTEME,
    private val modeScene: () -> Boolean = { false },
    private val limite: Int = 500,
    private val versionCode: Long? = null,
    private val suite: SuiteSynchro? = null,
    private val enSuspens: (LigneLocale) -> Boolean = { false },
    private val verrou: Mutex = VERROU_GLOBAL,
    private val nouvelId: () -> String = { UUID.randomUUID().toString() },
) {
    companion object {
        /** Une seule synchro à la fois dans tout le processus (§12.3 règle 1). */
        val VERROU_GLOBAL = Mutex()
        const val CHANGEMENTS_PAR_LOT = 200
        const val OCTETS_PAR_LOT = 900_000 // sous la limite de 1 Mo du NAS, enveloppe comprise
        const val GARDE_FOU = "garde-fou : le NAS a beaucoup moins de partitions que la tablette, rien n'a été retiré"
    }

    private class Interrompue : Exception()

    private val profil: String? get() = depot.etat().utilisateur

    // ------------------------------------------------------------------------------------------
    // Modifications locales (hors ligne)
    // ------------------------------------------------------------------------------------------

    private fun toucher(ligne: LigneLocale) = ligne.copy(
        versionLocale = ligne.versionLocale + 1,
        modifieLe = OutilsJson.texteDate(horloges.maintenant()),
        ecouleMs = horloges.ecouleMs(),
        boot = horloges.boot(),
    )

    /** Création locale (annotation, setlist, favori…) : l'auteur est l'utilisateur du jeton. */
    fun creer(type: String, uuid: String, donnees: JsonObject): LigneLocale = depot.transaction {
        val ligne = toucher(LigneLocale(type = type, uuid = uuid, donnees = donnees, auteur = profil))
        depot.ecrire(ligne)
        ligne
    }

    /**
     * Modification locale : les champs donnés remplacent les anciens. Pour `pages`, un objet
     * `{"2": {"rotation": 90}}` ne change que les réglages cités de la page 2.
     */
    fun modifier(uuid: String, champs: JsonObject): LigneLocale = depot.transaction {
        val ligne = depot.ligne(uuid) ?: throw IllegalArgumentException("Élément inconnu de la tablette : $uuid")
        val donnees = LinkedHashMap(ligne.donnees)
        for ((cle, valeur) in champs) {
            if (cle == "pages" && valeur is JsonObject) {
                val pages = (donnees["pages"] as? JsonArray)?.toMutableList() ?: mutableListOf()
                for ((index, reglages) in valeur) {
                    val i = index.toInt()
                    while (pages.size <= i) pages.add(JsonObject(emptyMap()))
                    pages[i] = JsonObject((pages[i] as? JsonObject ?: JsonObject(emptyMap())) + (reglages as JsonObject))
                }
                donnees["pages"] = JsonArray(pages)
            } else {
                donnees[cle] = valeur
            }
        }
        val nouvelle = toucher(ligne.copy(donnees = JsonObject(donnees)))
        depot.ecrire(nouvelle)
        nouvelle
    }

    /** Suppression locale (gomme, setlist supprimée…) : elle part au NAS comme les autres changements. */
    fun supprimer(uuid: String): LigneLocale = depot.transaction {
        val ligne = depot.ligne(uuid) ?: throw IllegalArgumentException("Élément inconnu de la tablette : $uuid")
        val nouvelle = toucher(ligne.copy(supprime = true))
        depot.ecrire(nouvelle)
        nouvelle
    }

    // ------------------------------------------------------------------------------------------
    // Envoi (§6.4, §12.3 règles 3 et 4)
    // ------------------------------------------------------------------------------------------

    private fun ecrivable(ligne: LigneLocale) = ligne.type == TypesObjet.SETLIST || ligne.auteur == null || ligne.auteur == profil

    /** Les changements en attente que ce jeton peut envoyer (§12.3 règle 9). */
    fun file(): List<LigneLocale> = depot.lignesEnAttente().filter { ecrivable(it) }

    /** Changements en attente d'un autre compte (« N annotations de Camille en attente »), par auteur. */
    fun enAttenteDAutres(): Map<String, Int> =
        depot.lignesEnAttente().filter { !ecrivable(it) }.groupingBy { it.auteur ?: "" }.eachCount()

    /** Les champs modifiés depuis la version de base, et leurs valeurs de base (création : base = null). */
    private fun difference(ligne: LigneLocale): Pair<JsonObject, JsonObject?> {
        fun ecrit(cle: String) = ligne.type != TypesObjet.PARTIE || cle in TypesObjet.CHAMPS_PARTIE_ECRITS
        val base = ligne.donneesBase
        if (ligne.revisionBase == null || base == null) {
            return JsonObject(ligne.donnees.filterKeys { ecrit(it) }) to null
        }
        val donnees = LinkedHashMap<String, JsonElement>()
        val valeursBase = LinkedHashMap<String, JsonElement>()
        for ((cle, valeur) in ligne.donnees) {
            if (!ecrit(cle)) continue
            val ancienne = base[cle] ?: JsonNull
            if (OutilsJson.egaux(valeur, ancienne)) continue
            if (cle == "pages" && valeur is JsonArray) {
                val anciennes = ancienne as? JsonArray
                val pages = LinkedHashMap<String, JsonElement>()
                val pagesBase = LinkedHashMap<String, JsonElement>()
                valeur.forEachIndexed { index, page ->
                    val p = page as? JsonObject ?: JsonObject(emptyMap())
                    val pb = anciennes?.getOrNull(index) as? JsonObject ?: JsonObject(emptyMap())
                    val changes = TypesObjet.CLES_PAGE.filter { !OutilsJson.egaux(p[it], pb[it]) }
                    if (changes.isNotEmpty()) {
                        pages[index.toString()] = JsonObject(changes.associateWith { p[it] ?: JsonNull })
                        pagesBase[index.toString()] = JsonObject(changes.associateWith { pb[it] ?: JsonNull })
                    }
                }
                if (pages.isNotEmpty()) {
                    donnees["pages"] = JsonObject(pages)
                    valeursBase["pages"] = JsonObject(pagesBase)
                }
                continue
            }
            donnees[cle] = valeur
            valeursBase[cle] = ancienne
        }
        return JsonObject(donnees) to JsonObject(valeursBase)
    }

    /** Prépare le changement d'une ligne (et lui donne son id_changement, gardé pour un renvoi). */
    private fun preparer(ligne: LigneLocale): Pair<LigneLocale, Changement> {
        val avecId = if (ligne.idChangement == null || ligne.idVersion != ligne.versionLocale) {
            ligne.copy(idChangement = nouvelId(), idVersion = ligne.versionLocale).also { depot.ecrire(it) }
        } else {
            ligne
        }
        val (donnees, base) = difference(avecId)
        val boot = horloges.boot()
        val age = if (boot != null && avecId.boot == boot && avecId.ecouleMs != null) horloges.ecouleMs() - avecId.ecouleMs else null
        val changement = Changement(
            type = avecId.type,
            uuid = avecId.uuid,
            idChangement = avecId.idChangement!!,
            supprime = avecId.supprime,
            baseRevision = avecId.revisionBase,
            modifieLe = avecId.modifieLe,
            ageMs = age,
            donnees = donnees,
            base = base,
        )
        return avecId to changement
    }

    private fun taille(changement: Changement) = JsonApi.encodeToString(Changement.serializer(), changement).toByteArray().size

    /** Envoie toute la file, par lots (au plus 200 changements et environ 900 Ko par requête). */
    private fun envoyerFile(): List<ResultatChangement> {
        val resultats = ArrayList<ResultatChangement>()
        val file = file().filter { !enSuspens(it) }
        var lot = ArrayList<LigneLocale>()
        var octets = 0
        for (ligne in file) {
            val t = taille(preparerSansEcrire(ligne))
            if (lot.isNotEmpty() && (lot.size >= CHANGEMENTS_PAR_LOT || octets + t > OCTETS_PAR_LOT)) {
                envoyerLot(lot, resultats)
                lot = ArrayList()
                octets = 0
            }
            lot.add(ligne)
            octets += t
        }
        if (lot.isNotEmpty()) envoyerLot(lot, resultats)
        return resultats
    }

    private fun preparerSansEcrire(ligne: LigneLocale): Changement {
        val (donnees, base) = difference(ligne)
        return Changement(ligne.type, ligne.uuid, ligne.idChangement ?: "", ligne.supprime, ligne.revisionBase, ligne.modifieLe, null, donnees, base)
    }

    private fun envoyerLot(lot: List<LigneLocale>, resultats: MutableList<ResultatChangement>) {
        if (modeScene()) throw Interrompue()
        val prepares = depot.transaction {
            lot.mapNotNull { depot.ligne(it.uuid)?.takeIf { l -> l.enAttente }?.let { l -> preparer(l) } }
        }
        if (prepares.isEmpty()) return
        val envois = prepares.associate { (ligne, changement) -> ligne.uuid to Triple(ligne.versionLocale, ligne.donneesBase, changement) }
        val requete = RequeteEnvoi(OutilsJson.texteDate(horloges.maintenant()), prepares.map { it.second })
        val reponse = try {
            api.envoyer(requete)
        } catch (e: ErreurApi) {
            if (!e.tropGros) throw e
            if (prepares.size > 1) { // 413 : on coupe le lot en deux (§6.4.2)
                val moitie = prepares.size / 2
                envoyerLot(prepares.take(moitie).map { it.first }, resultats)
                envoyerLot(prepares.drop(moitie).map { it.first }, resultats)
            } else {
                depot.journal("erreur", "Changement trop gros pour le NAS, gardé sur la tablette : ${prepares[0].first.type} ${prepares[0].first.uuid}")
            }
            return
        }
        depot.transaction {
            for (resultat in reponse.resultats) {
                val (version, base, changement) = envois[resultat.uuid] ?: continue
                accuser(resultat, version, base, changement)
            }
        }
        resultats.addAll(reponse.resultats)
    }

    /** Accusé de réception d'un changement (§12.3 règle 4). */
    private fun accuser(resultat: ResultatChangement, versionEnvoyee: Long, baseEnvoyee: JsonObject?, changement: Changement) {
        val ligne = depot.ligne(resultat.uuid) ?: return
        if (resultat.statut == Statuts.REFUSE) {
            if (resultat.erreur == "objet_efface" && ligne.type in TypesObjet.CREES_PAR_TABLETTE && ecrivable(ligne) && ligne.revisionBase != null) {
                // Modification d'un objet effacé du NAS : la ligne repart en entier comme une création.
                depot.ecrire(ligne.copy(revisionBase = null, donneesBase = null, idChangement = null, idVersion = null))
                return
            }
            depot.ajouterRejet(
                Rejet(
                    uuid = resultat.uuid, type = ligne.type, idChangement = resultat.idChangement, erreur = resultat.erreur,
                    message = resultat.message, changement = JsonApi.encodeToString(Changement.serializer(), changement),
                    quand = OutilsJson.texteDate(horloges.maintenant()),
                ),
            )
            depot.ecrire(ligne.copy(versionEnvoyee = max(ligne.versionEnvoyee, versionEnvoyee)))
            return
        }
        val objet = resultat.objet
        if (objet == null) { // suppression d'un objet inconnu du NAS : plus rien à garder
            if (ligne.versionLocale == versionEnvoyee) depot.retirer(ligne.uuid)
            return
        }
        val nouvelle = if (ligne.versionLocale == versionEnvoyee) {
            if (objet.supprime) {
                depot.retirer(ligne.uuid)
                return
            }
            ligne.copy(donnees = objet.donnees, supprime = false, versionEnvoyee = versionEnvoyee)
        } else {
            // Rebasage : les champs modifiés localement depuis l'envoi sont réappliqués sur la version du NAS.
            val locales = ligne.donnees.filter { (cle, valeur) -> baseEnvoyee == null || !OutilsJson.egaux(baseEnvoyee[cle], valeur) }
            ligne.copy(donnees = JsonObject(objet.donnees + locales), versionEnvoyee = versionEnvoyee)
        }
        depot.ecrire(nouvelle.copy(revisionBase = objet.revision, donneesBase = objet.donnees))
    }

    // ------------------------------------------------------------------------------------------
    // Tirage (§6.2, §6.3, §12.3 règles 5, 7 et 8)
    // ------------------------------------------------------------------------------------------

    /** Une ligne tirée (§12.3 règle 5). */
    private fun prendre(objet: ObjetSynchro, forcer: Boolean = false) {
        if (objet.type !in TypesObjet.TOUS) return // type inconnu : sauté (§6.7)
        val ligne = depot.ligne(objet.uuid)
        if (ligne != null && ligne.enAttente) return
        val base = ligne?.revisionBase
        if (ligne != null && !forcer && base != null && objet.revision <= base) return
        if (objet.supprime) {
            depot.retirer(objet.uuid)
            return
        }
        val auteur = if (objet.type != TypesObjet.SETLIST) (objet.donnees["utilisateur"] as? JsonPrimitive)?.contentOrNull else null
        depot.ecrire(
            LigneLocale(
                type = objet.type, uuid = objet.uuid, donnees = objet.donnees,
                revisionBase = objet.revision, donneesBase = objet.donnees, auteur = auteur,
            ),
        )
    }

    /** Une ligne reçue pendant une réconciliation (§12.3 règle 8 a et b). */
    private fun prendreReconciliation(objet: ObjetSynchro) {
        val ligne = depot.ligne(objet.uuid)
        val base = ligne?.revisionBase
        when {
            objet.type !in TypesObjet.CREES_PAR_TABLETTE && objet.type != TypesObjet.PARTIE -> prendre(objet, forcer = true)
            ligne == null -> prendre(objet, forcer = true)
            ligne.enAttente -> Unit
            base != null && base > objet.revision -> {
                // Version acquittée puis perdue par la restauration : renvoyée comme modification.
                if (ecrivable(ligne)) {
                    depot.ecrire(toucher(ligne.copy(donneesBase = objet.donnees, revisionBase = objet.revision)))
                } else {
                    prendre(objet, forcer = true)
                }
            }
            else -> prendre(objet, forcer = true)
        }
    }

    private fun tirer() {
        if (depot.etat().modeComplet != null) {
            continuerComplet()
            return
        }
        while (true) {
            if (modeScene()) throw Interrompue()
            val page = api.tirer(depot.etat().curseur, limite, false)
            if (page.reinitialiser) {
                demarrerComplet(ModesComplets.REINITIALISATION, depot.etat().epoque)
                continuerComplet()
                return
            }
            depot.transaction {
                page.objets.forEach { prendre(it) }
                val etat = depot.etat()
                depot.ecrireEtat(etat.copy(curseur = max(etat.curseur, page.revision), seuil = page.seuil))
            }
            if (!page.encore) return
        }
    }

    private fun demarrerComplet(mode: String, epoqueCible: String?) = depot.transaction {
        depot.viderVus()
        depot.ecrireEtat(depot.etat().copy(modeComplet = mode, depuisComplet = 0, seuilComplet = null, epoqueCible = epoqueCible))
    }

    /** Tirage complet page après page (reprise possible après une coupure), puis fin du mode complet. */
    private fun continuerComplet() {
        while (true) {
            if (modeScene()) throw Interrompue()
            val etat = depot.etat()
            val page = api.tirer(etat.depuisComplet, limite, true)
            if (etat.seuilComplet != null && page.seuil != etat.seuilComplet) {
                // Le seuil a changé pendant le mode complet : on recommence (§6.3 étape 4).
                depot.transaction {
                    depot.viderVus()
                    depot.ecrireEtat(depot.etat().copy(depuisComplet = 0, seuilComplet = null))
                }
                continue
            }
            depot.transaction {
                depot.ajouterVus(page.objets.map { it.uuid })
                for (objet in page.objets) {
                    if (etat.modeComplet == ModesComplets.RECONCILIATION) prendreReconciliation(objet) else prendre(objet)
                }
                depot.ecrireEtat(depot.etat().copy(depuisComplet = page.revision, seuilComplet = page.seuil))
            }
            if (!page.encore) break
        }
        if (depot.etat().modeComplet == ModesComplets.RECONCILIATION) terminerReconciliation() else terminerReinitialisation()
    }

    /** Retire les lignes absentes du NAS, sauf en attente, avec le garde-fou des 50 % des parties (§6.3 étape 5). */
    private fun retirerAbsents(presents: Set<String>, peutGarder: (LigneLocale) -> Boolean): Int {
        val lignes = depot.lignes()
        val aRetirer = lignes.filter { it.uuid !in presents && !it.enAttente && !peutGarder(it) }
        val partiesLocales = lignes.count { it.type == TypesObjet.PARTIE }
        val partiesRetirees = aRetirer.count { it.type == TypesObjet.PARTIE }
        if (partiesLocales > 0 && partiesRetirees * 2 > partiesLocales) {
            depot.journal("avertissement", GARDE_FOU)
            depot.ecrireEtat(depot.etat().copy(gardeFou = true))
            return 0
        }
        aRetirer.forEach { depot.retirer(it.uuid) }
        return aRetirer.size
    }

    private fun terminerReinitialisation() = depot.transaction {
        val vus = depot.vus()
        retirerAbsents(vus) { false }
        for (ligne in depot.lignes()) {
            if (ligne.uuid !in vus && ligne.enAttente && ligne.revisionBase != null) {
                // Gardée parce qu'en attente, mais effacée du NAS : elle repart comme une création.
                depot.ecrire(ligne.copy(revisionBase = null, donneesBase = null, idChangement = null, idVersion = null))
            }
        }
        val etat = depot.etat()
        depot.ecrireEtat(etat.copy(curseur = etat.depuisComplet, seuil = etat.seuilComplet, modeComplet = null))
        depot.viderVus()
    }

    private fun terminerReconciliation() {
        depot.transaction {
            val vus = depot.vus()
            for (ligne in depot.lignes()) {
                if (ligne.uuid in vus || ligne.supprime) continue
                if (ligne.type in TypesObjet.CREES_PAR_TABLETTE && ecrivable(ligne)) {
                    // Absente du NAS restauré : renvoyée comme création (base_revision null, nouvel id).
                    depot.ecrire(toucher(ligne.copy(revisionBase = null, donneesBase = null)))
                }
            }
        }
        envoyerFile()
        depot.transaction {
            retirerAbsents(depot.vus()) { it.type in TypesObjet.CREES_PAR_TABLETTE && ecrivable(it) }
            val etat = depot.etat()
            depot.ecrireEtat(
                etat.copy(curseur = etat.depuisComplet, seuil = etat.seuilComplet, epoque = etat.epoqueCible ?: etat.epoque, modeComplet = null),
            )
            depot.viderVus()
        }
    }

    // ------------------------------------------------------------------------------------------
    // Cycle complet (§12.3 règle 2)
    // ------------------------------------------------------------------------------------------

    /** Envoi seul de la file (sans GET /moi ni tirage). */
    fun envoyer(): BilanSynchro = avecVerrou { BilanSynchro(IssueSynchro.TERMINEE, envoyerFile()) }

    /** Tirage seul. */
    fun tirerSeulement(): BilanSynchro = avecVerrou {
        tirer()
        BilanSynchro(IssueSynchro.TERMINEE)
    }

    /**
     * Synchro complète : GET /moi (époque, adresses, version minimale), réconciliation si l'époque a
     * changé, envoi de toute la file, tirage jusqu'au bout, suite de l'appli (imports, périmètre,
     * téléchargements), puis PATCH /moi avec l'état de la tablette.
     */
    fun synchroniser(): BilanSynchro = avecVerrou {
        val moi = api.moi()
        val minimale = moi.serveur.versionAppMinimale
        if (versionCode != null && minimale != null && versionCode < minimale) {
            depot.ecrireEtat(depot.etat().copy(majRequise = true))
            return@avecVerrou BilanSynchro(IssueSynchro.MAJ_REQUISE, message = "Mettez à jour l'appli pour synchroniser de nouveau.")
        }
        depot.ecrireEtat(
            depot.etat().copy(adresses = moi.adresses.ifEmpty { depot.etat().adresses }, majRequise = false, jetonRefuse = false),
        )
        val epoque = moi.serveur.epoque
        val etat = depot.etat()
        if (etat.modeComplet == ModesComplets.RECONCILIATION) {
            continuerComplet()
        } else if (etat.epoque != null && epoque != null && (epoque != etat.epoque || moi.serveur.revision < etat.curseur)) {
            demarrerComplet(ModesComplets.RECONCILIATION, epoque)
            continuerComplet()
        }
        if (epoque != null && depot.etat().modeComplet == null) depot.ecrireEtat(depot.etat().copy(epoque = epoque))
        val resultats = envoyerFile()
        tirer()
        val etatTablette = suite?.apresTirage { !modeScene() } ?: EtatTablette(enAttente = file().size, rejets = depot.rejets().size)
        if (modeScene()) throw Interrompue()
        api.modifierMoi(RequeteMoi(etat = etatTablette))
        depot.ecrireEtat(depot.etat().copy(derniereSynchro = OutilsJson.texteDate(horloges.maintenant())))
        BilanSynchro(IssueSynchro.TERMINEE, resultats)
    }

    /**
     * Après un ré-appairage (§12.3 règle 9) : la base locale, la file et les fichiers sont gardés.
     * Même utilisateur et même époque : le curseur reste ; sinon tirage complet (réconciliation si
     * l'époque a changé), sans supprimer les lignes en attente.
     */
    fun apresAppairage(utilisateur: String, epoque: String?) = depot.transaction {
        val etat = depot.etat()
        val memeCompte = etat.utilisateur == null || etat.utilisateur == utilisateur
        depot.ecrireEtat(etat.copy(utilisateur = utilisateur, jetonRefuse = false))
        when {
            etat.epoque != null && epoque != null && epoque != etat.epoque -> {
                depot.viderVus()
                depot.ecrireEtat(depot.etat().copy(modeComplet = ModesComplets.RECONCILIATION, depuisComplet = 0, seuilComplet = null, epoqueCible = epoque))
            }
            !memeCompte -> {
                depot.viderVus()
                depot.ecrireEtat(depot.etat().copy(modeComplet = ModesComplets.REINITIALISATION, depuisComplet = 0, seuilComplet = null, epoqueCible = epoque))
            }
            etat.epoque == null && epoque != null -> depot.ecrireEtat(depot.etat().copy(epoque = epoque))
        }
    }

    private fun avecVerrou(bloc: () -> BilanSynchro): BilanSynchro {
        if (!verrou.tryLock()) return BilanSynchro(IssueSynchro.DEJA_EN_COURS)
        try {
            if (modeScene()) return BilanSynchro(IssueSynchro.SCENE)
            if (depot.etat().jetonRefuse) {
                return BilanSynchro(IssueSynchro.JETON_REFUSE, message = "Tablette déconnectée du NAS : la ré-appairer.")
            }
            return bloc()
        } catch (e: Interrompue) {
            return BilanSynchro(IssueSynchro.SCENE)
        } catch (e: ErreurApi) {
            if (e.jetonRefuse) {
                // Rien n'est effacé : on note seulement que la tablette doit être ré-appairée.
                depot.ecrireEtat(depot.etat().copy(jetonRefuse = true))
                depot.journal("avertissement", "Jeton refusé par le NAS (401) : synchro suspendue, rien n'a été effacé.")
                return BilanSynchro(IssueSynchro.JETON_REFUSE, message = "Tablette déconnectée du NAS : la ré-appairer.")
            }
            if (e.miseAJourRequise) {
                depot.ecrireEtat(depot.etat().copy(majRequise = true))
                return BilanSynchro(IssueSynchro.MAJ_REQUISE, message = "Mettez à jour l'appli pour synchroniser de nouveau.")
            }
            depot.journal("erreur", "Synchro interrompue : ${e.message}")
            return BilanSynchro(IssueSynchro.ERREUR, message = listOf(e.texte, e.action).filter { it.isNotEmpty() }.joinToString(" "))
        } catch (e: IOException) {
            return BilanSynchro(IssueSynchro.NAS_INJOIGNABLE, message = NasInjoignable.TEXTE)
        } finally {
            verrou.unlock()
        }
    }
}
