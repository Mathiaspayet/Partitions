package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.tournepage.AssistantPedale
import fr.partitions.lecteur.tournepage.EssaiPedale
import fr.partitions.lecteur.tournepage.SectionAntiRebond
import fr.partitions.lecteur.tournepage.SectionGesteTete
import fr.partitions.lecteur.tournepage.SectionPedale
import fr.partitions.lecteur.tournepage.SectionTourneMinute
import fr.partitions.lecteur.tournepage.SectionVolume
import fr.partitions.lecteur.tournepage.SectionZonesTactiles
import fr.partitions.lecteur.ui.navigation.Navigateur

/*
 * La rubrique « Tourne-page » des réglages : les sections du module `tournepage` (pédale et son
 * assistant pas à pas, boutons de volume, zones tactiles, geste de la tête, tourne-page minuté),
 * placées l'une sous l'autre (une par page sur liseuse). Les mêmes sections forment l'écran
 * « Pédale et tourne-page » (RoutePedale), ouvert aussi depuis le premier lancement.
 */

/** Résumé de la rubrique Tourne-page (dans la liste des rubriques). */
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
fun ContenuTournePage(@Suppress("UNUSED_PARAMETER") navigateur: Navigateur, modifier: Modifier = Modifier) {
    // L'assistant pas à pas s'ouvre à la place de la section « Pédale », dans la rubrique même.
    var assistant by rememberSaveable { mutableStateOf(false) }
    val marge = Modifier.padding(horizontal = 24.dp, vertical = 8.dp)
    val blocs = buildList {
        add(
            Bloc("pedale") {
                if (assistant) {
                    AssistantPedale(surTermine = { assistant = false }, surPasser = { assistant = false }, modifier = marge)
                } else {
                    SectionPedale(marge, surPasAPas = { assistant = true }, complete = false)
                }
            },
        )
        // Une carte par bloc : sur liseuse, chaque page tient à l'écran sans défilement.
        add(Bloc("anti-rebond") { SectionAntiRebond(marge) })
        add(Bloc("essai") { EssaiPedale(marge) })
        add(Bloc("volume") { SectionVolume(marge) })
        add(Bloc("zones") { SectionZonesTactiles(marge) })
        add(Bloc("tete") { SectionGesteTete(marge) })
        add(Bloc("minute") { SectionTourneMinute(marge) })
    }
    Blocs(blocs, modifier, parPageEink = 1)
}
