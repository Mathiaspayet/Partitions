package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/** Ce que l'on peut faire d'un morceau depuis sa feuille. Une action null n'est pas proposée (en scène, rien à archiver). */
class ActionsMorceau(
    val surPartie: (String) -> Unit,
    val surFiche: () -> Unit,
    val surFavori: (() -> Unit)?,
    val surArchiver: (() -> Unit)? = null,
)

/** Ce que montre la feuille d'un morceau. `legende` : les instruments montrés (« Saxophones »), au-dessus des parties. */
class MorceauDeFeuille(
    val oeuvre: String,
    val titre: String,
    val compositeur: String,
    val sha256: String?,
    val favori: Boolean,
    val archive: Boolean = false,
    val parties: List<PartieBouton> = emptyList(),
    val nbParties: Int = 0,
    val legende: String? = null,
)

/**
 * Ce qui s'ouvre au-dessus de la page, toujours parce qu'on l'a demandé : une feuille basse sur un téléphone, un menu
 * près du doigt sur une tablette, un panneau bordé posé d'un coup sur une liseuse (ni voile, ni glissement, ni
 * animation : chaque image intermédiaire y laisserait une trace). À appeler dans la boîte du bouton qui l'ouvre : le menu
 * s'y accroche.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun Feuille(surFermer: () -> Unit, modifier: Modifier = Modifier, largeur: Dp = 360.dp, contenu: @Composable () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    when {
        estEink -> Dialog(onDismissRequest = surFermer, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
            val fenetre = (LocalView.current.parent as? DialogWindowProvider)?.window
            SideEffect {
                fenetre?.setWindowAnimations(0)
                fenetre?.setDimAmount(0f)
            }
            Box(
                Modifier.fillMaxSize().clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = stringResource(R.string.bibliotheque_fermer), onClick = surFermer)
                    .windowInsetsPadding(WindowInsets.safeDrawing).padding(16.dp),
                contentAlignment = Alignment.BottomCenter,
            ) {
                Surface(
                    // Toucher le panneau entre deux boutons ne le ferme pas.
                    onClick = {},
                    interactionSource = remember { MutableInteractionSource() },
                    modifier = modifier.widthIn(max = 560.dp).fillMaxWidth(),
                    color = schema.surface, shape = LocalFormes.current.menu, border = BorderStroke(n.bordure, n.bordFort),
                ) { Column(defilementVertical()) { contenu() } }
            }
        }
        ecranEtroit -> ModalBottomSheet(
            onDismissRequest = surFermer,
            modifier = modifier,
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            shape = LocalFormes.current.feuille,
            containerColor = schema.surface,
            contentColor = schema.onSurface,
            scrimColor = n.voile,
            dragHandle = { Poignee(Modifier.padding(top = 8.dp, bottom = 4.dp)) },
        ) { Column(defilementVertical()) { contenu() } }
        else -> DropdownMenu(
            expanded = true, onDismissRequest = surFermer, modifier = modifier.width(largeur),
            shape = LocalFormes.current.menu, containerColor = schema.surface, border = BorderStroke(n.bordure, n.bordFort),
        ) { contenu() }
    }
}

/** Le petit trait en haut d'une feuille : elle se tire vers le bas. */
@Composable
internal fun Poignee(modifier: Modifier = Modifier) =
    Box(modifier.size(34.dp, 4.dp).background(LocalNuancier.current.bordFort, LocalFormes.current.puce))

