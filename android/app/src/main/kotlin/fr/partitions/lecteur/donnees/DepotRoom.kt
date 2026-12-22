package fr.partitions.lecteur.donnees

import fr.partitions.noyau.synchro.Depot
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.OutilsJson
import fr.partitions.noyau.synchro.Rejet
import java.time.Instant

/**
 * Le dépôt du moteur de synchro du noyau, sur la base Room (architecture §12.3).
 *
 * - Chaque type synchronisable a sa table ; l'index `objet_local` (uuid → type) permet de retrouver
 *   une ligne à partir de son seul uuid, comme le moteur le demande.
 * - [transaction] est une vraie transaction SQLite (tout ou rien) : une page tirée et son curseur sont
 *   écrits ensemble, ou pas du tout (§12.3 règle 5).
 * - Les appels sont bloquants : jamais sur le fil principal (sauf dans les tests Robolectric).
 *
 * Personne d'autre que le moteur ([fr.partitions.noyau.synchro.MoteurSynchro]) et [EcrituresLocales]
 * n'écrit dans les tables synchronisables : c'est ce qui garantit que `version_locale` monte à chaque
 * modification et qu'aucun changement n'est oublié.
 */
class DepotRoom(
    private val base: BaseLecteur,
    private val maintenant: () -> Instant = Instant::now,
) : Depot {
    private val tables = tablesSynchro(base)
    private val objets = base.objets()

    private fun table(type: String): TableSynchro<*> =
        tables[type] ?: throw IllegalArgumentException("Type d'objet inconnu de la tablette : $type")

    override fun <T> transaction(bloc: () -> T): T {
        // Room exécute `executer` dans une transaction : si `bloc` lève une exception, tout est annulé.
        var resultat: Any? = null
        base.transactions().executer { resultat = bloc() }
        @Suppress("UNCHECKED_CAST")
        return resultat as T
    }

    override fun ligne(uuid: String): LigneLocale? {
        val type = objets.type(uuid) ?: return null
        return tables[type]?.lire(uuid)
    }

    override fun lignes(): List<LigneLocale> = tables.values.flatMap { it.toutes() }

    override fun lignesEnAttente(): List<LigneLocale> = tables.values.flatMap { it.enAttente() }

    override fun ecrire(ligne: LigneLocale) {
        val table = table(ligne.type)
        transaction {
            val ancien = objets.type(ligne.uuid)
            if (ancien != null && ancien != ligne.type) tables[ancien]?.retirer(ligne.uuid)
            table.ecrire(ligne)
            if (ancien != ligne.type) objets.ecrire(ObjetLocal(ligne.uuid, ligne.type))
        }
    }

    override fun retirer(uuid: String) {
        transaction {
            val type = objets.type(uuid)
            if (type != null) tables[type]?.retirer(uuid)
            objets.retirer(uuid)
        }
    }

    override fun etat(): EtatSynchro = etatSynchro(base.etatSynchro().lire())

    override fun ecrireEtat(etat: EtatSynchro) = base.etatSynchro().ecrire(ligneEtat(etat))

    override fun vus(): Set<String> = base.vus().tous().toSet()

    override fun ajouterVus(uuids: Collection<String>) {
        if (uuids.isEmpty()) return
        // Par paquets : SQLite limite le nombre de valeurs d'une même requête.
        uuids.chunked(500).forEach { paquet -> base.vus().ajouter(paquet.map { Vu(it) }) }
    }

    override fun viderVus() = base.vus().vider()

    override fun rejets(): List<Rejet> = base.rejets().tous().map { rejet(it) }

    override fun ajouterRejet(rejet: Rejet) {
        base.rejets().ajouter(ligneRejet(rejet))
    }

    override fun journal(niveau: String, message: String) {
        val journal = base.journal()
        val id = journal.ajouter(
            LigneJournal(quand = OutilsJson.texteDate(maintenant()), niveau = NiveauxJournal.normaliser(niveau), message = message),
        )
        // Journal borné : les plus anciennes lignes partent (liste fermée du §3.6 : les journaux).
        if (id % 100 == 0L) journal.borner(LIGNES_JOURNAL)
    }

    companion object {
        /** Nombre de lignes gardées dans le journal local. */
        const val LIGNES_JOURNAL = 2000
    }
}
