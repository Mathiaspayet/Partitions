package fr.partitions.lecteur.ui.reglages

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.withContext
import java.time.ZoneId

/** Ce que coûterait un périmètre : nombre de partitions, taille totale, et ce qu'il reste à télécharger. */
data class Estimation(val parties: Int, val fichiers: Int, val octets: Long, val aTelecharger: Long)

/**
 * L'estimation de taille de chaque périmètre (§7.3), calculée par les règles du noyau
 * (`Perimetre.parties`) sur les données de la tablette, comme le fera la prochaine synchronisation.
 */
class EstimationPerimetre(private val conteneur: Conteneur) {
    /** Les quatre périmètres, de celui qui garde le plus à celui qui ne garde rien. */
    val perimetres = listOf(Perimetres.TOUT, Perimetres.MES_ENSEMBLES, Perimetres.MES_PARTIES, Perimetres.AUCUN)

    /** Estimation de chaque périmètre ; vide si la tablette n'est pas encore reliée au NAS. */
    suspend fun calculer(inclureAutreCompte: Boolean): Map<String, Estimation> = withContext(conteneur.io) {
        val utilisateur = conteneur.depot.etat().utilisateur ?: return@withContext emptyMap()
        val d = LignesPerimetre.depuis(conteneur.depot.lignes())
        val maintenant = conteneur.horloges.maintenant()
        val presents = conteneur.base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }.map { it.sha256 }.toSet()
        // Les mêmes « reçues toujours gardées » que la synchro (§7.3).
        val recues = PerimetreLocal(conteneur.base, conteneur.depot).partiesRecues()
        val ouvertures = conteneur.base.ouvertures().toutes().mapNotNull { o -> OutilsJson.lireDate(o.derniere)?.let { o.partie to it } }.toMap()
        perimetres.associateWith { p ->
            val ctx = Perimetre.Contexte(
                utilisateur = utilisateur,
                perimetre = p,
                inclureAutreCompte = inclureAutreCompte,
                aujourdHui = maintenant.atZone(ZoneId.systemDefault()).toLocalDate(),
                maintenant = maintenant,
                partiesRecues = recues,
                ouvertures = ouvertures,
            )
            val parties = Perimetre.parties(d, ctx)
            // Un même PDF peut servir à plusieurs parties : il n'est compté qu'une fois.
            val fichiers = parties.mapNotNull { d.fichiers[it] }.filter { it.sha256.isNotEmpty() }.distinctBy { it.sha256 }
            Estimation(
                parties = parties.size,
                fichiers = fichiers.size,
                octets = fichiers.sumOf { it.taille },
                aTelecharger = fichiers.filter { it.sha256 !in presents }.sumOf { it.taille },
            )
        }
    }
}
