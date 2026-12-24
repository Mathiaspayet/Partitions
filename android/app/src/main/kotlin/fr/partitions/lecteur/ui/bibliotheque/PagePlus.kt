package fr.partitions.lecteur.ui.bibliotheque

import android.content.res.Resources
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.reglages.PageRubriques
import fr.partitions.lecteur.ui.reglages.Rubrique
import fr.partitions.lecteur.ui.reglages.ValeurRubrique
import fr.partitions.noyau.synchro.IssueSynchro
import java.time.Instant
import java.time.ZoneId

/**
 * Ce qu'on dit de la synchronisation sous son nom, dans « Plus ». Les cas et leur ordre
 * sont ceux du bandeau ([fr.partitions.lecteur.ui.etat.MessagesEtat.principal]). Jamais « À jour » si la dernière
 * synchronisation réussie n'est pas d'aujourd'hui : l'appli ne sait pas ce qui a changé sur le NAS depuis. Un souci
 * prend toute la ligne : la date de la dernière réussie est dans la page « Synchronisation ».
 */
fun resumeSynchro(res: Resources, s: SituationSynchro?, nasInjoignable: Boolean, enScene: Boolean, maintenant: Instant, zone: ZoneId = ZoneId.systemDefault()): ValeurRubrique {
    // Pas encore lue : en scène seulement, où la page n'attend pas la base pour les bandeaux.
    if (enScene || s == null) return ValeurRubrique(res.getString(R.string.accueil_synchro_scene))
    val e = s.etat
    val derniere = Formats.instant(e.derniereSynchro)
    val quand = derniere?.let { Formats.moment(it, maintenant, zone) }
    fun attention(texte: String) = ValeurRubrique(texte, attention = true)
    val dejaDuJour = derniere != null && derniere.atZone(zone).toLocalDate() == maintenant.atZone(zone).toLocalDate()
    return when {
        e.utilisateur == null -> ValeurRubrique(res.getString(R.string.bibliotheque_pas_reliee))
        e.jetonRefuse || !s.jetonPresent -> attention(res.getString(R.string.accueil_synchro_relier))
        e.majRequise -> attention(res.getString(R.string.accueil_synchro_maj))
        (s.placeManquante ?: 0) > 0 -> attention(res.getString(R.string.accueil_synchro_place))
        s.rejetsNonVus > 0 -> attention(res.getQuantityString(R.plurals.accueil_synchro_refusees, s.rejetsNonVus, s.rejetsNonVus))
        s.annotationsAnciennes > 0 -> attention(res.getQuantityString(R.plurals.accueil_synchro_annotations, s.annotationsAnciennes, s.annotationsAnciennes))
        e.gardeFou -> attention(res.getString(R.string.accueil_synchro_question))
        quand == null -> ValeurRubrique(res.getString(R.string.accueil_synchro_jamais))
        nasInjoignable -> ValeurRubrique(res.getString(R.string.accueil_synchro_nas))
        s.dernier?.attenteWifi != null -> ValeurRubrique(res.getString(R.string.accueil_synchro_wifi))
        dejaDuJour && (s.dernier == null || s.dernier.issue == IssueSynchro.TERMINEE) -> ValeurRubrique(res.getString(R.string.accueil_synchro_a_jour, Formats.heure(derniere.atZone(zone).toLocalTime().toString())))
        else -> ValeurRubrique(res.getString(R.string.accueil_synchro_ancienne, quand))
    }
}

/**
 * « Plus » : tout ce qu'on règle, en cartes ([PageRubriques]), chaque ligne avec sa valeur actuelle. Celles que les réglages ne
 * connaissent pas viennent d'ici : l'état de la synchronisation, et les partitions reçues s'il y en a.
 */
@Composable
fun PagePlus(synchro: ValeurRubrique, nbRecues: Int, navigateur: Navigateur, modifier: Modifier = Modifier) {
    val aRanger = if (nbRecues > 0) ValeurRubrique(pluralStringResource(R.plurals.accueil_recues_a_ranger, nbRecues, nbRecues)) else null
    PageRubriques(
        navigateur, modifier.testTag("page-plus"),
        valeurs = listOfNotNull(Rubrique.SYNCHRONISATION to synchro, aRanger?.let { Rubrique.RECUES to it }).toMap(),
    )
}
