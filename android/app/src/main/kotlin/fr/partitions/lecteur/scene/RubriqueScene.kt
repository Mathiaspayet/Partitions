package fr.partitions.lecteur.scene

import android.content.ActivityNotFoundException
import android.content.Intent
import android.provider.Settings
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import kotlinx.coroutines.launch

/**
 * La rubrique « Mode scène » (§12.10). L'accès d'Android à « Ne pas déranger » se demande ICI ou au premier lancement, jamais à
 * l'entrée en scène ; il est relu au retour de la page d'Android. `nePasDeranger` : remplacé dans les tests.
 */
@Composable
fun ContenuScene(modifier: Modifier = Modifier, nePasDeranger: NePasDeranger? = null) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val acces = nePasDeranger ?: remember(contexte) { NePasDerangerAndroid(contexte) }
    var accorde by remember { mutableStateOf(acces.accesAccorde()) }
    var indisponible by remember { mutableStateOf(false) }
    LifecycleResumeEffect(acces) {
        accorde = acces.accesAccorde()
        onPauseOrDispose { }
    }
    fun ecrire(t: (ReglagesAppareil) -> ReglagesAppareil) {
        conteneur.portee.launch { conteneur.reglages.modifier(t) }
    }
    PageCartes(modifier) {
        CartePage {
            RangeeInterrupteur(stringResource(R.string.scene_npd_reglage), reglages.nePasDerangerEnScene, Modifier.testTag("reglage-npd"), icone = R.drawable.ic_lune) { v ->
                ecrire { it.copy(nePasDerangerEnScene = v) }
            }
            if (!accorde && reglages.nePasDerangerEnScene) {
                Rangee(
                    stringResource(R.string.scene_npd_autoriser), Modifier.testTag("npd-autoriser"), icone = R.drawable.ic_info, attention = true,
                    valeur = stringResource(if (indisponible) R.string.scene_npd_indisponible else R.string.scene_npd_comment),
                    surClic = {
                        // Une page d'Android s'ouvre : jamais en scène (cette rangée n'y est de toute façon pas).
                        if (conteneur.gardien.peutInterrompre()) {
                            try {
                                contexte.startActivity(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                            } catch (e: ActivityNotFoundException) {
                                indisponible = true
                                conteneur.journal("attention", "Page « Ne pas déranger » d'Android introuvable sur cet appareil.")
                            }
                        }
                    }.takeUnless { indisponible },
                )
            }
            RangeeInterrupteur(
                stringResource(R.string.scene_pedale_reglage), reglages.pedaleSeulementEnScene, Modifier.testTag("scene-pedale-seulement"),
                icone = R.drawable.ic_pedale, valeur = stringResource(R.string.scene_pedale_explication),
            ) { v -> ecrire { it.copy(pedaleSeulementEnScene = v) } }
            RangeeInterrupteur(
                stringResource(R.string.scene_epinglage_reglage), reglages.epinglageEnScene, Modifier.testTag("reglage-epinglage"),
                icone = R.drawable.ic_epingle, valeur = stringResource(R.string.scene_epinglage_explication),
            ) { v -> ecrire { it.copy(epinglageEnScene = v) } }
        }
    }
}
