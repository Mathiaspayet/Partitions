package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.ListeFormation
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/** En dessous de cette largeur (à taille de texte normale), le haut de la page prend deux rangs. */
private val LARGEUR_GRANDE = 600.dp

/** Avec le sélecteur d'instruments en plus, un seul rang ne tient qu'à partir d'ici. */
private val LARGEUR_UN_RANG = 840.dp

/**
 * Le haut de la page d'une formation (§12.9) : quelle formation, combien de morceaux ; un vrai champ de recherche ; le
 * sélecteur d'instruments seulement s'il y a un choix à faire ; liste ou vignettes. Il reste en place quand la liste
 * défile : chercher est toujours à portée.
 */
@Composable
internal fun HautFormation(
    formation: FormationAccueil,
    largeur: Dp,
    echelle: Float,
    filtre: String,
    surFiltre: (String) -> Unit,
    instruments: ListeFormation?,
    surInstruments: (String) -> Unit,
    vignettes: Boolean,
    surAffichage: (Boolean) -> Unit,
    surChangerFormation: (() -> Unit)?,
    retour: (() -> Unit)?,
) {
    val grand = largeur >= LARGEUR_GRANDE
    val unRang = grand && largeur >= (if (instruments == null) LARGEUR_GRANDE else LARGEUR_UN_RANG) * echelle
    val selecteur: @Composable () -> Unit = {
        if (instruments != null) SelecteurInstruments(instruments, surInstruments, Modifier.widthIn(max = if (grand) 240.dp else largeur * 0.45f))
    }
    val marge = if (grand && !estEink) 24.dp else 12.dp
    Column(Modifier.fillMaxWidth()) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = if (unRang) 72.dp else 54.dp).padding(start = if (retour != null) 0.dp else marge, top = if (unRang) 0.dp else 4.dp, end = if (grand) marge else 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (retour != null) {
                IconButton(onClick = retour, modifier = Modifier.padding(start = 4.dp)) {
                    Icon(painterResource(R.drawable.ic_retour), contentDescription = stringResource(R.string.bibliotheque_retour))
                }
            }
            Identite(formation, grand, surChangerFormation, Modifier.weight(1f))
            if (unRang) {
                ChampFormation(filtre, surFiltre, Modifier.width((largeur * 0.32f).coerceIn(230.dp, 350.dp)), grand)
                selecteur()
            }
            if (grand) BasculeAffichage(vignettes, surAffichage) else BoutonAffichage(vignettes, surAffichage)
        }
        if (!unRang) {
            Row(
                Modifier.fillMaxWidth().padding(start = marge, end = marge, top = 2.dp, bottom = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ChampFormation(filtre, surFiltre, Modifier.weight(1f), grand)
                selecteur()
            }
        }
        if (grand) HorizontalDivider(thickness = LocalNuancier.current.bordure, color = if (estEink) MaterialTheme.colorScheme.outline else LocalNuancier.current.ligne)
    }
}

/** Le carré de la formation, son nom et le nombre de morceaux ; le tout se touche pour en changer, si l'appelant le permet. */
@Composable
private fun Identite(formation: FormationAccueil, grand: Boolean, surChanger: (() -> Unit)?, modifier: Modifier) {
    val changer = stringResource(R.string.bibliotheque_changer_formation)
    Row(
        modifier
            .then(if (surChanger == null) Modifier else Modifier.clip(LocalFormes.current.bouton).clickable(onClickLabel = changer, role = Role.Button, onClick = surChanger).testTag("changer-formation"))
            .heightIn(min = 50.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // Sur une tablette, la colonne de gauche montre déjà les formations et leurs couleurs.
        if (!grand || surChanger != null) CarreFormation(formation.formation, 40.dp)
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    formation.formation.nom,
                    style = MaterialTheme.typography.titleLarge.copy(fontSize = if (grand) 22.sp else 19.sp, lineHeight = if (grand) 27.sp else 23.sp),
                    fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false).semantics { heading() },
                )
                if (surChanger != null) Icon(painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(17.dp))
            }
            Text(
                compteFormation(formation, avecPupitre = grand), style = styleDetail(false), color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("compte"),
            )
        }
    }
}

/** « Saxophone baryton · 38 morceaux · 4 archivés » : 38, ce que je joue ; les archivés sont comptés à part. */
@Composable
internal fun compteFormation(formation: FormationAccueil, avecPupitre: Boolean): String = listOfNotNull(
    formation.mesPupitres.takeIf { avecPupitre && it.isNotEmpty() }?.joinToString(", ") { it.libelle },
    nombreMorceaux(formation.nbEnCours),
    formation.nbArchives.takeIf { it > 0 }?.let { pluralStringResource(R.plurals.bibliotheque_nb_archives, it, it) },
).joinToString(" · ")