/** Le contenu de la feuille d'un morceau : ses parties, sa fiche, le favori, l'archivage. Chaque choix la referme. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun FeuilleMorceau(morceau: MorceauDeFeuille, actions: ActionsMorceau, surFermer: () -> Unit) {
    val conteneur = LocalConteneur.current
    Feuille(surFermer, Modifier.testTag("feuille-morceau")) {
        // Le menu d'une tablette touche la ligne du morceau : son titre y est déjà.
        if (estEink || ecranEtroit) {
            EnTeteFeuille(morceau)
            Filet()
        }
        if (morceau.parties.size > 1) {
            Column(Modifier.padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 12.dp)) {
                morceau.legende?.let {
                    Text(it, style = styleDetail(false), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(bottom = 4.dp))
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (p in morceau.parties) {
                        BoutonPartie(p) {
                            surFermer()
                            if (p.presente) actions.surPartie(p.uuid) else direAbsente(conteneur, p.libelle)
                        }
                    }
                }
            }
            Filet()
        }
        Column(Modifier.padding(vertical = 6.dp)) {
            val plusieurs = morceau.nbParties > 1
            ActionFeuille(
                R.drawable.bibliotheque_parties,
                stringResource(if (plusieurs) R.string.bibliotheque_toutes_parties else R.string.bibliotheque_fiche),
                if (plusieurs) stringResource(R.string.bibliotheque_toutes_parties_detail, morceau.nbParties) else stringResource(R.string.bibliotheque_fiche_detail),
                Modifier.testTag("toutes:${morceau.oeuvre}"),
                suite = true,
            ) { surFermer(); actions.surFiche() }
            actions.surFavori?.let { basculer ->
                ActionFeuille(
                    if (morceau.favori) R.drawable.bibliotheque_etoile else R.drawable.bibliotheque_etoile_vide,
                    stringResource(if (morceau.favori) R.string.bibliotheque_retirer_favori else R.string.bibliotheque_ajouter_favori),
                    null,
                    Modifier.testTag("favori:${morceau.oeuvre}"),
                ) { surFermer(); basculer() }
            }
            actions.surArchiver?.let { archiver ->
                ActionFeuille(
                    if (morceau.archive) R.drawable.bibliotheque_remettre else R.drawable.bibliotheque_archiver,
                    stringResource(if (morceau.archive) R.string.bibliotheque_remettre else R.string.bibliotheque_archiver),
                    stringResource(if (morceau.archive) R.string.bibliotheque_remettre_detail else R.string.bibliotheque_archiver_detail),
                    Modifier.testTag((if (morceau.archive) "remettre:" else "archiver:") + morceau.oeuvre),
                ) { surFermer(); archiver() }
            }
        }
    }
}

@Composable
private fun Filet() = HorizontalDivider(thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)

@Composable
private fun EnTeteFeuille(morceau: MorceauDeFeuille) {
    Row(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        MiniatureTitre(morceau.sha256, DpSize(104.dp, 64.dp))
        Column(Modifier.weight(1f)) {
            Text(
                morceau.titre, style = MaterialTheme.typography.titleMedium.copy(fontSize = 19.sp, lineHeight = 24.sp), fontWeight = FontWeight.Bold,
                maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.semantics { heading() },
            )
            if (morceau.compositeur.isNotBlank()) {
                Text(morceau.compositeur, style = styleDetail(true), color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** Une partie dans la feuille : la mienne, pleine, et le dit ; les autres, bordées. */
@Composable
private fun BoutonPartie(partie: PartieBouton, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val pleine = partie.mienne && partie.presente
    val forme = LocalFormes.current.bouton
    val description = if (partie.presente) null else stringResource(R.string.bibliotheque_partie_absente, partie.libelle)
    Button(
        onClick = surClic,
        modifier = Modifier.heightIn(min = 48.dp).testTag("partie:${partie.uuid}")
            .then(if (partie.presente) Modifier else Modifier.pointilles(schema.onSurfaceVariant, n.bordure, forme))
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier),
        shape = forme,
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = if (pleine) schema.primary else Color.Transparent,
            contentColor = if (pleine) schema.onPrimary else if (partie.presente) schema.primary else schema.onSurfaceVariant,
        ),
        border = if (pleine || !partie.presente) null else BorderStroke(n.bordure, n.bordFort),
    ) {
        if (!partie.presente) Icon(painterResource(R.drawable.bibliotheque_nuage), contentDescription = null, modifier = Modifier.padding(end = 6.dp).size(18.dp))
        Text(partie.libelle, style = MaterialTheme.typography.labelLarge.copy(fontSize = 15.sp, lineHeight = 20.sp))
        if (partie.mienne) Text(stringResource(R.string.bibliotheque_ma_partie_petit), style = styleDetail(false), modifier = Modifier.padding(start = 8.dp))
    }
}

/** Une action, sur toute la largeur : son icône, ce qu'elle fait, et ce que cela change. */
@Composable
internal fun ActionFeuille(icone: Int, texte: String, detail: String?, modifier: Modifier = Modifier, suite: Boolean = false, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    Row(
        modifier.fillMaxWidth().heightIn(min = 56.dp).clickable(onClick = surClic).padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Icon(painterResource(icone), contentDescription = null, tint = schema.primary, modifier = Modifier.size(24.dp))
        Column(Modifier.weight(1f)) {
            Text(texte, style = MaterialTheme.typography.bodyLarge.copy(fontSize = 16.sp, lineHeight = 21.sp, letterSpacing = 0.sp), color = schema.onSurface)
            if (detail != null) Text(detail, style = styleDetail(false), color = schema.onSurfaceVariant)
        }
        if (suite) Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = schema.onSurfaceVariant)
    }
}

/** La hauteur minimale d'une ligne de choix, dans un menu. */
internal val hauteurChoix: Dp
    @Composable get() = LocalMinimumInteractiveComponentSize.current
