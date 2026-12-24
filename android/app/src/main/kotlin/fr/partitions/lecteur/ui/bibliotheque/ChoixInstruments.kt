package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.ui.composants.Feuille
import fr.partitions.lecteur.ui.composants.cadreCommande
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.noyau.perimetre.Familles
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * Les instruments montrés dans une formation : un choix par formation, gardé sur cet appareil seulement
 * (le téléphone et la tablette posée sur le pupitre n'ont pas le même usage). Sans choix : « Mes instruments ».
 */
object ReglageInstruments {
    private fun cle(ensemble: String) = "formation.instruments.$ensemble"

    fun flux(conteneur: Conteneur, ensemble: String): Flow<String> = conteneur.reglages.fluxModule(cle(ensemble), Familles.MES_INSTRUMENTS)

    fun choisir(conteneur: Conteneur, ensemble: String, choix: String) {
        conteneur.portee.launch { conteneur.reglages.ecrireModule(cle(ensemble), choix.takeIf { it != Familles.MES_INSTRUMENTS }) }
    }
}

/** Vignettes (par défaut) ou liste : le même choix pour toutes les formations, gardé sur cet appareil. */
object ReglageAffichage {
    private const val CLE = "formation.affichage"
    private const val LISTE = "liste"
    private const val VIGNETTES = "vignettes"

    fun vignettes(conteneur: Conteneur): Flow<Boolean> = conteneur.reglages.fluxModule(CLE, VIGNETTES).map { it != LISTE }

    fun choisir(conteneur: Conteneur, vignettes: Boolean) {
        conteneur.portee.launch { conteneur.reglages.ecrireModule(CLE, LISTE.takeIf { !vignettes }) }
    }
}

/** Le nom d'un choix : « Mes instruments », « Tous les instruments » ou le nom de la famille. */
@Composable
fun libelleChoix(choix: String): String = when (choix) {
    Familles.MES_INSTRUMENTS -> stringResource(R.string.bibliotheque_mes_instruments)
    Familles.TOUS -> stringResource(R.string.bibliotheque_tous_instruments)
    else -> choix
}

/** Ce qui est montré, en un mot : « Saxophones » plutôt que « Mes instruments » quand je n'en joue qu'une famille. */
@Composable
internal fun libelleCourt(liste: ListeFormation): String = when (liste.choix) {
    Familles.MES_INSTRUMENTS -> liste.miennes.singleOrNull() ?: stringResource(R.string.bibliotheque_mes_instruments)
    Familles.TOUS -> stringResource(R.string.bibliotheque_tous)
    else -> liste.choix
}

/**
 * Le sélecteur d'instruments : ce qui est montré maintenant, et le choix au toucher. L'appelant ne le montre que s'il y a
 * un choix à faire (une formation où chaque morceau n'a qu'une partie n'en a pas).
 */
@Composable
internal fun SelecteurInstruments(liste: ListeFormation, surChoix: (String) -> Unit, modifier: Modifier = Modifier, hauteur: Dp = LocalMinimumInteractiveComponentSize.current, forme: Shape = LocalFormes.current.champ) {
    var ouvert by rememberSaveable { mutableStateOf(false) }
    val schema = MaterialTheme.colorScheme
    val texte = libelleCourt(liste)
    val description = stringResource(R.string.bibliotheque_instruments_montres, texte)
    Box(modifier) {
        Surface(
            onClick = { ouvert = true },
            modifier = Modifier.heightIn(min = hauteur).testTag("instruments").semantics { contentDescription = description },
            shape = forme,
            color = schema.surface,
            contentColor = schema.onSurface,
            border = cadreCommande?.let { BorderStroke(LocalNuancier.current.bordure, it) },
        ) {
            Row(Modifier.heightIn(min = hauteur).padding(start = 15.dp, end = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    texte, style = MaterialTheme.typography.labelLarge.copy(fontSize = 15.sp), fontWeight = Graisses.FORT,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false),
                )
                Icon(painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = null, modifier = Modifier.padding(start = 6.dp).size(18.dp))
            }
        }
        if (ouvert) {
            Feuille({ ouvert = false }, Modifier.testTag("choix-instruments"), largeur = 260.dp) {
                MenuInstruments(liste) {
                    ouvert = false
                    surChoix(it)
                }
            }
        }
    }
}

/**
 * Mes instruments, les familles présentes dans la formation, puis tous. Ma famille, quand je n'en joue qu'une, est déjà
 * le premier choix : elle n'est pas répétée.
 */
@Composable
private fun MenuInstruments(liste: ListeFormation, surChoix: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp).selectableGroup()) {
        if (liste.miennes.isNotEmpty()) {
            Choix(Familles.MES_INSTRUMENTS, liste.miennes.joinToString(", "), liste, surChoix)
            Trait()
        }
        for (famille in liste.familles.filter { liste.miennes != listOf(it) || it == liste.choix }) Choix(famille, null, liste, surChoix)
        Trait()
        Choix(Familles.TOUS, null, liste, surChoix)
    }
}

@Composable
private fun Trait() = HorizontalDivider(Modifier.padding(vertical = 4.dp), thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)

@Composable
private fun Choix(choix: String, detail: String?, liste: ListeFormation, surChoix: (String) -> Unit) {
    val schema = MaterialTheme.colorScheme
    val choisi = choix == liste.choix
    Row(
        Modifier.fillMaxWidth().heightIn(min = hauteurChoix).selectable(choisi, role = Role.RadioButton) { surChoix(choix) }
            .padding(horizontal = 16.dp, vertical = 6.dp).testTag("instruments:$choix"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                libelleChoix(choix), style = MaterialTheme.typography.bodyLarge,
                fontWeight = if (choisi) Graisses.FORT else null, color = if (choisi) schema.primary else schema.onSurface,
            )
            if (detail != null) Text(detail, style = styleDetail(false), color = schema.onSurfaceVariant)
        }
        if (choisi) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = schema.primary, modifier = Modifier.width(22.dp))
    }
}
