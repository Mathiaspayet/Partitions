package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.staticCompositionLocalOf
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.lecteur.imports.Recues
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.lecteur.synchro.RetraitFichiers
import fr.partitions.noyau.synchro.MoteurSynchro
import kotlinx.coroutines.withContext
import java.io.File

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
     * Les PDF de la bibliothèque sortis du périmètre : le même retrait que la synchro (module synchro,
     * [RetraitFichiers] et règles du noyau, §12.4), en mode « Libérer de la place » : sans attendre les
     * 7 jours (c'est la personne qui le demande, après avoir vu ce qui partira), avec toutes les autres
     * protections (partie ouverte, setlist à venir, favori, partie ouverte depuis moins de 30 jours,
     * mode scène). Les annotations et les vignettes restent.
     */
    private fun retraitPdf(reglages: ReglagesAppareil, appliquer: Boolean): RetraitFichiers.Bilan? {
        val utilisateur = conteneur.depot.etat().utilisateur ?: return null
        val maintenant = conteneur.horloges.maintenant()
        val calcul = PerimetreLocal(base, conteneur.depot).calculer(utilisateur, reglages.perimetre, reglages.inclureAutreCompte, maintenant)
        val ouvertes = conteneur.declencheursSynchro.orchestrateur.partiesOuvertes()
        val retrait = RetraitFichiers(base, dossiers, conteneur.depot)
        val enScene = conteneur.etatScene.enScene
        return if (appliquer) retrait.appliquer(calcul, ouvertes, enScene, maintenant, liberation = true) else retrait.apercu(calcul, ouvertes, enScene)
    }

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
        // 3. Les PDF hors périmètre (protections du noyau, retrait du module synchro).
        val pdf = retraitPdf(conteneur.reglagesActuels.value, appliquer)
        octets += pdf?.octets ?: 0L
        val partitions = pdf?.nombre ?: 0
        val bilan = Liberation(octets, partitions, recues, apk.size, pdf?.gardeFou == true)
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
     * Efface TOUTES les données de la tablette (action de la personne, après double confirmation), par
     * la seule fonction qui le fait ([fr.partitions.lecteur.synchro.EffacementTablette], §12.3 règle 9) :
     * base locale, PDF, reçues, miniatures, mise à jour, jeton. Les réglages propres à l'appareil
     * (écran, pédale, zones…) restent ; le premier lancement recommence (il faudra relier la tablette
     * au NAS à nouveau). Ce qui est déjà sur le NAS n'est pas touché. Refusé pendant une synchro.
     */
    suspend fun effacerTout() {
        if (conteneur.declencheursSynchro.orchestrateur.occupee) throw SynchroEnCours()
        conteneur.declencheursSynchro.effacement.effacer()
    }
}
