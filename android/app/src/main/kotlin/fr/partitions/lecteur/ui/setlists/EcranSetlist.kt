package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.SetlistDetaillee
import fr.partitions.lecteur.scene.RepereScene
import fr.partitions.lecteur.ui.bibliotheque.Etiquette
import fr.partitions.lecteur.ui.bibliotheque.Formats
import fr.partitions.lecteur.ui.bibliotheque.ServicesBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.hauteurLigne
import fr.partitions.lecteur.ui.bibliotheque.lignesParPage
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/** Une valeur lue (pour distinguer « pas encore lu » de « lu : rien »). */
private class Lue<T>(val valeur: T)

/** Le résultat de « Tout télécharger maintenant » (affiché sous le bouton, jamais en fenêtre). */
private enum class Demande { LANCEE, IMPOSSIBLE }

/**
 * Une setlist (L10, §12.11) : son état hors ligne (« Prête hors ligne » ou « N problèmes »), chaque
 * morceau avec sa marque (✓, pas de partie pour moi, tacet, fichier pas encore téléchargé, reçue
 * pas encore rangée), « Tout télécharger maintenant », « Jouer la setlist ». Toucher un morceau
 * l'ouvre directement (« aller à », aussi en scène). Modifier et dupliquer sont absents en scène.
 */
@Composable
fun EcranSetlist(route: RouteSetlist, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val lue by remember(route) { conteneur.bibliotheque.setlist(route.setlist).map { Lue(it) } }.collectAsState(initial = null)
    val etat by remember(route) { source.etatSetlist(route.setlist) }.collectAsState(initial = null)
    // null : pas encore lues. La setlist attend ses formations : son sous-titre (« … · Harmonie ») arrive
    // en une fois, jamais complété un instant après (second rafraîchissement sur liseuse, §12.9).
    val formationsLues by remember(source) { source.formations() }.collectAsState(initial = null)
    val formations = formationsLues
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val portee = rememberCoroutineScope()
    val detail = lue?.valeur?.takeIf { formations != null }
    val aujourdHui = remember(source) { source.aujourdHui() }
    val formation = formations?.firstOrNull { it.formation.uuid == detail?.resume?.ensemble }?.formation?.nom
    val etroit = ecranEtroit
    val dupliquer: () -> Unit = {
        portee.launch {
            try {
                EnregistrementSetlist(conteneur).dupliquer(route.setlist)?.let { navigateur.aller(RouteEditionSetlist(it)) }
            } catch (e: Exception) {
                conteneur.gardien.signaler(Signalement("La setlist n'a pas pu être dupliquée (${e.message ?: "erreur inconnue"}). Réessayez."))
            }
        }
    }
    val actionsSetlist: @Composable () -> Unit = {
        BoutonTexte(stringResource(R.string.setlists_modifier), { navigateur.aller(RouteEditionSetlist(route.setlist)) }, Modifier.testTag("modifier"))
        BoutonTexte(stringResource(R.string.setlists_dupliquer), dupliquer, Modifier.testTag("dupliquer"))
    }
    EcranAvecBarre(
        titre = detail?.resume?.titre?.ifBlank { null } ?: stringResource(R.string.setlists_titre_setlist),
        sousTitre = when {
            lue == null || formations == null -> "" // sa ligne est gardée : la barre ne grandit pas ensuite
            detail == null -> null
            else -> listOfNotNull(Formats.quandEtOu(detail.resume.date, detail.resume.heure, detail.resume.lieu, aujourdHui), formation).joinToString(" · ")
        },
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:Setlist"),
        actions = {
            // Écran étroit : sous la barre, pour que le titre de la setlist se lise en entier.
            if (detail != null && !enScene && !etroit) actionsSetlist()
        },
    ) {
        Column(Modifier.fillMaxSize()) {
            // En scène : le repère « Mode scène » et sa sortie (§12.10).
            RepereScene(navigateur)
            TirerPourSynchroniser(Modifier.weight(1f).fillMaxWidth()) {
                when {
                    lue == null || formations == null -> Chargement()
                    detail == null -> EcranVide(
                        titre = stringResource(R.string.setlists_absente_titre),
                        message = stringResource(R.string.setlists_absente_message),
                        action = stringResource(R.string.setlists_retour),
                        surAction = navigateur::retour,
                    )
                    else -> ContenuSetlist(detail, etat, enScene, navigateur, actionsSetlist.takeIf { etroit && !enScene })
                }
            }
        }
    }
}

