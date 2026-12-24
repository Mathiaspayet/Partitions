package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import java.time.Instant
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/**
 * Ajoute ou retire un favori par l'API d'écriture locale (hors ligne ; la synchro l'enverra).
 * En cas d'échec (tablette pas encore appairée…), un message discret, jamais en scène.
 */
fun basculerFavori(conteneur: Conteneur, portee: CoroutineScope, oeuvre: String, favori: Boolean) {
    portee.launch {
        try {
            conteneur.ecritures.definirFavori(oeuvre, favori)
        } catch (e: Exception) {
            conteneur.gardien.signaler(Signalement("Favori non enregistré : ${e.message ?: "erreur inconnue"} Réessayez plus tard."))
        }
    }
}

/**
 * La partie dont on montre la miniature : ma partie, sinon la première partie de l'œuvre présente
 * sur la tablette, sinon la première tout court.
 */
fun partieVitrine(oeuvre: OeuvreResume, parParOeuvre: Map<String?, List<PartieResume>>, parties: Map<String, PartieResume>): PartieResume? {
    (oeuvre.maPartie as? MaPartie.Partie)?.let { m -> parties[m.uuid]?.let { return it } }
    val liste = parParOeuvre[oeuvre.uuid].orEmpty().sortedBy { it.ordre }
    return liste.firstOrNull { it.presente } ?: liste.firstOrNull()
}

/** Deux colonnes de morceaux sur un grand écran, comme dans une formation. */
@Composable
internal fun colonnesMorceaux(largeur: Dp): Int = if (largeur >= LARGEUR_DEUX_COLONNES * LocalDensity.current.fontScale) 2 else 1

/**
 * Une liste d'œuvres (répertoire d'une formation, favoris, toutes, résultats de recherche) :
 * défilement sur tablette classique, pages avec boutons sur liseuse. `ensemble` : la formation d'où
 * l'on vient (« ma partie » de cette formation), null ailleurs.
 */
@Composable
fun ListeOeuvres(
    oeuvres: List<OeuvreResume>,
    parties: Map<String, PartieResume>,
    ensemble: String?,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
    vide: @Composable () -> Unit = {},
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val parOeuvre = remember(parties) { parties.values.groupBy { it.oeuvre } }
    if (oeuvres.isEmpty()) {
        vide()
        return
    }
    BoxWithConstraints(modifier) {
        val parPage = lignesParPage(maxHeight, hauteurFixe(2) + LocalNuancier.current.bordure)
        ListeAdaptee(oeuvres, cle = { it.uuid }, parPage = parPage, separateurs = estEink, colonnes = colonnesMorceaux(maxWidth)) { o ->
            LigneOeuvre(
                oeuvre = o,
                partie = partieVitrine(o, parOeuvre, parties),
                surOuvrir = { ouvrirOeuvre(navigateur, o, ensemble) },
                surFiche = { navigateur.aller(RouteOeuvre(o.uuid, ensemble)) },
                surFavori = { basculerFavori(conteneur, portee, o.uuid, !o.favori) },
                surNouvelleSetlist = { navigateur.aller(RouteEditionSetlist(oeuvre = o.uuid, ensemble = ensemble)) },
                nbParties = parOeuvre[o.uuid].orEmpty().size,
            )
        }
    }
}

/** Ce qu'on dit d'une partition reçue : quand elle est arrivée, et où en est son rangement sur le NAS. */
@Composable
fun detailRecue(recue: EnvoiImport, maintenant: Instant): String {
    val quand = Formats.instant(recue.creeLe)?.let { stringResource(R.string.bibliotheque_recue_le, Formats.moment(it, maintenant)) }
    val etat = when (recue.etat) {
        EtatsEnvoi.A_ENVOYER -> stringResource(R.string.bibliotheque_recue_a_envoyer)
        EtatsEnvoi.ENVOYEE -> stringResource(R.string.bibliotheque_recue_envoyee)
        else -> recue.message?.takeIf { it.isNotBlank() } ?: stringResource(R.string.bibliotheque_recue_a_revoir)
    }
    return listOfNotNull(quand, etat).joinToString(" · ")
}

