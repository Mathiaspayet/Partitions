package fr.partitions.lecteur.ui.reglages

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RoutePedale
import kotlinx.coroutines.launch

/*
 * PROVISOIRE (module imports-réglages) : la rubrique « Tourne-page » des réglages. Le module
 * `tournepage` n'exposait pas encore de composables publics pour ces réglages ; ceux-ci écrivent
 * directement les champs de ReglagesAppareil (pedale.volume, zones, gesteTete, tourneMinute,
 * vitesseMinutePourcent). Le module `tournepage` peut les remplacer par les siens, en gardant
 * `ContenuTournePage(navigateur)` comme point d'entrée.
 */

/** Résumé de la rubrique Tourne-page. */
fun resumeTournePage(r: ReglagesAppareil): String {
    val touches = r.pedale.affectations.size
    val pedale = when (touches) {
        0 -> "pédale pas encore apprise"
        1 -> "pédale : 1 touche apprise"
        else -> "pédale : $touches touches apprises"
    }
    val zones = if (r.zones.actives) "zones tactiles" else "sans zones tactiles"
    return "${pedale.replaceFirstChar { it.uppercase() }} · $zones"
}

@Composable
fun ContenuTournePage(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val r by conteneur.reglagesActuels.collectAsState()
    val portee = rememberCoroutineScope()
    fun modifier(t: (ReglagesAppareil) -> ReglagesAppareil) {
        portee.launch { conteneur.reglages.modifier(t) }
    }
    val cameraFrontale = remember(contexte) { contexte.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_FRONT) }
    // T4 a besoin de la caméra : l'autorisation est demandée ici, en touchant le réglage (jamais en scène).
    val autorisation = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { accordee ->
        if (accordee) modifier { it.copy(gesteTete = true) }
    }

    val blocs = buildList {
        add(
            Bloc("pedale") {
                Column {
                    EnTeteBloc("Pédale", "Une pédale Bluetooth tourne les pages sans lâcher l'instrument. Apprenez-lui vos touches une fois pour toutes.")
                    TexteBloc(resumeTournePage(r).substringBefore(" ·"))
                    BoutonSecondaire("Apprendre la pédale", { navigateur.aller(RoutePedale) }, Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
                    LigneInterrupteur(
                        "Boutons de volume",
                        "Volume bas : page suivante ; volume haut : page précédente.",
                        r.pedale.volume,
                    ) { v -> modifier { it.copy(pedale = it.pedale.copy(volume = v)) } }
                }
            },
        )
        add(
            Bloc("zones") {
                Column {
                    EnTeteBloc("Zones tactiles", "Toucher le bord droit de la page tourne en avant, le bord gauche en arrière.")
                    LigneInterrupteur("Tourner en touchant les bords", null, r.zones.actives) { v -> modifier { it.copy(zones = it.zones.copy(actives = v)) } }
                    Compteur(
                        titre = "Largeur de chaque zone",
                        detail = "En pourcentage de la largeur de l'écran.",
                        valeur = r.zones.largeurPourcent,
                        texte = { "$it %" },
                        min = 10,
                        max = 50,
                        pas = 5,
                        actif = r.zones.actives,
                    ) { v -> modifier { it.copy(zones = it.zones.copy(largeurPourcent = v)) } }
                    LigneInterrupteur("Tourner aussi d'un glissement du doigt", null, r.zones.balayage, actif = r.zones.actives) { v ->
                        modifier { it.copy(zones = it.zones.copy(balayage = v)) }
                    }
                }
            },
        )
        add(
            Bloc("options") {
                Column {
                    EnTeteBloc("Options")
                    if (cameraFrontale) {
                        LigneInterrupteur(
                            "Gestes de la tête",
                            "Tournez nettement la tête à droite ou à gauche. La caméra de face reste sur la tablette : aucune image n'est enregistrée.",
                            r.gesteTete,
                        ) { v ->
                            val accordee = ContextCompat.checkSelfPermission(contexte, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
                            if (v && !accordee && conteneur.gardien.peutInterrompre()) {
                                autorisation.launch(Manifest.permission.CAMERA)
                            } else {
                                modifier { it.copy(gesteTete = v && accordee) }
                            }
                        }
                    }
                    LigneInterrupteur(
                        "Tourne-page minuté",
                        "Après un « filage » en répétition, l'appli tourne seule au même rythme. La pédale et le toucher restent prioritaires.",
                        r.tourneMinute,
                    ) { v -> modifier { it.copy(tourneMinute = v) } }
                    Compteur(
                        titre = "Vitesse du minuté",
                        detail = "100 % : le rythme du filage.",
                        valeur = r.vitesseMinutePourcent,
                        texte = { "$it %" },
                        min = 50,
                        max = 200,
                        pas = 10,
                        actif = r.tourneMinute,
                    ) { v -> modifier { it.copy(vitesseMinutePourcent = v) } }
                }
            },
        )
    }
    Blocs(blocs, modifier, parPageEink = 1)
}
