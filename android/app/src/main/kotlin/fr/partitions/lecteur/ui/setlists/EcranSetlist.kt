package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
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
import fr.partitions.lecteur.ui.bibliotheque.Formats
import fr.partitions.lecteur.ui.bibliotheque.ServicesBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.hauteurLigne
import fr.partitions.lecteur.ui.bibliotheque.lignesParPage
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeEnCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.filetDepuis
import fr.partitions.lecteur.ui.composants.jourPresent
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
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
    val aujourdHui = jourPresent()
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
        BoutonSecondaire(stringResource(R.string.setlists_modifier), { navigateur.aller(RouteEditionSetlist(route.setlist)) }, Modifier.testTag("modifier"))
        BoutonSecondaire(stringResource(R.string.setlists_dupliquer), dupliquer, Modifier.testTag("dupliquer"))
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
            if (detail != null && !enScene && !etroit) {
                Row(Modifier.padding(end = margeCartes - 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) { actionsSetlist() }
            }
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
        Column(Modifier.fillMaxWidth().padding(horizontal = margeCartes, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.weight(1f)) { if (etat?.elements?.isEmpty() != true) EtatSetlist(etat) }
                BoutonPrincipal(
                    stringResource(R.string.setlists_jouer),
                    { navigateur.aller(RouteLecture(setlist = uuid, element = etat?.premier?.cle)) },
                    Modifier.testTag("jouer"),
                    actif = etat?.premier != null,
                )
            }
            if (etat != null && etat.aTelecharger > 0 && !enScene) {
                Carte {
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
                    val telecharger: @Composable () -> Unit = {
                        BoutonSecondaire(
                            stringResource(R.string.setlists_tout_telecharger),
                            { demande = if (ServicesBibliotheque.synchro(conteneur).toutTelecharger(uuid)) Demande.LANCEE else Demande.IMPOSSIBLE },
                            Modifier.testTag("tout-telecharger"),
                        )
                    }
                    if (etroit) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            message(Modifier)
                            telecharger()
                        }
                    } else {
                        Row(Modifier.padding(start = 18.dp, end = 12.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                            message(Modifier.weight(1f))
                            telecharger()
                        }
                    }
                }
            }
            if (actions != null) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { actions() }
            if (detail.donnees.notes.isNotBlank()) {
                Text(detail.donnees.notes, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3, overflow = TextOverflow.Ellipsis)
            }
        }
        val elements = etat?.elements
        when {
            elements == null -> Chargement()
            elements.isEmpty() -> EcranVide(
                titre = stringResource(R.string.setlists_vide_elements),
                message = stringResource(if (enScene) R.string.setlists_vide_elements_scene else R.string.setlists_vide_elements_message),
            )
            else -> BoxWithConstraints(Modifier.weight(1f)) {
                ListeEnCartes(elements, cle = { it.cle }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp, reserve = 76.dp), horsCarte = { it.type == "pause" }) { e ->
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

/** La place du numéro d'un morceau, et l'aplomb des titres. */
private val NUMERO = 24.dp
private val TITRE = 58.dp

/** Un élément de la setlist : un morceau numéroté avec sa marque ou un texte dans la carte, une pause entre deux cartes. */
@Composable
fun LigneElement(e: ElementEtat, surAller: (() -> Unit)?, surChoisir: (() -> Unit)?, modifier: Modifier = Modifier) {
    val schema = MaterialTheme.colorScheme
    val ici = modifier.testTag("element:${e.cle}")
    when (e.type) {
        "pause" -> Text(
            stringResource(R.string.setlists_pause, e.titre), style = MaterialTheme.typography.titleSmall, color = schema.onSurfaceVariant, textAlign = TextAlign.Center,
            modifier = ici.fillMaxWidth().padding(horizontal = margeCartes, vertical = 14.dp),
        )
        "texte" -> Text(
            e.titre, style = MaterialTheme.typography.bodyLarge, fontStyle = FontStyle.Italic, maxLines = 3, overflow = TextOverflow.Ellipsis,
            modifier = ici.filetDepuis(TITRE).fillMaxWidth().padding(start = TITRE, end = 16.dp, top = 14.dp, bottom = 14.dp),
        )
        else -> {
            val texte = texteMarque(e.marque)
            val marque: @Composable () -> Unit = {
                Text(texte.orEmpty(), style = MaterialTheme.typography.bodyMedium, fontWeight = Graisses.FORT, color = if (e.marque.probleme) LocalNuancier.current.attention else schema.onSurfaceVariant, modifier = Modifier.testTag("marque:${e.cle}"))
            }
            val choisir: @Composable () -> Unit = {
                BoutonTexte(stringResource(R.string.setlists_choisir_partie), { surChoisir?.invoke() }, Modifier.testTag("choisir:${e.cle}"))
            }
            // Écran étroit : la marque et « Choisir » passent sous le titre, qui garde toute la largeur.
            val etroit = ecranEtroit
            Rangee(
                e.titre, ici,
                valeur = listOfNotNull(e.libelle.ifBlank { null }, e.note.ifBlank { null }, stringResource(R.string.setlists_enchainer_suivant).takeIf { e.enchainer }).joinToString(" · ").ifEmpty { null },
                lignes = 2,
                debut = {
                    Text(e.numero?.toString().orEmpty(), style = MaterialTheme.typography.titleMedium, color = schema.onSurfaceVariant, textAlign = TextAlign.Center, softWrap = false, modifier = Modifier.width(NUMERO))
                },
                largeurDebut = NUMERO,
                dessous = if (!etroit || (texte == null && surChoisir == null)) null else {
                    {
                        if (texte != null) marque()
                        if (surChoisir != null) choisir()
                    }
                },
                fin = {
                    if (e.marque == Marque.PRETE) {
                        Icon(painterResource(R.drawable.accueil_coche), contentDescription = stringResource(R.string.setlists_marque_prete), tint = schema.primary, modifier = Modifier.size(20.dp).testTag("marque:${e.cle}"))
                    } else if (!etroit) {
                        if (texte != null) marque()
                        if (surChoisir != null) choisir()
                    }
                },
                surClic = surAller,
            )
        }
    }
}
