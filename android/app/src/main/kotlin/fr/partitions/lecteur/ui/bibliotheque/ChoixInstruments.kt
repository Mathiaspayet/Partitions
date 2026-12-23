package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.noyau.perimetre.Familles
import kotlinx.coroutines.flow.Flow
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

/** Le nom d'un choix : « Mes instruments », « Tous les instruments » ou le nom de la famille. */
@Composable
fun libelleChoix(choix: String): String = when (choix) {
    Familles.MES_INSTRUMENTS -> stringResource(R.string.bibliotheque_mes_instruments)
    Familles.TOUS -> stringResource(R.string.bibliotheque_tous_instruments)
    else -> choix
}

/** Le petit sélecteur : ce qui est montré maintenant ; le toucher ouvre [PanneauInstruments] dessous. */
@Composable
fun BoutonInstruments(choix: String, ouvert: Boolean, surClic: () -> Unit, modifier: Modifier = Modifier) {
    val etat = stringResource(if (ouvert) R.string.bibliotheque_choix_ouvert else R.string.bibliotheque_choix_ferme)
    OutlinedButton(
        onClick = surClic,
        modifier = modifier.heightIn(min = 48.dp).testTag("instruments").semantics { stateDescription = etat },
        contentPadding = PaddingValues(start = 14.dp, end = 8.dp, top = 10.dp, bottom = 10.dp),
        shape = MaterialTheme.shapes.small,
        border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.primary),
    ) {
        Text(libelleChoix(choix), style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
        // Le chevron « › » tourné : vers le bas quand le choix est replié.
        Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, modifier = Modifier.padding(start = 4.dp).rotate(if (ouvert) -90f else 90f))
    }
}

/**
 * Les choix du sélecteur, dans la page (ni fenêtre ni animation : lisible aussi sur liseuse). Mes instruments,
 * les familles présentes dans la formation, puis tous. Ma famille, quand je n'en joue qu'une, est déjà le
 * premier choix : elle n'est pas répétée.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PanneauInstruments(liste: ListeFormation, surChoix: (String) -> Unit, modifier: Modifier = Modifier) {
    val choix = listOfNotNull(Familles.MES_INSTRUMENTS.takeIf { liste.miennes.isNotEmpty() }) +
        liste.familles.filter { liste.miennes != listOf(it) || it == liste.choix } + Familles.TOUS
    Column(modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).testTag("choix-instruments"), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(stringResource(R.string.bibliotheque_instruments_explication), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (c in choix) {
                val texte = if (c == Familles.MES_INSTRUMENTS) stringResource(R.string.bibliotheque_mes_instruments_detail, liste.miennes.joinToString(", ")) else libelleChoix(c)
                Pastille(texte, choisie = c == liste.choix, surClic = { surChoix(c) }, modifier = Modifier.testTag("instruments:$c"))
            }
        }
    }
}

/** Un choix : plein quand c'est celui d'aujourd'hui. */
@Composable
private fun Pastille(texte: String, choisie: Boolean, surClic: () -> Unit, modifier: Modifier = Modifier) {
    val schema = MaterialTheme.colorScheme
    Surface(
        shape = MaterialTheme.shapes.small,
        color = if (choisie) schema.primary else schema.surface,
        contentColor = if (choisie) schema.onPrimary else schema.primary,
        border = BorderStroke(LocalNuancier.current.bordure, if (choisie) schema.primary else schema.outline),
        modifier = modifier.widthIn(min = 56.dp).selectable(selected = choisie, role = Role.RadioButton, onClick = surClic),
    ) {
        Text(texte, style = MaterialTheme.typography.labelLarge, modifier = Modifier.heightIn(min = 48.dp).padding(horizontal = 14.dp, vertical = 13.dp))
    }
}