/** Une partition reçue (pas encore rangée) : la toucher l'ouvre dans le lecteur, hors ligne. */
@Composable
fun LigneRecue(recue: EnvoiImport, maintenant: Instant, navigateur: Navigateur, modifier: Modifier = Modifier) {
    val mesures = mesuresLigneRubrique()
    Row(
        modifier.fillMaxWidth().heightIn(min = hauteurLigne).clickable { navigateur.aller(RouteLecture(recue = recue.uuid)) }
            .padding(horizontal = mesures.marge, vertical = 4.dp).testTag("recue:${recue.uuid}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(mesures.ecart),
    ) {
        // Pas encore d'image de sa première page : la boîte des reçues, sur une page aussi large que celles des morceaux.
        Box(Modifier.size(mesures.vignette).feuille(LocalFormes.current.page), contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.accueil_recues), contentDescription = null, tint = LocalNuancier.current.notes, modifier = Modifier.size(22.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(recue.nom.substringBeforeLast('.').ifBlank { recue.nom }, style = styleTitre(mesures.grand), maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(detailRecue(recue, maintenant), style = styleDetail(mesures.grand), color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** Une partie ouverte récemment : la même ligne, avec la partie et quand. */
@Composable
fun LigneRecente(recente: Recente, maintenant: Instant, navigateur: Navigateur, modifier: Modifier = Modifier) {
    val partie = recente.partie
    val absente = !partie.presente
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = Graisses.FORT)
    val suite = listOfNotNull(
        if (absente) stringResource(R.string.bibliotheque_a_copier) else null,
        stringResource(R.string.bibliotheque_ouverte, Formats.moment(recente.derniere, maintenant)),
    ).joinToString(" · ")
    val fiche = { navigateur.aller(RouteOeuvre(partie.oeuvre ?: "", null)) }
    LignePartition(
        titre = recente.titreOeuvre,
        detail = buildAnnotatedString {
            withStyle(fort) { append(partie.libelle) }
            append(aere(" · $suite"))
        },
        mesures = mesuresLigneRubrique(),
        sha256 = partie.sha256,
        absente = absente,
        surOuvrir = { if (absente) fiche() else navigateur.aller(RouteLecture(partie = partie.uuid)) },
        feuille = { fermer -> FeuilleRecente(recente, fiche, { navigateur.aller(RouteEditionSetlist(oeuvre = recente.partie.oeuvre)) }, fermer) },
        modifier = modifier,
        etiquette = "recente:${partie.uuid}",
    )
}

/** La feuille d'une partie ouverte récemment : le favori et le nombre de parties se lisent quand on l'ouvre. */
@Composable
private fun FeuilleRecente(recente: Recente, surFiche: () -> Unit, surNouvelleSetlist: () -> Unit, surFermer: () -> Unit) {
    val conteneur = LocalConteneur.current
    val oeuvre = recente.partie.oeuvre.orEmpty()
    val lue by remember(oeuvre) { conteneur.bibliotheque.ficheOeuvre(oeuvre) }.collectAsState(initial = null)
    val resume = lue?.resume
    FeuilleMorceau(
        MorceauDeFeuille(oeuvre, recente.titreOeuvre, resume?.compositeur.orEmpty(), recente.partie.sha256, resume?.favori == true, nbParties = lue?.parties?.size ?: 0),
        // Pas `rememberCoroutineScope` : la feuille se ferme avant que l'écriture soit finie.
        ActionsMorceau(surPartie = {}, surFiche = surFiche, surFavori = resume?.let { r -> { basculerFavori(conteneur, conteneur.portee, oeuvre, !r.favori) } }, surNouvelleSetlist = surNouvelleSetlist),
        surFermer,
    )
}

/** « 3 résultats pour « jesus » » (au-dessus des résultats). */
@Composable
fun LigneCompte(texte: String, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth().padding(horizontal = margeCartes, vertical = 4.dp)) {
        Text(texte, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
