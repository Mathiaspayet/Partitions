package fr.partitions.lecteur

import android.app.Application
import android.content.ComponentCallbacks2
import android.content.Context
import androidx.annotation.VisibleForTesting
import fr.partitions.lecteur.commun.Appareil
import org.lsposed.hiddenapibypass.HiddenApiBypass

/**
 * L'application. Elle crée le [Conteneur] à la première demande (rien de lourd au démarrage), et
 * prépare le SDK Onyx sur les liseuses Onyx seulement (§12.8).
 */
class AppliPartitions : Application() {
    private var installe: Conteneur? = null

    val conteneur: Conteneur
        get() = installe ?: synchronized(this) { installe ?: Conteneur.pourAppli(this).also { installe = it } }

    /** Pour les tests : un conteneur préparé (base en mémoire…) à la place du vrai. */
    @VisibleForTesting
    fun installer(conteneur: Conteneur) {
        installe = conteneur
    }

    override fun attachBaseContext(base: Context) {
        super.attachBaseContext(base)
        // Le SDK Onyx appelle des API cachées d'Android : on les autorise, sur Onyx seulement (ailleurs,
        // et sous Robolectric, l'appel ferait plus de mal que de bien). Un échec n'empêche rien.
        if (Appareil.estOnyx()) {
            try {
                HiddenApiBypass.addHiddenApiExemptions("")
            } catch (e: Throwable) {
                // Sans exemption, le SDK Onyx sera simplement moins capable : la lecture marche quand même.
            }
        }
    }

    /**
     * Android demande de rendre de la mémoire : dès `TRIM_MEMORY_RUNNING_LOW`, appli cachée comprise
     * (`UI_HIDDEN`, `BACKGROUND` : depuis Android 14, les seuls niveaux encore envoyés), le cache des
     * pages est vidé sauf l'écran affiché ; le lecteur prépare de nouveau les voisins au retour (§12.5).
     */
    override fun onTrimMemory(niveau: Int) {
        super.onTrimMemory(niveau)
        @Suppress("DEPRECATION")
        if (niveau >= ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) installe?.memoireBasse()
    }
}
