package fr.partitions.lecteur.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.etat.LocalPlaceDesMessages
import fr.partitions.lecteur.ui.etat.MessagesPassagers
import fr.partitions.lecteur.ui.navigation.NavigationPartitions
import fr.partitions.lecteur.ui.navigation.RouteBibliotheque
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.theme.FenetreAccordee
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.lecteur.ui.theme.apparenceSombre

/**
 * La racine de l'interface : fournit le Conteneur, applique le thème (profil d'écran, clair ou sombre) et
 * ouvre la navigation (premier lancement, ou bibliothèque).
 */
@Composable
fun RacinePartitions(conteneur: Conteneur) {
    val reglages: ReglagesAppareil? by conteneur.reglages.flux.collectAsStateWithLifecycle(initialValue = null)
    CompositionLocalProvider(LocalConteneur provides conteneur) {
        val r = reglages
        if (r == null) {
            // Le temps de lire les réglages (quelques millisecondes) : le fond de l'écran de lancement, rien d'autre.
            ThemePartitions(sombre = isSystemInDarkTheme()) { Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) }
        } else {
            // Le point de départ est choisi une fois (il ne change pas quand les réglages changent).
            val depart = remember { if (r.premierLancementTermine) RouteBibliotheque else RoutePremierLancement }
            val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
            val sombre = apparenceSombre(r, enScene)
            ThemePartitions(r.profilEcran, sombre) {
                FenetreAccordee(sombre, r)
                val place = remember { mutableStateOf(0.dp) }
                CompositionLocalProvider(LocalPlaceDesMessages provides place) {
                    Box(Modifier.fillMaxSize()) {
                        NavigationPartitions(depart = depart)
                        MessagesPassagers(Modifier.align(Alignment.BottomCenter))
                    }
                }
            }
        }
    }
}
