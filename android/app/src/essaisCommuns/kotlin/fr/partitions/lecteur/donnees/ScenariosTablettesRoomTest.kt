package fr.partitions.lecteur.donnees

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.noyau.synchro.DepotMemoire
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.Rejet
import fr.partitions.noyau.synchro.ScenariosTablettesTest
import org.junit.After
import org.junit.runner.RunWith

/**
 * Tous les scénarios de contrats/synchro/tablettes.json (coupures, conflits, rebasage, restauration du
 * NAS avec ou sans M, ré-appairage, garde-fou…) rejoués par le VRAI moteur du noyau, mais sur la base
 * Room de l'appli ([DepotRoom]) au lieu du dépôt en mémoire : mêmes attentes, même règle « rien ne se
 * perd ». La liste vient du contrat : un scénario ajouté y passe aussi.
 */
@RunWith(AndroidJUnit4::class)
class ScenariosTablettesRoomTest : ScenariosTablettesTest() {
    private val bases = ArrayList<BaseLecteur>()

    override fun nouveauDepot(): DepotMemoire {
        val base = BaseLecteur.enMemoire(ApplicationProvider.getApplicationContext())
        bases.add(base)
        return DepotSurRoom(DepotRoom(base))
    }

    @After
    fun fermer() = bases.forEach { it.close() }

    /**
     * Le test du noyau attend un DepotMemoire (pour lire son journal) : celui-ci passe TOUT à Room et
     * ne garde en mémoire qu'une copie du journal.
     */
    private class DepotSurRoom(private val room: DepotRoom) : DepotMemoire() {
        override fun <T> transaction(bloc: () -> T): T = room.transaction(bloc)
        override fun ligne(uuid: String): LigneLocale? = room.ligne(uuid)
        override fun lignes(): List<LigneLocale> = room.lignes()
        override fun lignesEnAttente(): List<LigneLocale> = room.lignesEnAttente()
        override fun ecrire(ligne: LigneLocale) = room.ecrire(ligne)
        override fun retirer(uuid: String) = room.retirer(uuid)
        override fun etat(): EtatSynchro = room.etat()
        override fun ecrireEtat(etat: EtatSynchro) = room.ecrireEtat(etat)
        override fun vus(): Set<String> = room.vus()
        override fun ajouterVus(uuids: Collection<String>) = room.ajouterVus(uuids)
        override fun viderVus() = room.viderVus()
        override fun rejets(): List<Rejet> = room.rejets()
        override fun ajouterRejet(rejet: Rejet) = room.ajouterRejet(rejet)
        override fun journal(niveau: String, message: String) {
            super.journal(niveau, message)
            room.journal(niveau, message)
        }
    }
}
