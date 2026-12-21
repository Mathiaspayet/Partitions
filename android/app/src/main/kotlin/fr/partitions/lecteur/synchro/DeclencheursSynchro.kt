package fr.partitions.lecteur.synchro

import fr.partitions.lecteur.Conteneur

/**
 * Ce qui lance la synchro (§12.3) : passage au premier plan, réseau retrouvé, toutes les 15 minutes
 * en journée, bouton « Synchroniser » ; jamais en scène.
 *
 * PROVISOIRE (socle) : ne lance rien. Le module `synchro` remplace ce corps (WorkManager, MoteurSynchro
 * avec conteneur.depot et conteneur.clientApi, SuiteSynchro : imports, périmètre, téléchargements).
 */
class DeclencheursSynchro(@Suppress("unused") private val conteneur: Conteneur) {
    /** Appelé une fois au démarrage de l'appli. */
    fun demarrer() = Unit
}