/** Un vrai champ, où l'on écrit tout de suite : la liste se filtre dès la première lettre, sans changer d'écran. */
@Composable
private fun ChampFormation(texte: String, surChangement: (String) -> Unit, modifier: Modifier, grand: Boolean) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.champ
    val focus = LocalFocusManager.current
    val style = MaterialTheme.typography.bodyLarge.copy(fontSize = 16.sp, lineHeight = 21.sp, letterSpacing = 0.sp, color = schema.onSurface)
    val indications = listOfNotNull(
        if (grand) stringResource(R.string.bibliotheque_chercher_titre) else null,
        stringResource(R.string.bibliotheque_chercher_morceau),
        stringResource(R.string.bibliotheque_chercher),
    )
    BasicTextField(
        value = texte,
        onValueChange = surChangement,
        modifier = modifier.testTag("recherche").semantics { contentDescription = indications.first() },
        textStyle = style,
        singleLine = true,
        cursorBrush = SolidColor(schema.primary),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { focus.clearFocus() }),
    ) { saisie ->
        Row(
            Modifier.heightIn(min = 48.dp).background(schema.surface, forme).border(n.bordure, n.bordChamp, forme).padding(start = 13.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(11.dp),
        ) {
            Icon(painterResource(R.drawable.ic_recherche), contentDescription = null, tint = schema.primary, modifier = Modifier.size(21.dp))
            BoxWithConstraints(Modifier.weight(1f)) {
                if (texte.isEmpty()) {
                    // La plus complète qui tient entière : à côté du sélecteur, « Chercher » vaut mieux que « Chercher un mo… ».
                    val place = constraints.maxWidth
                    val mesureur = rememberTextMeasurer()
                    val indication = remember(indications, place, style) { indications.firstOrNull { mesureur.measure(it, style, maxLines = 1).size.width <= place } ?: indications.last() }
                    Text(indication, style = style, color = schema.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                saisie()
            }
            if (texte.isNotEmpty()) {
                IconButton(onClick = { surChangement("") }) {
                    Icon(painterResource(R.drawable.setlists_retirer), contentDescription = stringResource(R.string.bibliotheque_recherche_effacer))
                }
            }
        }
    }
}

/** Sur un téléphone : un seul bouton, l'autre affichage. */
@Composable
private fun BoutonAffichage(vignettes: Boolean, surChoix: (Boolean) -> Unit) {
    IconButton(onClick = { surChoix(!vignettes) }, modifier = Modifier.testTag(if (vignettes) "affichage:liste" else "affichage:vignettes")) {
        Icon(
            painterResource(if (vignettes) R.drawable.bibliotheque_liste else R.drawable.bibliotheque_vignettes),
            contentDescription = stringResource(if (vignettes) R.string.bibliotheque_afficher_liste else R.string.bibliotheque_afficher_vignettes),
            tint = MaterialTheme.colorScheme.primary,
        )
    }
}

/** Sur un grand écran : les deux affichages côte à côte, celui d'aujourd'hui en plein. */
@Composable
private fun BasculeAffichage(vignettes: Boolean, surChoix: (Boolean) -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.champ
    Row(
        Modifier.background(schema.surface, forme).border(n.bordure, n.bordFort, forme).clip(forme).selectableGroup(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        for (enVignettes in listOf(true, false)) {
            val choisi = enVignettes == vignettes
            Box(
                Modifier.size(48.dp).selectable(choisi, role = Role.RadioButton) { surChoix(enVignettes) }
                    .testTag(if (enVignettes) "affichage:vignettes" else "affichage:liste")
                    .padding(3.dp)
                    .background(if (!choisi) Color.Transparent else if (estEink) schema.onSurface else n.accentFond, LocalFormes.current.bouton),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    painterResource(if (enVignettes) R.drawable.bibliotheque_vignettes else R.drawable.bibliotheque_liste),
                    contentDescription = stringResource(if (enVignettes) R.string.bibliotheque_afficher_vignettes else R.string.bibliotheque_afficher_liste),
                    tint = when {
                        choisi && estEink -> schema.surface
                        choisi -> schema.primary
                        else -> schema.onSurfaceVariant
                    },
                    modifier = Modifier.size(22.dp),
                )
            }
        }
    }
}
