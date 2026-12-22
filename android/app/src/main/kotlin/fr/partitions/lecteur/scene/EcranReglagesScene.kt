package fr.partitions.lecteur.scene

import android.content.ActivityNotFoundException
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.tournepage.CarteReglages
import fr.partitions.lecteur.tournepage.LigneInterrupteur
import fr.partitions.lecteur.tournepage.NoteReglage
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.navigation.Navigateur
import kotlinx.coroutines.launch

/**
 * Réglages du mode scène (§12.10) : « Ne pas déranger » (et son accès), épinglage de l'écran,
 * « en scène, pédale seulement ».
 *
 * Composables publics, que les écrans « Réglages » et « Premier lancement » peuvent placer :
 * [SectionNePasDeranger], [SectionEpinglage], [SectionPedaleEnScene].
 */
@Composable
fun EcranReglagesScene(navigateur: Navigateur) {
    val titre = stringResource(R.string.scene_titre_reglages)
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Column(Modifier.widthIn(max = 760.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text(stringResource(R.string.scene_reglages_intro), style = MaterialTheme.typography.bodyLarge)
                SectionNePasDeranger()
                SectionPedaleEnScene()
                SectionEpinglage()
            }
        }
    }
}

/**
 * « Ne pas déranger » : l'option, et l'accès d'Android (demandé ICI ou au premier lancement, jamais à
 * l'entrée en scène). Le bouton ouvre la page d'Android ; l'état est relu au retour dans l'appli.
 */
@Composable
fun SectionNePasDeranger(modifier: Modifier = Modifier, nePasDeranger: NePasDeranger? = null) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val acces = nePasDeranger ?: remember(contexte) { NePasDerangerAndroid(contexte) }
    var accorde by remember { mutableStateOf(acces.accesAccorde()) }
    var indisponible by remember { mutableStateOf(false) }
    // Au retour de la page d'Android, l'accès a peut-être changé.
    LifecycleResumeEffect(acces) {
        accorde = acces.accesAccorde()
        onPauseOrDispose { }
    }
    CarteReglages(stringResource(R.string.scene_npd_titre), modifier.testTag("section-npd"), explication = stringResource(R.string.scene_npd_explication)) {
        LigneInterrupteur(
            titre = stringResource(R.string.scene_npd_reglage),
            coche = reglages.nePasDerangerEnScene,
            surChange = { v -> conteneur.portee.launch { conteneur.reglages.modifier { it.copy(nePasDerangerEnScene = v) } } },
            tag = "reglage-npd",
        )
        if (accorde) {
            NoteReglage(stringResource(R.string.scene_npd_accorde), Modifier.testTag("npd-accorde"))
        } else {
            NoteReglage(stringResource(R.string.scene_npd_refuse), important = reglages.nePasDerangerEnScene, modifier = Modifier.testTag("npd-refuse"))
            if (indisponible) {
                NoteReglage(stringResource(R.string.scene_npd_indisponible))
            } else {
                BoutonSecondaire(
                    stringResource(R.string.scene_npd_autoriser),
                    {
                        // Une page d'Android s'ouvre : jamais en scène (ce bouton n'y est de toute façon pas).
                        if (conteneur.gardien.peutInterrompre()) {
                            try {
                                contexte.startActivity(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                            } catch (e: ActivityNotFoundException) {
                                indisponible = true
                                conteneur.journal("attention", "Page « Ne pas déranger » d'Android introuvable sur cet appareil.")
                            }
                        }
                    },
                    Modifier.testTag("npd-autoriser"),
                )
                NoteReglage(stringResource(R.string.scene_npd_comment))
            }
        }
    }
}

/**
 * « En scène, pédale seulement » : les zones tactiles ne tournent plus les pages sur scène, sauf tant
 * que la pédale apprise est déconnectée (le toucher reprend le relais).
 */
@Composable
fun SectionPedaleEnScene(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    CarteReglages(stringResource(R.string.scene_pedale_titre), modifier) {
        LigneInterrupteur(
            titre = stringResource(R.string.tournepage_zones_scene),
            coche = reglages.pedaleSeulementEnScene,
            surChange = { v -> conteneur.portee.launch { conteneur.reglages.modifier { it.copy(pedaleSeulementEnScene = v) } } },
            explication = stringResource(R.string.tournepage_zones_scene_explication),
            tag = "scene-pedale-seulement",
        )
    }
}

/** Épinglage de l'écran en scène (option, désactivée par défaut). */
@Composable
fun SectionEpinglage(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    CarteReglages(stringResource(R.string.scene_epinglage_titre), modifier) {
        LigneInterrupteur(
            titre = stringResource(R.string.scene_epinglage_reglage),
            coche = reglages.epinglageEnScene,
            surChange = { v -> conteneur.portee.launch { conteneur.reglages.modifier { it.copy(epinglageEnScene = v) } } },
            explication = stringResource(R.string.scene_epinglage_explication),
            tag = "reglage-epinglage",
        )
    }
}
