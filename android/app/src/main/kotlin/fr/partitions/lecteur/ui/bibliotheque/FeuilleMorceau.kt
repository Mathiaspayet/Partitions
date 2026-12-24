package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.ui.composants.Feuille
import fr.partitions.lecteur.ui.setlists.ChoixSetlist
import fr.partitions.lecteur.ui.setlists.ajouterASetlist
import fr.partitions.lecteur.ui.setlists.setlistsProposees
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import fr.partitions.lecteur.ui.theme.texteChoix

/**
 * Ce que l'on peut faire d'un morceau depuis sa feuille. Une action null n'est pas proposée (en scène, rien à archiver).
 * `surNouvelleSetlist` : créer une setlist avec lui ; l'ajouter à une setlist qui existe, la feuille s'en charge.
 */
class ActionsMorceau(
    val surPartie: (String) -> Unit,
    val surFiche: () -> Unit,
    val surFavori: (() -> Unit)?,
    val surNouvelleSetlist: () -> Unit,
    val surArchiver: (() -> Unit)? = null,
)

/** Ce que montre la feuille d'un morceau. */
class MorceauDeFeuille(
    val oeuvre: String,
    val titre: String,
    val compositeur: String,
    val sha256: String?,
    val favori: Boolean,
    val archive: Boolean = false,
    val parties: List<PartieBouton> = emptyList(),
    val nbParties: Int = 0,
)

/**
 * Le contenu de la feuille d'un morceau : sa page, ouvrir ma partie, les autres, toutes les parties (sa fiche), puis le
 * favori, l'ajout à une setlist (hors scène) et l'archivage. Chaque choix la referme, sauf « Setlist » : la feuille montre
 * alors les setlists.
 */
