package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.noyau.modeles.EtatSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.Perimetres
import fr.partitions.noyau.perimetre.Correspondance
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.perimetre.Perimetre
import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/**
 * Le périmètre de la tablette calculé à partir de la base locale (§7.3, §12.4). Les règles sont celles
 * du noyau ([Perimetre]) : ici, on ne fait que rassembler les données de Room pour les lui donner.
 */
class PerimetreLocal(
    private val base: BaseLecteur,
    private val depot: Depot,
    private val zone: ZoneId = ZoneId.systemDefault(),
) {
    /** Ce que la tablette doit avoir, et ce qu'elle a déjà. */
    data class Calcul(
        val donnees: Perimetre.Donnees,
        val contexte: Perimetre.Contexte,
        /** Les PDF à avoir, dans l'ordre des téléchargements (§12.4). */
        val voulus: List<Perimetre.Fichier>,
        /** Empreintes des PDF présents et vérifiés. */
        val presents: Set<String>,
    ) {
        val manquants: List<Perimetre.Fichier> get() = voulus.filter { it.sha256 !in presents }
    }

    /** Une estimation pour le choix du périmètre : combien de partitions et combien d'octets. */
    data class Estimation(val perimetre: String, val nombre: Int, val octets: Long)

    private fun listeJson(texte: String): List<String> =
        runCatching { JsonApi.decodeFromString(ListSerializer(String.serializer()), texte) }.getOrDefault(emptyList())

    /** Les parties nées des partitions reçues (uuid_partie et parties de l'import), sauf celles supprimées. */
    fun partiesRecues(): Set<String> = base.envois().tous()
        .filter { it.etat != EtatsEnvoi.SUPPRIMEE }
        .flatMap { listOf(it.uuidPartie) + listeJson(it.parties) }
        .toSet()

    private fun ouvertures(): Map<String, Instant> = base.ouvertures().toutes()
        .mapNotNull { o -> OutilsJson.lireDate(o.derniere)?.let { o.partie to it } }
        .toMap()

    fun aujourdHui(maintenant: Instant): LocalDate = LocalDate.ofInstant(maintenant, zone)

    fun contexte(utilisateur: String, perimetre: String, inclureAutreCompte: Boolean, maintenant: Instant) = Perimetre.Contexte(
        utilisateur = utilisateur,
        perimetre = perimetre,
        inclureAutreCompte = inclureAutreCompte,
        aujourdHui = aujourdHui(maintenant),
        maintenant = maintenant,
        partiesRecues = partiesRecues(),
        ouvertures = ouvertures(),
    )

    fun presents(): Set<String> = base.fichiers().tous().filter { it.etat == EtatsFichier.PRESENT }.map { it.sha256 }.toSet()

    fun calculer(utilisateur: String, perimetre: String, inclureAutreCompte: Boolean, maintenant: Instant): Calcul {
        val donnees = LignesPerimetre.depuis(depot.lignes())
        val ctx = contexte(utilisateur, perimetre, inclureAutreCompte, maintenant)
        return Calcul(donnees, ctx, Perimetre.aTelecharger(donnees, ctx), presents())
    }

    /** Taille de chaque choix de périmètre (écran « Partitions gardées sur la tablette »). */
    fun estimer(utilisateur: String, inclureAutreCompte: Boolean, maintenant: Instant): List<Estimation> {
        val donnees = LignesPerimetre.depuis(depot.lignes())
        return listOf(Perimetres.MES_PARTIES, Perimetres.MES_ENSEMBLES, Perimetres.TOUT, Perimetres.AUCUN).map { p ->
            val liste = Perimetre.aTelecharger(donnees, contexte(utilisateur, p, inclureAutreCompte, maintenant))
            Estimation(p, liste.size, liste.sumOf { it.taille })
        }
    }

    /**
     * L'état des setlists à venir pour le NAS (`etat.setlists` du PATCH /moi) : pour chacune, le nombre
     * de morceaux dont « ma partie » existe mais dont le PDF n'est pas encore sur la tablette.
     */
    fun setlistsAVenir(calcul: Calcul): List<EtatSetlist> {
        val ctx = calcul.contexte
        return Perimetre.setlistsRetenues(calcul.donnees, ctx.utilisateur, ctx.aujourdHui)
            .filter { it.date != null && !it.date!!.isBefore(ctx.aujourdHui) }
            .sortedBy { it.date }
            .map { s ->
                val ensemble = s.ensemble?.takeIf { it.isNotEmpty() }
                val manquants = s.oeuvres.count { oeuvre ->
                    val partie = Correspondance.maPartie(calcul.donnees.correspondance, ctx.utilisateur, oeuvre, ensemble)
                    val sha = partie?.let { calcul.donnees.fichiers[it]?.sha256 }
                    !sha.isNullOrEmpty() && sha !in calcul.presents
                }
                EtatSetlist(s.uuid, manquants)
            }
    }
}
