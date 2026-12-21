package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.staticCompositionLocalOf
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.lecteur.imports.Recues
import fr.partitions.lecteur.imports.SuiviRecues
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.withContext
import java.io.File
import java.time.Instant
import java.time.ZoneId

/** La place prise par l'appli sur la tablette, en octets. */
data class PlaceTablette(
    val partitions: Long,
    val recues: Long,
    val miniatures: Long,
    val miseAJour: Long,
    val donnees: Long,
    val libre: Long,
) {
    val total: Long get() = partitions + recues + miniatures + miseAJour + donnees
}

/** Ce que « Libérer de la place » retirerait (ou a retiré). */
data class Liberation(
    val octets: Long = 0,
    val partitions: Int = 0,
    val recues: Int = 0,
    val miseAJour: Int = 0,
    /** Vrai : plus de la moitié des partitions seraient parties ; par prudence, aucune ne l'est. */
    val gardeFou: Boolean = false,
) {
    val vide: Boolean get() = octets == 0L && partitions == 0 && recues == 0 && miseAJour == 0
}

/** Ce qui serait perdu en effaçant les données de la tablette. */
data class Pertes(val modifications: Int, val recuesNonEnvoyees: Int, val rejets: Int) {
    val aucune: Boolean get() = modifications == 0 && recuesNonEnvoyees == 0 && rejets == 0
}

/**
 * Comment mesurer la place libre d'un dossier. Les tests la remplacent par une valeur fixe (sinon les
 * captures d'écran changeraient d'une machine à l'autre).
 */
val LocalPlaceLibre = staticCompositionLocalOf<(File) -> Long> { { it.usableSpace } }

/** Une synchronisation tourne : on ne touche à rien, il faut réessayer dans un instant. */
class SynchroEnCours : Exception("Une synchronisation est en cours. Réessayez dans un instant.")

/**
 * La rubrique « Tablette » des réglages : place utilisée, « Libérer de la place », « Effacer les
 * données de la tablette ». Rien ne s'efface sans une action explicite de la personne, et jamais
 * pendant une synchronisation (verrou de la synchro du noyau).
 */