@Composable
internal fun FeuilleMorceau(morceau: MorceauDeFeuille, actions: ActionsMorceau, surFermer: () -> Unit) {
    val conteneur = LocalConteneur.current
    val ouvrir = { p: PartieBouton ->
        surFermer()
        if (p.presente) actions.surPartie(p.uuid) else direAbsente(conteneur, p.libelle)
    }
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val setlists = if (enScene) null else setlistsProposees(morceau.oeuvre)
    var choixSetlist by rememberSaveable { mutableStateOf(false) }
    Feuille(surFermer, Modifier.testTag("feuille-morceau"), page = choixSetlist) {
        if (choixSetlist && !enScene) {
            ChoixSetlist(setlists, surRetour = { choixSetlist = false }, surNouvelle = { surFermer(); actions.surNouvelleSetlist() }) { s ->
                surFermer()
                ajouterASetlist(conteneur, s, morceau.oeuvre, morceau.titre)
            }
            return@Feuille
        }
        // Le menu d'une tablette touche déjà la page et le titre du morceau.
        val entete = estEink || ecranEtroit
        Column(Modifier.padding(start = 16.dp, end = 16.dp, top = if (estEink) 16.dp else 8.dp, bottom = if (entete) 10.dp else 4.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (entete) EnTeteFeuille(morceau)
            if (morceau.parties.size > 1) {
                val (mienne, autres) = morceau.parties.partition { it.mienne }
                for (p in mienne) BoutonMaPartie(p, Modifier.testTag("partie:${p.uuid}")) { ouvrir(p) }
                if (autres.isNotEmpty()) GrilleParties { for (p in autres) BoutonPartie(p) { ouvrir(p) } }
            }
            LienFiche(morceau) { surFermer(); actions.surFiche() }
            val archiver = actions.surArchiver
            if (actions.surFavori != null || archiver != null || !enScene) {
                Column {
                    HorizontalDivider(Modifier.padding(top = 4.dp), thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)
                    Row(Modifier.fillMaxWidth()) {
                        actions.surFavori?.let { basculer ->
                            Geste(
                                if (morceau.favori) R.drawable.bibliotheque_etoile else R.drawable.bibliotheque_etoile_vide, stringResource(R.string.bibliotheque_favori),
                                stringResource(if (morceau.favori) R.string.bibliotheque_retirer_favori else R.string.bibliotheque_ajouter_favori),
                                Modifier.weight(1f).testTag("favori:${morceau.oeuvre}"), teinte = if (morceau.favori) LocalNuancier.current.etoile else null,
                            ) { surFermer(); basculer() }
                        }
                        if (!enScene) {
                            Geste(
                                R.drawable.bibliotheque_setlist_plus, stringResource(R.string.bibliotheque_setlist), stringResource(R.string.setlists_ajouter_a),
                                Modifier.weight(1f).testTag("setlist-plus:${morceau.oeuvre}"),
                            ) { choixSetlist = true }
                        }
                        archiver?.let {
                            Geste(
                                if (morceau.archive) R.drawable.bibliotheque_remettre else R.drawable.bibliotheque_archiver,
                                stringResource(if (morceau.archive) R.string.bibliotheque_remettre else R.string.bibliotheque_archiver),
                                stringResource(if (morceau.archive) R.string.bibliotheque_remettre_detail else R.string.bibliotheque_archiver_detail),
                                Modifier.weight(1f).testTag((if (morceau.archive) "remettre:" else "archiver:") + morceau.oeuvre),
                            ) { surFermer(); it() }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun EnTeteFeuille(morceau: MorceauDeFeuille) {
    Column(Modifier.fillMaxWidth().padding(bottom = 6.dp)) {
        if (!morceau.sha256.isNullOrEmpty()) {
            Box(Modifier.padding(bottom = 14.dp).fillMaxWidth().height(150.dp).feuille()) { ImageTitre(morceau.sha256, 380.dp, Modifier.matchParentSize()) }
        }
        Text(
            aere(morceau.titre, mots = true), style = MaterialTheme.typography.headlineSmall, maxLines = 3, overflow = TextOverflow.Ellipsis,
            modifier = Modifier.semantics { heading() },
        )
        if (morceau.compositeur.isNotBlank()) {
            Text(morceau.compositeur, style = MaterialTheme.typography.bodyMedium.copy(fontSize = 15.sp), color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** Ma partie : le seul bouton plein. Pas encore copiée, elle le dit, et la toucher dit quand elle arrivera. */
@Composable
internal fun BoutonMaPartie(partie: PartieBouton, modifier: Modifier = Modifier, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val forme = LocalFormes.current.ligne
    val absente = !partie.presente
    val encre = if (absente) schema.onSurfaceVariant else schema.onPrimary
    Row(
        modifier.fillMaxWidth().heightIn(min = 56.dp).then(if (absente) Modifier.fondPartie(absente = true, forme) else Modifier.clip(forme).background(schema.primary))
            .clickable(role = Role.Button, onClick = surClic).padding(start = 18.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        if (absente) Nuage(20.dp)
        FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(partie.libelle, style = MaterialTheme.typography.titleMedium, color = encre, modifier = Modifier.alignByBaseline())
            Text(
                stringResource(if (absente) R.string.bibliotheque_ma_partie_absente else R.string.bibliotheque_ouvrir_ma_partie), style = styleDetail(true), color = if (absente || estEink) encre else encre.copy(alpha = 0.86f),
                fontWeight = Graisses.CHOIX, modifier = Modifier.alignByBaseline(),
            )
        }
        if (!absente) Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = encre, modifier = Modifier.size(22.dp))
    }
}

/** Trois colonnes de boutons égaux, deux quand le compte y est meilleur, moins si un nom n'y tient pas entier. */
@Composable
private fun GrilleParties(contenu: @Composable () -> Unit) = Layout(contenu, Modifier.fillMaxWidth()) { mesurables, place ->
    val ecart = 8.dp.roundToPx()
    val besoin = mesurables.maxOf { it.maxIntrinsicWidth(Constraints.Infinity) }
    val voulues = when (mesurables.size) {
        1 -> 1
        2, 4 -> 2
        else -> 3
    }
    // Le menu d'une tablette demande d'abord quelle largeur il lui faut.
    val largeur = if (place.hasBoundedWidth) place.maxWidth else (besoin + ecart) * voulues - ecart
    val colonnes = (voulues downTo 1).first { c -> c == 1 || (largeur - ecart * (c - 1)) / c >= besoin }
    val case = (largeur - ecart * (colonnes - 1)) / colonnes
    val rangs = mesurables.map { it.measure(Constraints.fixedWidth(case)) }.chunked(colonnes)
    layout(largeur, rangs.sumOf { r -> r.maxOf { it.height } } + ecart * (rangs.size - 1)) {
        var y = 0
        for (rang in rangs) {
            rang.forEachIndexed { i, bouton -> bouton.placeRelative(i * (case + ecart), y) }
            y += rang.maxOf { it.height } + ecart
        }
    }
}

@Composable
private fun BoutonPartie(partie: PartieBouton, surClic: () -> Unit) {
    val absente = !partie.presente
    val description = if (absente) stringResource(R.string.bibliotheque_partie_absente, partie.libelle) else null
    Row(
        Modifier.heightIn(min = LocalMinimumInteractiveComponentSize.current).fondPartie(absente, LocalFormes.current.bouton).clickable(role = Role.Button, onClick = surClic).testTag("partie:${partie.uuid}")
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier).padding(horizontal = 8.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp, Alignment.CenterHorizontally),
    ) {
        if (absente) Nuage(18.dp)
        Text(
            partie.libelle, style = texteChoix, color = if (absente) MaterialTheme.colorScheme.onSurfaceVariant else LocalNuancier.current.surPartie,
            textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis,
        )
    }
}

/** « Toutes les parties 41 › » : la fiche du morceau. */
@Composable
private fun LienFiche(morceau: MorceauDeFeuille, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val plusieurs = morceau.nbParties > 1
    val style = MaterialTheme.typography.labelLarge
    val description = if (plusieurs) stringResource(R.string.bibliotheque_toutes_parties_detail, morceau.nbParties) else null
    Surface(
        onClick = surClic, modifier = Modifier.fillMaxWidth().testTag("toutes:${morceau.oeuvre}").then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier),
        shape = LocalFormes.current.bouton, color = n.partieEnFeuille, contentColor = schema.onSurface, border = if (estEink) BorderStroke(n.bordure, n.cadre) else null,
    ) {
        Row(Modifier.heightIn(min = 48.dp).padding(start = 18.dp, end = 14.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(if (plusieurs) R.string.bibliotheque_toutes_parties else R.string.bibliotheque_fiche), style = style, modifier = Modifier.weight(1f))
            if (plusieurs) Text("${morceau.nbParties}", style = style)
            Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, modifier = Modifier.size(20.dp))
        }
    }
}

/** Un geste : son icône et son nom dessous. `description` : ce qu'il change, pour TalkBack. */
@Composable
private fun Geste(icone: Int, texte: String, description: String, modifier: Modifier, teinte: Color? = null, surClic: () -> Unit) {
    Column(
        modifier.clip(LocalFormes.current.bouton).clickable(role = Role.Button, onClickLabel = description, onClick = surClic).heightIn(min = 64.dp).padding(horizontal = 4.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Icon(painterResource(icone), contentDescription = null, tint = teinte ?: MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(24.dp))
        Text(texte, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurface, textAlign = TextAlign.Center)
    }
}

/** La hauteur minimale d'une ligne de choix, dans un menu. */
internal val hauteurChoix: Dp
    @Composable get() = LocalMinimumInteractiveComponentSize.current