@Composable
private fun ContenuSetlist(
    detail: SetlistDetaillee,
    etat: EtatSetlistHorsLigne?,
    enScene: Boolean,
    navigateur: Navigateur,
    /** « Modifier », « Dupliquer » : ici sur un écran étroit, sinon dans la barre du haut. */
    actions: (@Composable () -> Unit)?,
) {
    val etroit = ecranEtroit
    val conteneur = LocalConteneur.current
    val uuid = detail.resume.uuid
    var demande by rememberSaveable { mutableStateOf<Demande?>(null) }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val explication: @Composable (Modifier) -> Unit = { m ->
                Text(
                    when {
                        etat == null -> ""
                        etat.elements.isEmpty() -> stringResource(R.string.setlists_vide_elements)
                        etat.prete -> stringResource(R.string.setlists_prete_explication)
                        else -> stringResource(R.string.setlists_problemes_explication)
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = m,
                )
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                EtiquetteEtat(etat)
                if (etroit) Spacer(Modifier.weight(1f)) else explication(Modifier.weight(1f))
                BoutonPrincipal(
                    stringResource(R.string.setlists_jouer),
                    { navigateur.aller(RouteLecture(setlist = uuid, element = etat?.premier?.cle)) },
                    Modifier.testTag("jouer"),
                    actif = etat?.premier != null,
                )
            }
            if (etroit) explication(Modifier.fillMaxWidth())
            if (etat != null && etat.aTelecharger > 0 && !enScene) {
                val message: @Composable (Modifier) -> Unit = { m ->
                    Text(
                        when (demande) {
                            Demande.LANCEE -> stringResource(R.string.setlists_telechargement_lance)
                            Demande.IMPOSSIBLE -> stringResource(R.string.setlists_telechargement_impossible)
                            null -> pluralStringResource(R.plurals.setlists_a_telecharger, etat.aTelecharger, etat.aTelecharger)
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = m.testTag("message-telechargement"),
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    BoutonSecondaire(
                        stringResource(R.string.setlists_tout_telecharger),
                        { demande = if (ServicesBibliotheque.synchro(conteneur).toutTelecharger(uuid)) Demande.LANCEE else Demande.IMPOSSIBLE },
                        Modifier.testTag("tout-telecharger"),
                    )
                    if (!etroit) message(Modifier.weight(1f))
                }
                if (etroit) message(Modifier.fillMaxWidth())
            }
            if (actions != null) Row { actions() }
            if (detail.donnees.notes.isNotBlank()) {
                Text(detail.donnees.notes, style = MaterialTheme.typography.bodyMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
            }
        }
        HorizontalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
        val elements = etat?.elements
        when {
            elements == null -> Chargement()
            elements.isEmpty() -> EcranVide(
                titre = stringResource(R.string.setlists_vide_elements),
                message = stringResource(if (enScene) R.string.setlists_vide_elements_scene else R.string.setlists_vide_elements_message),
            )
            else -> BoxWithConstraints(Modifier.weight(1f)) {
                ListeAdaptee(elements, cle = { it.cle }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp, reserve = 76.dp)) { e ->
                    LigneElement(
                        e,
                        surAller = if (e.type == "oeuvre" || e.type == "fichier") {
                            { navigateur.aller(RouteLecture(setlist = uuid, element = e.cle)) }
                        } else {
                            null
                        },
                        surChoisir = if (e.marque == Marque.PAS_DE_PARTIE && e.oeuvre != null && !enScene) {
                            { navigateur.aller(RouteOeuvre(e.oeuvre, detail.resume.ensemble)) }
                        } else {
                            null
                        },
                    )
                }
            }
        }
    }
}

/** Le texte de la marque d'un morceau (null : la coche ✓ suffit, ou rien à dire). */
@Composable
fun texteMarque(marque: Marque): String? = when (marque) {
    Marque.PRETE, Marque.AUCUNE -> null
    Marque.PAS_DE_PARTIE -> stringResource(R.string.setlists_marque_pas_de_partie)
    Marque.TACET -> stringResource(R.string.setlists_marque_tacet)
    Marque.A_TELECHARGER -> stringResource(R.string.setlists_marque_a_telecharger)
    Marque.RECUE -> stringResource(R.string.setlists_marque_recue)
    Marque.RECUE_AILLEURS -> stringResource(R.string.setlists_marque_recue_ailleurs)
    Marque.SUPPRIMEE -> stringResource(R.string.setlists_marque_supprimee)
}

/** Un élément de la setlist : morceau numéroté avec sa marque, pause ou texte. */
@Composable
fun LigneElement(e: ElementEtat, surAller: (() -> Unit)?, surChoisir: (() -> Unit)?, modifier: Modifier = Modifier) {
    val n = LocalNuancier.current
    when (e.type) {
        "pause" -> Row(
            modifier
                .fillMaxWidth()
                .heightIn(min = if (estEink) 56.dp else 48.dp)
                .padding(horizontal = 16.dp, vertical = 4.dp)
                .background(if (estEink) MaterialTheme.colorScheme.surface else n.accentFond, MaterialTheme.shapes.small)
                .testTag("element:${e.cle}"),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                stringResource(R.string.setlists_pause, e.titre),
                style = MaterialTheme.typography.titleSmall,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        "texte" -> Text(
            e.titre,
            style = MaterialTheme.typography.bodyLarge,
            fontStyle = FontStyle.Italic,
            maxLines = 3,
            overflow = TextOverflow.Ellipsis,
            modifier = modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 24.dp, vertical = 10.dp).testTag("element:${e.cle}"),
        )
        else -> Row(
            modifier
                .fillMaxWidth()
                .heightIn(min = hauteurLigne)
                .then(if (surAller != null) Modifier.clickable(onClick = surAller) else Modifier)
                .padding(start = 12.dp, end = 8.dp, top = 6.dp, bottom = 6.dp)
                .testTag("element:${e.cle}"),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                e.numero?.toString() ?: "",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.End,
                modifier = Modifier.width(28.dp),
            )
            val texte = texteMarque(e.marque)
            // Écran étroit : la marque et « Choisir » passent sous le titre, qui garde toute la largeur.
            val etroit = ecranEtroit
            val marque: @Composable (Modifier) -> Unit = { m ->
                Etiquette(texte.orEmpty(), ok = !e.marque.probleme, modifier = m.testTag("marque:${e.cle}"))
            }
            val choisir: @Composable () -> Unit = {
                BoutonTexte(stringResource(R.string.setlists_choisir_partie), { surChoisir?.invoke() }, Modifier.testTag("choisir:${e.cle}"))
            }
            Column(Modifier.weight(1f)) {
                Text(e.titre, style = MaterialTheme.typography.titleMedium, maxLines = if (etroit) 2 else 1, overflow = TextOverflow.Ellipsis)
                val detail = listOfNotNull(
                    e.libelle.takeIf { it.isNotBlank() },
                    e.note.takeIf { it.isNotBlank() },
                    stringResource(R.string.setlists_enchainer_suivant).takeIf { e.enchainer },
                ).joinToString(" · ")
                if (detail.isNotBlank()) {
                    Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                if (etroit && texte != null) marque(Modifier.padding(top = 4.dp))
                if (etroit && surChoisir != null) choisir()
            }
            if (e.marque == Marque.PRETE) {
                Icon(
                    painterResource(R.drawable.setlists_pret),
                    contentDescription = stringResource(R.string.setlists_marque_prete),
                    tint = if (estEink) MaterialTheme.colorScheme.onSurface else n.succes,
                    modifier = Modifier.testTag("marque:${e.cle}"),
                )
            } else if (texte != null && !etroit) {
                marque(Modifier.padding(end = 8.dp))
            }
            if (surChoisir != null && !etroit) choisir()
        }
    }
}
