package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.OutilsJson
import java.time.Instant

/**
 * Le retrait des PDF sortis du périmètre (§12.4), avec les règles du noyau
 * ([Perimetre.planifierRetrait]) : 7 jours d'attente, partie ouverte, setlist à venir, favori,
 * ouverture depuis moins de 30 jours, jamais en scène, garde-fou des 50 %. Seuls les PDF partent :
 * les annotations restent dans Room, et le fichier reviendra à la synchro suivante s'il rentre dans le
 * périmètre.
 *
 * Deux usages :
 * - à chaque synchro (passe automatique) ;
 * - « Libérer de la place » (`liberation = true`) : demandé par la personne après une confirmation qui
 *   montre ce qui partira ; mêmes protections, sauf le délai de 7 jours.
 */
class RetraitFichiers(
    private val base: BaseLecteur,
    private val dossiers: Dossiers,
    private val depot: Depot,
) {
    /** Ce qu'une passe a retiré (ou retirerait, pour l'aperçu). */
    data class Bilan(val nombre: Int, val octets: Long, val gardeFou: Boolean)

    private fun lignesPresentes() = base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }

    /** Le plan du noyau, sans rien toucher. */
    fun planifier(calcul: PerimetreLocal.Calcul, partiesOuvertes: Set<String>, enScene: Boolean, liberation: Boolean): Perimetre.PlanRetrait {
        val locaux = lignesPresentes().map { Perimetre.FichierLocal(it.sha256, OutilsJson.lireDate(it.horsPerimetreDepuis)) }
        return Perimetre.planifierRetrait(calcul.donnees, calcul.contexte, locaux, partiesOuvertes, enScene, liberation)
    }

    /** Ce que « Libérer de la place » retirerait : nombre de partitions et place gagnée. */
    fun apercu(calcul: PerimetreLocal.Calcul, partiesOuvertes: Set<String>, enScene: Boolean): Bilan {
        val plan = planifier(calcul, partiesOuvertes, enScene, liberation = true)
        val octets = plan.aSupprimer.sumOf { taille(it) }
        return Bilan(plan.aSupprimer.size, octets, false)
    }

    private fun taille(sha256: String): Long {
        val fichier = dossiers.pdf(sha256)
        return if (fichier.isFile) fichier.length() else base.fichiers().parSha(sha256)?.taille ?: 0L
    }

    /** Applique le plan : dates de sortie posées ou effacées, PDF retirés. */
    fun appliquer(
        calcul: PerimetreLocal.Calcul,
        partiesOuvertes: Set<String>,
        enScene: Boolean,
        maintenant: Instant,
        liberation: Boolean = false,
    ): Bilan {
        val plan = planifier(calcul, partiesOuvertes, enScene, liberation)
        val dao = base.fichiers()
        val date = OutilsJson.texteDate(maintenant)
        for (sha in plan.sortis) dao.parSha(sha)?.let { dao.ecrire(it.copy(horsPerimetreDepuis = date)) }
        for (sha in plan.revenus) dao.parSha(sha)?.let { dao.ecrire(it.copy(horsPerimetreDepuis = null)) }
        var octets = 0L
        var nombre = 0
        for (sha in plan.aSupprimer) {
            val fichier = dossiers.pdf(sha)
            val taille = if (fichier.isFile) fichier.length() else 0L
            // Le PDF se retélécharge à tout moment ; la ligne reste (état « retiré ») pour l'historique.
            if (fichier.exists() && !fichier.delete()) continue
            octets += taille
            nombre++
            dao.parSha(sha)?.let { dao.ecrire(it.copy(etat = EtatsFichier.RETIRE, verifieLe = null, horsPerimetreDepuis = it.horsPerimetreDepuis ?: date)) }
        }
        if (plan.gardeFou) depot.journal("attention", Perimetre.JOURNAL_GARDE_FOU)
        if (nombre > 0) {
            val pourquoi = if (liberation) "« Libérer de la place »" else "sorties du périmètre depuis plus de 7 jours"
            val partitions = Formats.nombre(nombre, "partition retirée", "partitions retirées")
            depot.journal("info", "$partitions de la tablette ($pourquoi), ${Formats.taille(octets)} libérés.")
        }
        return Bilan(nombre, octets, plan.gardeFou)
    }
}
