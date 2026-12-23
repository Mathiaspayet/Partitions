package fr.partitions.lecteur.ui.bibliotheque

import android.content.res.Resources
import androidx.annotation.DrawableRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.synchro.IssueSynchro
import java.time.Instant
import java.time.ZoneId

/**
 * L'état de la synchronisation en une ligne. `attention` : la personne a quelque chose à faire. `derniere` : quand
 * tout ne va pas bien, la dernière synchronisation réussie (« aujourd'hui à 17 h 30 »).
 */
data class ResumeSynchro(val texte: String, val attention: Boolean = false, val derniere: String? = null)

/**
 * Ce qu'on dit de la synchronisation sous son nom, dans « Plus » et dans la colonne de gauche. Les cas et leur ordre
 * sont ceux du bandeau ([fr.partitions.lecteur.ui.etat.MessagesEtat.principal]). Jamais « À jour » si la dernière
 * synchronisation réussie n'est pas d'aujourd'hui : l'appli ne sait pas ce qui a changé sur le NAS depuis.
 */
fun resumeSynchro(res: Resources, s: SituationSynchro?, nasInjoignable: Boolean, enScene: Boolean, maintenant: Instant, zone: ZoneId = ZoneId.systemDefault()): ResumeSynchro {
    // Pas encore lue : en scène seulement, où la page n'attend pas la base pour les bandeaux.
    if (enScene || s == null) return ResumeSynchro(res.getString(R.string.accueil_synchro_scene))
    val e = s.etat
    val derniere = Formats.instant(e.derniereSynchro)
    val quand = derniere?.let { Formats.moment(it, maintenant, zone) }
    fun attention(texte: String) = ResumeSynchro(texte, attention = true, derniere = quand)
    fun info(texte: String) = ResumeSynchro(texte, derniere = quand)
    val dejaDuJour = derniere != null && derniere.atZone(zone).toLocalDate() == maintenant.atZone(zone).toLocalDate()
    return when {
        e.utilisateur == null -> ResumeSynchro(res.getString(R.string.bibliotheque_pas_reliee))
        e.jetonRefuse || !s.jetonPresent -> attention(res.getString(R.string.accueil_synchro_relier))
        e.majRequise -> attention(res.getString(R.string.accueil_synchro_maj))
        (s.placeManquante ?: 0) > 0 -> attention(res.getString(R.string.accueil_synchro_place))
        s.rejetsNonVus > 0 -> attention(res.getQuantityString(R.plurals.accueil_synchro_refusees, s.rejetsNonVus, s.rejetsNonVus))
        s.annotationsAnciennes > 0 -> attention(res.getQuantityString(R.plurals.accueil_synchro_annotations, s.annotationsAnciennes, s.annotationsAnciennes))
        e.gardeFou -> attention(res.getString(R.string.accueil_synchro_question))
        quand == null -> ResumeSynchro(res.getString(R.string.accueil_synchro_jamais))
        nasInjoignable -> info(res.getString(R.string.accueil_synchro_nas))
        s.dernier?.attenteWifi != null -> info(res.getString(R.string.accueil_synchro_wifi))
        dejaDuJour && (s.dernier == null || s.dernier.issue == IssueSynchro.TERMINEE) -> ResumeSynchro(res.getString(R.string.accueil_synchro_a_jour, quand))
        else -> ResumeSynchro(res.getString(R.string.accueil_synchro_ancienne, quand))
    }
}

/** L'état de la synchronisation, en couleur d'attention s'il y a quelque chose à faire. */
@Composable
internal fun TexteSynchro(resume: ResumeSynchro, style: TextStyle, modifier: Modifier = Modifier) {
    Text(
        resume.texte,
        style = style,
        color = if (resume.attention) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
        fontWeight = if (resume.attention) FontWeight.SemiBold else style.fontWeight,
        modifier = modifier.testTag("etat-synchro"),
    )
}

/**
 * « Plus » (barre du bas) : ce qu'on ouvre rarement. La synchronisation et son état, les partitions reçues, les
 * réglages, l'aide. Sur un grand écran, ces lignes sont en bas de la colonne de gauche.
 */
@Composable
fun PagePlus(synchro: ResumeSynchro, nbRecues: Int, liens: LiensAppli, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxSize().then(defilementVertical()).padding(vertical = 4.dp).testTag("page-plus")) {
        val detail = MaterialTheme.typography.bodyMedium
        LignePlus(R.drawable.accueil_synchro, stringResource(R.string.bibliotheque_lien_synchro), liens.synchro) {
            TexteSynchro(synchro, detail)
            synchro.derniere?.let { DetailPlus(stringResource(R.string.accueil_synchro_derniere, it), detail) }
        }
        LignePlus(R.drawable.accueil_recues, stringResource(R.string.accueil_plus_recues), liens.recues) {
            val texte = if (nbRecues == 0) stringResource(R.string.accueil_plus_recues_aucune) else pluralStringResource(R.plurals.bibliotheque_recues_attente, nbRecues, nbRecues)
            DetailPlus(texte, detail)
        }
        LignePlus(R.drawable.accueil_reglages, stringResource(R.string.bibliotheque_lien_reglages), liens.reglages) {
            DetailPlus(stringResource(R.string.accueil_plus_reglages_detail), detail)
        }
        LignePlus(R.drawable.accueil_aide, stringResource(R.string.bibliotheque_lien_aide), liens.aide) {
            DetailPlus(stringResource(R.string.accueil_plus_aide_detail), detail)
        }
    }
}

@Composable
private fun DetailPlus(texte: String, style: TextStyle) {
    Text(texte, style = style, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun LignePlus(@DrawableRes icone: Int, titre: String, surClic: () -> Unit, detail: @Composable () -> Unit) {
    val schema = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = surClic).heightIn(min = 72.dp).padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Icon(painterResource(icone), contentDescription = null, tint = if (estEink) schema.onSurface else schema.primary)
        Column(Modifier.weight(1f)) {
            Text(titre, style = MaterialTheme.typography.titleMedium)
            detail()
        }
        Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = schema.onSurfaceVariant, modifier = Modifier.size(20.dp))
    }
    HorizontalDivider(Modifier.padding(start = 56.dp), color = LocalNuancier.current.ligne)
}
