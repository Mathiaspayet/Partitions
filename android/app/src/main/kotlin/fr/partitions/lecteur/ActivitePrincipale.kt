package fr.partitions.lecteur

import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.compose.ui.platform.ComposeView
import androidx.lifecycle.lifecycleScope
import fr.partitions.lecteur.commun.lireLienAppairage
import fr.partitions.lecteur.commun.lirePartage
import fr.partitions.lecteur.tournepage.RacineFenetre
import fr.partitions.lecteur.ui.RacinePartitions
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteRecues
import kotlinx.coroutines.launch

/**
 * La seule activité de l'appli (§12.1). Elle ne se recrée pas quand on tourne l'écran (configChanges
 * du manifeste) : la page lue ne « saute » jamais.
 *
 * - les touches (pédale) passent d'abord par le module tournepage, avant Compose (§12.7) ; la vue racine
 *   ([RacineFenetre]) empêche Android d'avaler le premier appui qui suit un toucher ;
 * - un partage de fichiers (« Envoyer vers Partitions ») est déposé pour le module imports ;
 * - un lien `partitions://appairer?…` ouvre l'écran d'appairage pré-rempli.
 * En scène, ni l'un ni l'autre ne change d'écran (rien ne doit surprendre) : le partage attend.
 */
class ActivitePrincipale : ComponentActivity() {
    private val conteneur: Conteneur get() = (application as AppliPartitions).conteneur

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val premiereCreation = savedInstanceState == null
        lifecycleScope.launch {
            // L'état de la scène est relu AVANT de traiter un partage ou un lien : si l'appli s'était
            // arrêtée en pleine scène, rien ne doit changer d'écran au redémarrage.
            conteneur.demarrer()
            if (premiereCreation) traiter(intent)
        }
        // Comme `setContent { }` d'androidx.activity (mêmes dimensions), dans la vue racine en plus.
        val interfaceAppli = ComposeView(this).apply { setContent { RacinePartitions(conteneur) } }
        setContentView(RacineFenetre(this).apply { addView(interfaceAppli, WRAP_CONTENT, WRAP_CONTENT) })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        traiter(intent)
    }

    private fun traiter(intent: Intent?) {
        val enScene = conteneur.etatScene.enScene
        lirePartage(intent)?.let { partage ->
            conteneur.partages.deposer(partage)
            if (!enScene) conteneur.navigationDemandee.value = RouteRecues
            return
        }
        lireLienAppairage(intent)?.let { lien ->
            if (!enScene) conteneur.navigationDemandee.value = RouteAppairage(lien)
        }
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean =
        conteneur.recepteurTouches.touche(event) || super.dispatchKeyEvent(event)
}
