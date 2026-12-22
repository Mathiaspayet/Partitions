package fr.partitions.lecteur.commun

import android.util.Log
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineExceptionHandler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob

/**
 * Les pannes imprévues d'un travail de fond (synchro, mise à jour, écriture d'un réglage) : elles ne
 * doivent pas fermer l'appli pendant que quelqu'un joue (règle d'or 6), ni passer inaperçues. Elles vont
 * dans logcat (trace entière) et dans le journal de l'appli, que la synchro envoie au NAS.
 */
object Pannes {
    private const val ETIQUETTE = "Partitions"
    private const val LONGUEUR = 1_900 // le NAS garde 2 000 caractères par message
    private const val CAUSES = 3
    private const val APPELS = 8

    /** La ligne du journal : l'erreur, ses causes et les premiers appels de chacune (noms d'après le compactage). */
    fun texte(quoi: String, panne: Throwable): String {
        val causes = generateSequence(panne) { it.cause }.take(CAUSES).joinToString(" ; causée par ") { e ->
            val appels = e.stackTrace.take(APPELS).joinToString(" < ") { "${it.className}.${it.methodName}:${it.lineNumber}" }
            "${e.javaClass.name} (${e.message}) à $appels"
        }
        return "$quoi : panne imprévue, l'appli continue. $causes".take(LONGUEUR)
    }

    fun logcat(quoi: String, panne: Throwable) {
        Log.e(ETIQUETTE, quoi, panne)
    }

    /**
     * La portée des travaux qui survivent aux écrans. Sans `surPanne`, une erreur que personne n'attrape
     * dans l'un d'eux ferme toute l'appli.
     */
    fun portee(fil: CoroutineDispatcher, surPanne: (Throwable) -> Unit): CoroutineScope =
        CoroutineScope(SupervisorJob() + fil + CoroutineExceptionHandler { _, e -> surPanne(e) })
}
