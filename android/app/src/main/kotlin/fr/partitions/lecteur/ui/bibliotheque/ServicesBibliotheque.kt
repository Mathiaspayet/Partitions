package fr.partitions.lecteur.ui.bibliotheque

import fr.partitions.lecteur.Conteneur
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOf
import java.util.Collections
import java.util.WeakHashMap

/**
 * Ce que les écrans de la bibliothèque demandent au module `synchro` (§12.3, §12.11, S5). Le module
 * synchro écrit l'implémentation et la BRANCHE au démarrage :
 * ```
 * ServicesBibliotheque.brancherSynchro(conteneur, monService)
 * ```
 * Tant que rien n'est branché, [ServiceSynchroNul] est utilisé : pas de bandeau « NAS éteint », et
 * « Tout télécharger maintenant » répond qu'il ne peut rien faire.
 */
interface ServiceSynchroBibliotheque {
    /**
     * Vrai quand la dernière tentative de synchronisation n'a pas joint le NAS (éteint le soir, hors
     * de la maison). C'est un état NORMAL : la bibliothèque affiche « NAS éteint ou hors de portée :
     * tout est disponible hors ligne », jamais en rouge, et rien en scène.
     */
    val nasInjoignable: Flow<Boolean>

    /**
     * « Tout télécharger maintenant » d'une setlist : une synchro prioritaire qui télécharge d'abord
     * les PDF de cette setlist. Ne fait rien en scène. Rend faux si la synchro ne peut pas partir
     * (déjà en cours, tablette pas appairée…) ; l'écran le dit alors sans fenêtre.
     */
    fun toutTelecharger(setlist: String): Boolean
}

/** Rien de branché : aucun bandeau, aucun téléchargement. */
object ServiceSynchroNul : ServiceSynchroBibliotheque {
    override val nasInjoignable: Flow<Boolean> = flowOf(false)
    override fun toutTelecharger(setlist: String): Boolean = false
}

/** Le registre des services branchés par les autres modules, un par Conteneur (donc un par appli). */
object ServicesBibliotheque {
    private val synchro: MutableMap<Conteneur, ServiceSynchroBibliotheque> = Collections.synchronizedMap(WeakHashMap())

    /** Appelé par le module synchro (par exemple dans `DeclencheursSynchro.demarrer()`). */
    fun brancherSynchro(conteneur: Conteneur, service: ServiceSynchroBibliotheque) {
        synchro[conteneur] = service
    }

    fun synchro(conteneur: Conteneur): ServiceSynchroBibliotheque = synchro[conteneur] ?: ServiceSynchroNul
}