class GestionTablette(
    private val conteneur: Conteneur,
    /** La place libre d'un dossier (remplacée dans les tests, pour des captures stables). */
    private val placeLibre: (File) -> Long = { it.usableSpace },
) {
    private val base get() = conteneur.base
    private val dossiers get() = conteneur.dossiers

    private fun taille(f: File): Long = if (!f.exists()) 0 else f.walkTopDown().filter { it.isFile }.sumOf { it.length() }

    suspend fun mesurer(): PlaceTablette = withContext(conteneur.io) {
        val bd = conteneur.contexte.getDatabasePath(BaseLecteur.NOM_FICHIER)
        val donnees = listOf("", "-wal", "-shm").sumOf { File(bd.path + it).takeIf { f -> f.isFile }?.length() ?: 0L }
        PlaceTablette(
            partitions = taille(dossiers.fichiers),
            recues = taille(dossiers.envois),
            miniatures = taille(dossiers.miniatures),
            miseAJour = taille(dossiers.maj),
            donnees = donnees,
            libre = placeLibre(dossiers.racine),
        )
    }

    /** Sous le verrou de la synchro (refusé si une synchro tourne). */
    private suspend fun <T> sousVerrou(bloc: suspend () -> T): T {
        if (!MoteurSynchro.VERROU_GLOBAL.tryLock()) throw SynchroEnCours()
        try {
            return bloc()
        } finally {
            MoteurSynchro.VERROU_GLOBAL.unlock()
        }
    }

    /** Les APK de mise à jour déjà installés (version ≤ celle de l'appli) : inutiles. */
    private fun vieuxApk(): List<File> = dossiers.maj.listFiles().orEmpty().filter { f ->
        val code = Regex("^partitions-(\\d+)\\.apk$").find(f.name)?.groupValues?.get(1)?.toLongOrNull()
        code != null && code <= conteneur.versionCode
    }

    /**
     * Les PDF de la bibliothèque sortis du périmètre, sans attendre les 7 jours (c'est la personne qui
     * le demande), mais avec toutes les autres protections du noyau (§12.4) : setlist à venir, favori,
     * partie ouverte depuis moins de 30 jours, mode scène, garde-fou des 50 %.
     */
    private fun pdfRetirables(reglages: ReglagesAppareil): Perimetre.PlanRetrait? {
        val utilisateur = conteneur.depot.etat().utilisateur ?: return null
        val maintenant = conteneur.horloges.maintenant()
        val d = LignesPerimetre.depuis(conteneur.depot.lignes())
        val ctx = Perimetre.Contexte(
            utilisateur = utilisateur,
            perimetre = reglages.perimetre,
            inclureAutreCompte = reglages.inclureAutreCompte,
            aujourdHui = maintenant.atZone(ZoneId.systemDefault()).toLocalDate(),
            maintenant = maintenant,
            partiesRecues = SuiviRecues(conteneur).partiesRecues(),
            ouvertures = ouvertures(),
        )
        // Tous les PDF présents sont vus « sortis depuis longtemps » : seuls ceux hors périmètre comptent.
        val locaux = base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }.map { Perimetre.FichierLocal(it.sha256, Instant.EPOCH) }
        return Perimetre.planifierRetrait(d, ctx, locaux, partiesOuvertes = emptySet(), modeScene = conteneur.etatScene.enScene)
    }

    private fun ouvertures(): Map<String, Instant> =
        base.ouvertures().toutes().mapNotNull { o -> OutilsJson.lireDate(o.derniere)?.let { o.partie to it } }.toMap()

    /** Ce que « Libérer de la place » retirerait, sans rien toucher. */
    suspend fun apercu(): Liberation = withContext(conteneur.io) { liberer(appliquer = false) }

    /** Libère la place (action de la personne, après confirmation). */
    suspend fun liberer(): Liberation = withContext(conteneur.io) { sousVerrou { liberer(appliquer = true) } }

    private suspend fun liberer(appliquer: Boolean): Liberation {
        var octets = 0L
        // 1. Les copies des reçues rangées (le PDF rangé est dans la bibliothèque) ou supprimées.
        val gestion = Recues(conteneur)
        var recues = 0
        for (e in base.envois().tous().filter { it.etat == EtatsEnvoi.RANGEE || it.etat == EtatsEnvoi.SUPPRIMEE }) {
            val copies = listOfNotNull(e.chemin, e.cheminAffichage).map { File(dossiers.racine, it) }.filter { it.isFile }
            if (copies.isEmpty()) continue
            recues++
            octets += if (appliquer) gestion.effacerCopies(e) else copies.sumOf { it.length() }
        }
        // 2. Les APK de mise à jour déjà installés.
        val apk = vieuxApk()
        for (f in apk) {
            val t = f.length()
            if (!appliquer || f.delete()) octets += t
        }
        // 3. Les PDF hors périmètre (protections du noyau).
        val plan = pdfRetirables(conteneur.reglagesActuels.value)
        var partitions = 0
        for (sha in plan?.aSupprimer.orEmpty()) {
            val f = dossiers.pdf(sha)
            val t = f.length()
            if (appliquer) {
                val ligne = base.fichiers().parSha(sha) ?: continue
                base.fichiers().ecrire(ligne.copy(etat = EtatsFichier.RETIRE, horsPerimetreDepuis = ligne.horsPerimetreDepuis ?: OutilsJson.texteDate(conteneur.horloges.maintenant())))
                if (f.isFile && !f.delete()) continue
                dossiers.miniature(sha).delete()
            }
            octets += t
            partitions++
        }
        val bilan = Liberation(octets, partitions, recues, apk.size, plan?.gardeFou == true)
        if (appliquer) {
            conteneur.journal(NiveauxJournal.INFO, "Place libérée : $octets octets ($partitions partitions, $recues reçues, ${apk.size} mises à jour)" + if (bilan.gardeFou) " ; garde-fou" else "")
        }
        return bilan
    }

    /** Ce qui serait perdu en effaçant tout (à dire avant de demander confirmation). */
    suspend fun pertes(): Pertes = withContext(conteneur.io) {
        Pertes(
            modifications = conteneur.depot.lignesEnAttente().size,
            recuesNonEnvoyees = base.envois().parEtat(EtatsEnvoi.A_ENVOYER).size,
            rejets = base.rejets().tous().count { it.ecarteLe == null },
        )
    }

    /**
     * Efface TOUTES les données de la tablette (action de la personne, après double confirmation) :
     * base locale, PDF, reçues, miniatures, mise à jour, jeton. Les réglages reviennent à leurs valeurs
     * par défaut (sauf le profil d'écran). Il faudra relier la tablette au NAS à nouveau.
     * Ce qui est déjà sur le NAS n'est pas touché.
     */
    suspend fun effacerTout() = withContext(conteneur.io) {
        sousVerrou {
            base.clearAllTables()
            for (d in listOf(dossiers.fichiers, dossiers.envois, dossiers.miniatures, dossiers.maj)) {
                d.listFiles().orEmpty().forEach { it.deleteRecursively() }
            }
            conteneur.coffre.effacer()
            conteneur.reglages.modifier { ReglagesAppareil(profilEcran = it.profilEcran, profilEcranChoisi = it.profilEcranChoisi) }
            // Écrit après l'effacement de la base (le journal y vit) : la trace reste.
            conteneur.journal(NiveauxJournal.ATTENTION, "Données de la tablette effacées à la demande de la personne")
        }
    }
}
