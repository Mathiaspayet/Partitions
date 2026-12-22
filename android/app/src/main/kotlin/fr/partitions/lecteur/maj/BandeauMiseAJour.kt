package fr.partitions.lecteur.maj

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour

/**
 * « Mise à jour disponible », seulement dans l'écran Bibliothèque, jamais dans le lecteur ni en scène
 * (cahier S6). Rien ne s'affiche tant qu'aucun APK vérifié n'attend sur la tablette.
 */
@Composable
fun BandeauMiseAJour(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val version by conteneur.declencheursSynchro.miseAJour.disponible.collectAsStateWithLifecycle()
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val v = version ?: return
    if (enScene) return
    BandeauInfo(
        texte = stringResource(R.string.maj_bandeau, v.versionNom),
        ton = TonBandeau.INFO,
        action = stringResource(R.string.maj_bandeau_action),
        surAction = { conteneur.navigationDemandee.value = RouteMiseAJour },
        modifier = modifier.testTag("bandeau:maj"),
    )
}
