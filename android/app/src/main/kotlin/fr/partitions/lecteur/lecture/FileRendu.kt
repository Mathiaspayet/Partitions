package fr.partitions.lecteur.lecture

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** Ordre de passage des rendus (§12.5) : pages visibles, puis suivantes, puis précédentes. */
enum class Priorite { VISIBLE, SUIVANTE, PRECEDENTE }

/**
 * La file à priorités du rendu (§12.5). Un seul travail à la fois, sur le fil [fil] (un seul thread) :
 * on prend toujours la demande la plus prioritaire (à priorité égale, la plus ancienne).
 *
 * [planifier] remplace tout le plan : une demande qui n'y figure plus et qui n'a pas encore démarré
 * est **annulée** (la page n'est plus utile : la personne a tourné plus vite que le rendu). Un rendu
 * déjà commencé va jusqu'au bout (PdfRenderer ne s'interrompt pas) et son image reste en cache.
 *
 * Générique : K = ce qu'il faut rendre (une tuile), V = le résultat (une image). [enCache] évite de
 * refaire ce qui est déjà prêt ; [produire] fait le travail (le rendu PDF).
 */
class FileRendu<K : Any, V : Any>(
    portee: CoroutineScope,
    fil: CoroutineDispatcher,
    private val enCache: (K) -> V?,
    private val produire: suspend (K) -> V,
) {
    private class Demande<K, V>(val cle: K, var priorite: Priorite, val ordre: Long) {
        val resultat = CompletableDeferred<V>()
    }

    private val verrou = Any()
    private val attente = LinkedHashMap<K, Demande<K, V>>()
    private var enCours: Demande<K, V>? = null
    private var compteur = 0L
    private val signal = Channel<Unit>(Channel.CONFLATED)

    /** Nombre de rendus faits (pour les tests et la mesure du temps de tournage). */
    @Volatile
    var rendusFaits = 0
        private set

    init {
        portee.launch(fil) {
            for (rien in signal) {
                while (isActive) {
                    val demande = synchronized(verrou) {
                        attente.values.minWithOrNull(compareBy<Demande<K, V>>({ it.priorite.ordinal }, { it.ordre }))
                            ?.also { attente.remove(it.cle); enCours = it }
                    } ?: break
                    try {
                        val valeur = enCache(demande.cle) ?: produire(demande.cle).also { rendusFaits++ }
                        demande.resultat.complete(valeur)
                    } catch (e: CancellationException) {
                        demande.resultat.cancel(e)
                        if (!isActive) throw e
                    } catch (e: Throwable) {
                        // Une page illisible ne doit jamais arrêter la file : l'erreur va à qui attend.
                        demande.resultat.completeExceptionally(e)
                    } finally {
                        synchronized(verrou) { enCours = null }
                    }
                }
            }
        }
    }

    /**
     * Nouveau plan de rendu : pour chaque clé, sa priorité. Renvoie, pour chaque clé, le résultat à
     * attendre (déjà prêt si l'image est en cache). Les demandes absentes du plan sont annulées.
     */
    fun planifier(plan: List<Pair<K, Priorite>>): Map<K, Deferred<V>> {
        val resultats = LinkedHashMap<K, Deferred<V>>()
        synchronized(verrou) {
            val voulues = plan.associate { it.first to it.second }
            // Annuler ce qui n'est plus utile (pas encore démarré).
            val iterateur = attente.values.iterator()
            while (iterateur.hasNext()) {
                val demande = iterateur.next()
                if (demande.cle !in voulues) {
                    iterateur.remove()
                    demande.resultat.cancel(CancellationException("Page plus utile"))
                }
            }
            for ((cle, priorite) in plan) {
                if (cle in resultats) continue
                val pret = enCache(cle)
                if (pret != null) {
                    resultats[cle] = CompletableDeferred(pret)
                    continue
                }
                val courant = enCours
                if (courant != null && courant.cle == cle) {
                    resultats[cle] = courant.resultat
                    continue
                }
                val existante = attente[cle]
                if (existante != null) {
                    existante.priorite = priorite
                    resultats[cle] = existante.resultat
                } else {
                    val demande = Demande<K, V>(cle, priorite, compteur++)
                    attente[cle] = demande
                    resultats[cle] = demande.resultat
                }
            }
        }
        signal.trySend(Unit)
        return resultats
    }

    /** Demandes en attente (pas encore démarrées), pour les tests. */
    val enAttente: List<K> get() = synchronized(verrou) { attente.keys.toList() }
}
