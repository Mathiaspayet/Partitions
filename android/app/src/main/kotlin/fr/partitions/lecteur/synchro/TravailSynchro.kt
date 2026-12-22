package fr.partitions.lecteur.synchro

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import fr.partitions.lecteur.AppliPartitions
import java.util.concurrent.TimeUnit

/**
 * La synchro en arrière-plan (§12.3) : un travail périodique de WorkManager, toutes les 15 minutes quand
 * le réseau est là. C'est un bonus (les liseuses gèlent souvent les applis en arrière-plan) : les vrais
 * déclencheurs sont ceux de [DeclencheursSynchro]. Jamais « expedited », jamais `setForeground`, aucune
 * notification ; en données mobiles, les fiches et les annotations passent, les PDF attendent le Wi-Fi
 * ([OrchestrateurSynchro.synchroniser]) ; en scène ou avant la fin du premier lancement, il ne fait rien.
 */
class TravailSynchro(contexte: Context, parametres: WorkerParameters) : CoroutineWorker(contexte, parametres) {
    override suspend fun doWork(): Result {
        val appli = applicationContext as? AppliPartitions ?: return Result.success()
        val declencheurs = appli.conteneur.declencheursSynchro
        if (!declencheurs.permise()) return Result.success()
        // Le moteur s'arrête proprement entre deux fichiers si le système arrête le travail.
        declencheurs.orchestrateur.synchroniser(arreter = { isStopped })
        // Toujours « réussi » : le travail est périodique, inutile que le système le relance aussitôt.
        return Result.success()
    }

    companion object {
        const val NOM = "synchro"

        /** La demande périodique (15 min, réseau requis). */
        fun demande() = PeriodicWorkRequestBuilder<TravailSynchro>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()

        /** Inscrit le travail une fois pour toutes (UPDATE : une nouvelle version de l'appli le met à jour). */
        fun planifier(contexte: Context) {
            try {
                WorkManager.getInstance(contexte).enqueueUniquePeriodicWork(NOM, ExistingPeriodicWorkPolicy.UPDATE, demande())
            } catch (e: IllegalStateException) {
                // WorkManager pas prêt (tests sans initialisation) : les autres déclencheurs suffisent.
            }
        }
    }
}
