package fr.partitions.lecteur.ui.setlists

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.ui.bibliotheque.FormationAccueil
import fr.partitions.lecteur.ui.bibliotheque.Recherche
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.bibliotheque.hauteurLigne
import fr.partitions.lecteur.ui.bibliotheque.lignesParPage
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.ChampRecherche
import fr.partitions.lecteur.ui.composants.ChoixSegments
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeEnCartes
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.Tranche
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist

// =================================================================================================
// Le formulaire « Informations » : titre, formation, type, date, heure, lieu, notes
// =================================================================================================

/** Le texte tapé dans les champs date et heure (gardé tel quel tant qu'il n'est pas compris). */
data class SaisiesTexte(val date: String, val heure: String) {
    companion object {
        fun depuis(d: DonneesSetlist) = SaisiesTexte(EditionSetlist.texteDate(d.date), d.heure ?: "")
    }
}

@Composable
fun FormulaireSetlist(
    brouillon: DonneesSetlist,
    saisies: SaisiesTexte,
    dateInvalide: Boolean,
    heureInvalide: Boolean,
    formations: List<FormationAccueil>,
    surChangement: (DonneesSetlist) -> Unit,
    surSaisies: (SaisiesTexte) -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(modifier.fillMaxWidth().then(defilementVertical()).padding(horizontal = margeCartes, vertical = 8.dp).testTag("formulaire")) {
        Carte {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Champs(brouillon, saisies, dateInvalide, heureInvalide, formations, surChangement, surSaisies)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Champs(
    brouillon: DonneesSetlist,
    saisies: SaisiesTexte,
    dateInvalide: Boolean,
    heureInvalide: Boolean,
    formations: List<FormationAccueil>,
    surChangement: (DonneesSetlist) -> Unit,
    surSaisies: (SaisiesTexte) -> Unit,
) {
    OutlinedTextField(
        value = brouillon.titre,
        onValueChange = { surChangement(brouillon.copy(titre = it.take(EditionSetlist.MAX_TITRE))) },
        label = { Text(stringResource(R.string.setlists_champ_titre)) },
        supportingText = if (brouillon.titre.isBlank()) {
            { Text(stringResource(R.string.setlists_titre_obligatoire)) }
        } else {
            null
        },
        singleLine = true,
        modifier = Modifier.fillMaxWidth().testTag("champ-titre"),
    )
    Text(stringResource(R.string.setlists_champ_formation), style = MaterialTheme.typography.titleSmall)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Choix(stringResource(R.string.setlists_aucune_formation), brouillon.ensemble == null) { surChangement(brouillon.copy(ensemble = null)) }
        for (f in formations) {
            Choix(f.formation.nom, brouillon.ensemble == f.formation.uuid) { surChangement(brouillon.copy(ensemble = f.formation.uuid)) }
        }
    }
    Text(stringResource(R.string.setlists_champ_type), style = MaterialTheme.typography.titleSmall)
    ChoixSegments(EditionSetlist.TYPES.map { Option(it, texteType(it)) }, brouillon.type) { surChangement(brouillon.copy(type = it)) }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedTextField(
            value = saisies.date,
            onValueChange = { surSaisies(saisies.copy(date = it.take(20))) },
            label = { Text(stringResource(R.string.setlists_champ_date)) },
            placeholder = { Text(stringResource(R.string.setlists_exemple_date)) },
            isError = dateInvalide,
            supportingText = if (dateInvalide) ({ Text(stringResource(R.string.setlists_date_invalide)) }) else null,
            singleLine = true,
            modifier = Modifier.weight(1f).testTag("champ-date"),
        )
        OutlinedTextField(
            value = saisies.heure,
            onValueChange = { surSaisies(saisies.copy(heure = it.take(10))) },
            label = { Text(stringResource(R.string.setlists_champ_heure)) },
            placeholder = { Text(stringResource(R.string.setlists_exemple_heure)) },
            isError = heureInvalide,
            supportingText = if (heureInvalide) ({ Text(stringResource(R.string.setlists_heure_invalide)) }) else null,
            singleLine = true,
            modifier = Modifier.weight(1f).testTag("champ-heure"),
        )
    }
    OutlinedTextField(
        value = brouillon.lieu,
        onValueChange = { surChangement(brouillon.copy(lieu = it.take(EditionSetlist.MAX_LIEU))) },
        label = { Text(stringResource(R.string.setlists_champ_lieu)) },
        singleLine = true,
        modifier = Modifier.fillMaxWidth().testTag("champ-lieu"),
    )
    OutlinedTextField(
        value = brouillon.notes,
        onValueChange = { surChangement(brouillon.copy(notes = it.take(EditionSetlist.MAX_NOTES))) },
        label = { Text(stringResource(R.string.setlists_champ_notes)) },
        minLines = 3,
        maxLines = 6,
        modifier = Modifier.fillMaxWidth().testTag("champ-notes"),
    )
}

@Composable
private fun Choix(texte: String, choisi: Boolean, surClic: () -> Unit) {
    if (estEink) {
        // Liseuse : le choix fait est en noir plein, les autres simplement encadrés (lisible sans couleur).
        if (choisi) BoutonPrincipal(texte, surClic) else BoutonSecondaire(texte, surClic)
        return
    }
    FilterChip(
        selected = choisi,
        onClick = surClic,
        label = { Text(texte, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        modifier = Modifier.heightIn(min = 40.dp),
        colors = FilterChipDefaults.filterChipColors(selectedContainerColor = MaterialTheme.colorScheme.primaryContainer, selectedLabelColor = MaterialTheme.colorScheme.onPrimaryContainer),
    )
}

@Composable
fun texteType(type: String): String = stringResource(
    when (type) {
        "concert" -> R.string.setlists_type_concert
        "repetition" -> R.string.setlists_type_repetition
        else -> R.string.setlists_type_autre
    },
)

// =================================================================================================
// La liste des éléments, modifiable : sélection (point d'insertion), glisser, ▲▼, enchaîner, retirer
// =================================================================================================

/** Ce qu'on affiche d'un élément dans l'éditeur. */
data class ElementAffiche(val element: ElementSetlist, val titre: String, val detail: String, val numero: Int?)

/** Les éléments du brouillon, prêts à afficher (titres des œuvres lus dans la bibliothèque locale). */
@Composable
fun elementsAffiches(brouillon: DonneesSetlist, titres: Map<String, String>): List<ElementAffiche> {
    val pause = stringResource(R.string.setlists_pause_seule)
    val supprimee = stringResource(R.string.setlists_marque_supprimee)
    val recue = stringResource(R.string.setlists_partition_recue)
    var numero = 0
    return brouillon.elements.map { e ->
        when (e.type) {
            "pause" -> ElementAffiche(e, e.texte?.takeIf { it.isNotBlank() }?.let { "$pause : $it" } ?: pause, "", null)
            "texte" -> ElementAffiche(e, e.texte.orEmpty(), "", null)
            "fichier" -> ElementAffiche(e, e.titre?.takeIf { it.isNotBlank() } ?: recue, recue, ++numero)
            else -> ElementAffiche(e, e.oeuvre?.let { titres[it] } ?: supprimee, e.note.orEmpty(), ++numero)
        }
    }
}

/** Les actions sur un élément de la liste. */
class ActionsElements(
    val selectionner: (String) -> Unit,
    /**
     * Déplace l'élément `cle` d'un cran (`sens` = -1 vers le haut, +1 vers le bas), d'après le brouillon
     * le plus récent ; répond false s'il est déjà en tête ou en fin de liste.
     */
    val deplacer: (cle: String, sens: Int) -> Boolean,
    val enchainer: (String, Boolean) -> Unit,
    val modifier: (String) -> Unit,
    val retirer: (String) -> Unit,
) {
    // « val _ = » : en tête ou en fin de liste, le bouton ne fait simplement rien.
    fun monter(cle: String) {
        val _ = deplacer(cle, -1)
    }

    fun descendre(cle: String) {
        val _ = deplacer(cle, 1)
    }
}

@Composable
fun ListeElementsEdition(
    elements: List<ElementAffiche>,
    selection: String?,
    actions: ActionsElements,
    modifier: Modifier = Modifier,
) {
    if (elements.isEmpty()) {
        EcranVide(stringResource(R.string.setlists_vide_elements), stringResource(R.string.setlists_vide_elements_edition), modifier)
        return
    }
    if (estEink) {
        // Liseuse : pas de glisser (illisible) ; des boutons ▲ ▼, liste par pages.
        BoxWithConstraints(modifier.fillMaxSize()) {
            // Écran étroit : la ligne choisie s'agrandit de ses choix.
            val place = if (ecranEtroit) maxHeight - 52.dp else maxHeight
            ListeEnCartes(elements, cle = { it.element.cle }, parPage = lignesParPage(place, 84.dp)) { a ->
                val index = elements.indexOf(a)
                LigneEdition(a, a.element.cle == selection, actions, index, elements.size, poignee = null)
            }
        }
    } else {
        ListeGlissable(elements, selection, actions, modifier)
    }
}

/** Tablette classique : on réordonne en faisant glisser la poignée ≡ d'un élément. */
@Composable
private fun ListeGlissable(elements: List<ElementAffiche>, selection: String?, actions: ActionsElements, modifier: Modifier) {
    var glisse by remember { mutableStateOf<String?>(null) }
    var decalage by remember { mutableFloatStateOf(0f) }
    LazyColumn(modifier.fillMaxSize().testTag("elements"), contentPadding = PaddingValues(start = margeCartes, end = margeCartes, top = 4.dp, bottom = 16.dp)) {
        itemsIndexed(elements, key = { _, a -> a.element.cle }) { index, a ->
            val cle = a.element.cle
            var hauteur by remember { mutableIntStateOf(1) }
            val poignee = Modifier.pointerInput(cle) {
                detectDragGestures(
                    onDragStart = { glisse = cle; decalage = 0f },
                    onDragEnd = { glisse = null; decalage = 0f },
                    onDragCancel = { glisse = null; decalage = 0f },
                ) { changement, quantite ->
                    changement.consume()
                    decalage += quantite.y
                    // Plusieurs mouvements du doigt peuvent arriver avant que la liste soit redessinée :
                    // on déplace donc d'après la clé (le brouillon le plus récent), jamais d'après une
                    // position lue à l'écran, sinon deux crans rapides s'annuleraient.
                    val seuil = hauteur * 0.6f
                    if (decalage > seuil) {
                        if (actions.deplacer(cle, 1)) decalage -= hauteur else decalage = seuil
                    } else if (decalage < -seuil) {
                        if (actions.deplacer(cle, -1)) decalage += hauteur else decalage = -seuil
                    }
                }
            }
            Tranche(
                Modifier
                    .onSizeChanged { hauteur = it.height.coerceAtLeast(1) }
                    .zIndex(if (glisse == cle) 1f else 0f)
                    .graphicsLayer { translationY = if (glisse == cle) decalage else 0f },
                haut = index == 0, bas = index == elements.lastIndex,
            ) {
                LigneEdition(a, cle == selection, actions, index, elements.size, poignee = poignee, souleve = glisse == cle)
            }
        }
    }
}

/**
 * Une ligne de l'éditeur. `poignee` : la poignée à glisser (tablette classique), null en e-ink (▲ ▼). La toucher la choisit :
 * ce qu'on ajoute ira après elle. Sur un écran étroit, la place va au titre : au repos, la ligne ne garde que la croix ;
 * choisie, elle montre dessous « Enchaîner » et sa note.
 */
@Composable
private fun LigneEdition(
    a: ElementAffiche,
    choisie: Boolean,
    actions: ActionsElements,
    index: Int,
    total: Int,
    poignee: Modifier?,
    souleve: Boolean = false,
) {
    val n = LocalNuancier.current
    val e = a.element
    val forme = MaterialTheme.shapes.small
    val etroit = ecranEtroit
    val morceau = e.type == "oeuvre"
    val detail = listOfNotNull(
        a.detail.ifBlank { null },
        // La case, visible à côté ou dessous, le dit déjà.
        if (etroit && !choisie && e.enchainer == true) stringResource(R.string.setlists_enchainer_suivant) else null,
    ).joinToString(" · ")
    Column(
        Modifier
            .fillMaxWidth()
            .then(
                when {
                    souleve -> Modifier.background(MaterialTheme.colorScheme.surfaceVariant)
                    !choisie -> Modifier
                    estEink -> Modifier.border(n.bordure * 2, MaterialTheme.colorScheme.onSurface, forme)
                    else -> Modifier.background(MaterialTheme.colorScheme.primaryContainer)
                },
            )
            .semantics { selected = choisie }
            .clickable(onClickLabel = stringResource(if (etroit) R.string.setlists_choisir_ligne else R.string.setlists_inserer_apres)) { actions.selectionner(e.cle) }
            .padding(horizontal = 4.dp)
            .testTag("edition:${e.cle}"),
    ) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = if (estEink) 76.dp else 64.dp).padding(vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(if (etroit) 0.dp else 4.dp),
        ) {
            if (poignee != null) Poignee(a, actions, index, total, poignee) else Fleches(a, actions, index, total)
            Text(
                a.numero?.toString() ?: "",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.width(NUMERO),
            )
            Column(Modifier.weight(1f).padding(vertical = 6.dp)) {
                Text(
                    a.titre.ifBlank { " " },
                    style = if (e.type == "texte") MaterialTheme.typography.bodyLarge else MaterialTheme.typography.titleMedium,
                    fontStyle = if (e.type == "texte") FontStyle.Italic else FontStyle.Normal,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (detail.isNotEmpty()) {
                    Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = if (LocalDensity.current.fontScale > 1.15f) 2 else 1, overflow = TextOverflow.Ellipsis)
                }
            }
            if (!etroit) {
                if (morceau) Enchainer(e, actions)
                if (e.type != "fichier") {
                    IconButton(onClick = { actions.modifier(e.cle) }, modifier = Modifier.testTag("modifier:${e.cle}")) {
                        Icon(painterResource(R.drawable.setlists_modifier), contentDescription = descriptionModifier(a))
                    }
                }
            }
            IconButton(onClick = { actions.retirer(e.cle) }, modifier = Modifier.testTag("retirer:${e.cle}")) {
                Icon(painterResource(R.drawable.setlists_retirer), contentDescription = stringResource(R.string.setlists_retirer, a.titre))
            }
        }
        // Une partition reçue n'a ni note ni enchaînement. Soulevée, la ligne garde sa hauteur au repos : elle passe entre les autres.
        if (etroit && choisie && !souleve && e.type != "fichier") {
            FlowRow(Modifier.padding(start = NUMERO + if (poignee != null) 48.dp else 96.dp, bottom = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (morceau) Enchainer(e, actions)
                val description = descriptionModifier(a)
                Row(
                    Modifier.clip(LocalFormes.current.bouton).clickable(role = Role.Button) { actions.modifier(e.cle) }.semantics { contentDescription = description }
                        .heightIn(min = LocalMinimumInteractiveComponentSize.current).padding(end = 12.dp).testTag("modifier:${e.cle}"),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Icon(painterResource(R.drawable.setlists_modifier), contentDescription = null, modifier = Modifier.size(20.dp))
                    Text(stringResource(if (morceau) R.string.setlists_note else R.string.setlists_modifier), style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
    }
}

private val NUMERO = 28.dp

@Composable
private fun descriptionModifier(a: ElementAffiche): String =
    stringResource(if (a.element.type == "oeuvre") R.string.setlists_modifier_note else R.string.setlists_modifier_texte, a.titre)

/** Glisser ne se fait pas au lecteur d'écran : il propose « Monter » et « Descendre » sur la poignée. */
@Composable
private fun Poignee(a: ElementAffiche, actions: ActionsElements, index: Int, total: Int, glisser: Modifier) {
    val cle = a.element.cle
    val monter = stringResource(R.string.setlists_monter, a.titre)
    val descendre = stringResource(R.string.setlists_descendre, a.titre)
    Icon(
        painterResource(R.drawable.setlists_glisser),
        contentDescription = stringResource(R.string.setlists_glisser, a.titre),
        modifier = glisser.size(48.dp).padding(12.dp).testTag("poignee:$cle").semantics {
            customActions = listOfNotNull(
                CustomAccessibilityAction(monter) { actions.deplacer(cle, -1) }.takeIf { index > 0 },
                CustomAccessibilityAction(descendre) { actions.deplacer(cle, 1) }.takeIf { index < total - 1 },
            )
        },
        tint = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

@Composable
private fun Fleches(a: ElementAffiche, actions: ActionsElements, index: Int, total: Int) {
    val cle = a.element.cle
    IconButton(onClick = { actions.monter(cle) }, enabled = index > 0, modifier = Modifier.testTag("monter:$cle")) {
        Icon(painterResource(R.drawable.setlists_monter), contentDescription = stringResource(R.string.setlists_monter, a.titre))
    }
    IconButton(onClick = { actions.descendre(cle) }, enabled = index < total - 1, modifier = Modifier.testTag("descendre:$cle")) {
        Icon(painterResource(R.drawable.setlists_descendre), contentDescription = stringResource(R.string.setlists_descendre, a.titre))
    }
}

@Composable
private fun Enchainer(e: ElementSetlist, actions: ActionsElements) {
    // La case toute seule garde autour d'elle la place d'un doigt : elle serait en retrait du titre.
    Row(
        Modifier.toggleable(e.enchainer == true, role = Role.Checkbox) { actions.enchainer(e.cle, it) }
            .heightIn(min = LocalMinimumInteractiveComponentSize.current).padding(end = 8.dp).testTag("enchainer:${e.cle}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Checkbox(checked = e.enchainer == true, onCheckedChange = null)
        Text(stringResource(R.string.setlists_enchainer), style = MaterialTheme.typography.bodyMedium)
    }
}

// =================================================================================================
// Les panneaux d'ajout et de modification (à la place d'une fenêtre surgissante)
// =================================================================================================

/** L'en-tête d'un panneau : titre et bouton « Terminé ». */
@Composable
fun EnTetePanneau(titre: String, fermer: String, surFermer: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = margeCartes, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(titre, style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
        BoutonSecondaire(fermer, surFermer, Modifier.testTag("fermer-panneau"))
    }
}

/**
 * Ajouter des morceaux : recherche locale dans le répertoire de la formation de la setlist (ou
 * toute la bibliothèque) ; chaque toucher ajoute le morceau, à la suite du précédent.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PanneauAjoutMorceau(
    oeuvres: List<OeuvreResume>,
    ensemble: String?,
    nomFormation: String?,
    dejaLa: Set<String>,
    dernierAjout: String?,
    surAjout: (OeuvreResume) -> Unit,
    surFermer: () -> Unit,
) {
    var texte by rememberSaveable { mutableStateOf("") }
    var toutes by rememberSaveable { mutableStateOf(ensemble == null) }
    val candidates = remember(oeuvres, ensemble, toutes) { if (toutes || ensemble == null) oeuvres else oeuvres.filter { ensemble in it.formations } }
    val resultats = remember(candidates, texte) {
        Recherche.filtrer(candidates, texte, titre = { it.titre }, autres = { listOf(it.compositeur, it.arrangeur) })
    }
    Column(Modifier.fillMaxSize().testTag("panneau-morceau")) {
        EnTetePanneau(stringResource(R.string.setlists_ajouter_morceau), stringResource(R.string.setlists_termine), surFermer)
        ChampRecherche(texte, { texte = it }, Modifier.padding(horizontal = margeCartes, vertical = 8.dp))
        if (ensemble != null && nomFormation != null) {
            FlowRow(Modifier.padding(horizontal = margeCartes), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Choix(stringResource(R.string.setlists_repertoire_de, nomFormation), !toutes) { toutes = false }
                Choix(stringResource(R.string.setlists_toute_bibliotheque), toutes) { toutes = true }
            }
        }
        Text(
            dernierAjout?.let { stringResource(R.string.setlists_ajoute, it) } ?: stringResource(R.string.setlists_ajout_explication),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = margeCartes, vertical = 6.dp).testTag("message-ajout"),
        )
        if (resultats.isEmpty()) {
            EcranVide(
                titre = if (texte.isBlank()) stringResource(R.string.setlists_aucune_oeuvre) else stringResource(R.string.bibliotheque_recherche_rien, texte.trim()),
                message = stringResource(R.string.bibliotheque_recherche_rien_message),
            )
            return@Column
        }
        BoxWithConstraints(Modifier.weight(1f)) {
            ListeEnCartes(resultats, cle = { it.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { o ->
                Rangee(
                    titre = o.titre,
                    valeur = listOfNotNull(
                        o.compositeur.takeIf { it.isNotBlank() },
                        stringResource(R.string.setlists_deja_dans_setlist).takeIf { o.uuid in dejaLa },
                    ).joinToString(" · ").ifEmpty { null },
                    surClic = { surAjout(o) },
                    modifier = Modifier.testTag("ajouter:${o.uuid}"),
                    fin = { BoutonTexte(stringResource(R.string.setlists_ajouter), { surAjout(o) }) },
                )
            }
        }
    }
}

/** Ajouter une partition reçue (pas encore rangée) : elle se lit tout de suite dans la setlist. */
@Composable
fun PanneauAjoutRecue(recues: List<EnvoiImport>, dernierAjout: String?, surAjout: (EnvoiImport) -> Unit, surFermer: () -> Unit) {
    Column(Modifier.fillMaxSize().testTag("panneau-recue")) {
        EnTetePanneau(stringResource(R.string.setlists_ajouter_recue), stringResource(R.string.setlists_termine), surFermer)
        Text(
            dernierAjout?.let { stringResource(R.string.setlists_ajoute, it) } ?: stringResource(R.string.setlists_recue_explication),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = margeCartes, vertical = 6.dp),
        )
        if (recues.isEmpty()) {
            EcranVide(stringResource(R.string.bibliotheque_recues_vide_titre), stringResource(R.string.bibliotheque_recues_vide_message))
            return@Column
        }
        BoxWithConstraints(Modifier.weight(1f)) {
            ListeEnCartes(recues, cle = { it.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { r ->
                Rangee(
                    titre = titreRecue(r),
                    valeur = pluralStringResource(R.plurals.oeuvre_pages, r.nbPages, r.nbPages).takeIf { r.nbPages > 0 },
                    surClic = { surAjout(r) },
                    modifier = Modifier.testTag("ajouter-recue:${r.uuid}"),
                    fin = { BoutonTexte(stringResource(R.string.setlists_ajouter), { surAjout(r) }) },
                )
            }
        }
    }
}

/** Le titre d'une partition reçue : son nom de fichier sans l'extension. */
fun titreRecue(r: EnvoiImport): String = r.nom.substringBeforeLast('.').ifBlank { r.nom }.take(EditionSetlist.MAX_TITRE)

/**
 * Écrire un texte : la note d'un morceau, le texte d'une pause ou d'un texte (`nouveau` : un texte
 * à ajouter). Valider ou annuler, sans fenêtre surgissante.
 */
@Composable
fun PanneauTexte(
    titre: String,
    etiquette: String,
    initial: String,
    maximum: Int,
    obligatoire: Boolean,
    surValider: (String) -> Unit,
    surAnnuler: () -> Unit,
) {
    var texte by rememberSaveable { mutableStateOf(initial) }
    Column(Modifier.fillMaxSize().padding(horizontal = margeCartes, vertical = 8.dp).testTag("panneau-texte")) {
        Carte {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(titre, style = MaterialTheme.typography.titleLarge)
                OutlinedTextField(
                    value = texte,
                    onValueChange = { texte = it.take(maximum) },
                    label = { Text(etiquette) },
                    supportingText = { Text(stringResource(R.string.setlists_caracteres, texte.length, maximum)) },
                    minLines = 2,
                    maxLines = 6,
                    modifier = Modifier.fillMaxWidth().testTag("champ-texte"),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    BoutonPrincipal(stringResource(R.string.setlists_valider), { surValider(texte.trim()) }, Modifier.testTag("valider-texte"), actif = !obligatoire || texte.isNotBlank())
                    BoutonSecondaire(stringResource(R.string.setlists_annuler), surAnnuler)
                }
            }
        }
    }
}
