package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CornerBasedShape
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.ui.composants.LocalSurTable
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/** Le petit dessin d'une pastille, plus bas que sa zone tactile (48 dp, 56 sur liseuse) : les lignes restent serrées. */
private val HAUTEUR_DESSIN = 28.dp
private val MARGE_TEXTE = 9.dp

/** Entre deux pastilles : la moitié de chaque côté, comprise dans la zone tactile (deux cibles se touchent). */
private val DEMI_ECART = 3.dp
internal val TAILLE_NUAGE = 15.dp

/** La place que prend une rangée de pastilles, zone tactile comprise (les pages de la liseuse sont remplies d'avance). */
internal val hauteurPastilles: Dp
    @Composable get() = max(LocalMinimumInteractiveComponentSize.current, hauteurTexte(stylePastille(false)) + 12.dp)

@Composable
internal fun stylePastille(grande: Boolean): TextStyle =
    MaterialTheme.typography.labelLarge.copy(fontSize = if (grande) 14.sp else 13.sp, lineHeight = 18.sp, fontWeight = Graisses.BOUTON)

/** Un contour en pointillés : cette partie, ou cette page, n'est pas encore sur l'appareil. */
internal fun Modifier.pointilles(couleur: Color, epaisseur: Dp, forme: CornerBasedShape): Modifier = drawBehind {
    val trait = epaisseur.toPx()
    drawRoundRect(
        couleur,
        topLeft = Offset(trait / 2, trait / 2),
        size = Size(size.width - trait, size.height - trait),
        cornerRadius = CornerRadius(forme.topStart.toPx(size, this)),
        style = Stroke(trait, pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))),
    )
}

/** Le fond du bouton d'une partie : blanc sur la table, gris dans une feuille ou une carte, cerné sur liseuse ; en pointillés si elle n'est pas encore sur l'appareil. */
@Composable
internal fun Modifier.fondPartie(absente: Boolean, forme: CornerBasedShape = LocalFormes.current.pastille): Modifier {
    val n = LocalNuancier.current
    return clip(forme).then(
        when {
            absente -> Modifier.background(MaterialTheme.colorScheme.surface).pointilles(n.bordFort, n.bordure, forme)
            estEink -> Modifier.border(n.bordure, n.cadre, forme)
            else -> Modifier.background(if (LocalSurTable.current) n.partie else n.partieEnFeuille)
        },
    )
}

@Composable
private fun Pastille(texte: String, absente: Boolean, description: String?, surClic: () -> Unit, modifier: Modifier, grande: Boolean) {
    val source = remember { MutableInteractionSource() }
    Box(
        modifier
            .heightIn(min = LocalMinimumInteractiveComponentSize.current)
            .widthIn(min = 48.dp)
            .clickable(source, indication = null, role = Role.Button, onClick = surClic)
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier)
            .padding(horizontal = DEMI_ECART),
        contentAlignment = Alignment.Center,
    ) {
        Row(
            Modifier
                .then(if (grande) Modifier.fillMaxWidth() else Modifier)
                .widthIn(min = 40.dp)
                .heightIn(min = if (grande) 32.dp else HAUTEUR_DESSIN)
                .fondPartie(absente)
                .indication(source, LocalIndication.current)
                .padding(horizontal = if (absente) MARGE_TEXTE - 1.dp else MARGE_TEXTE, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterHorizontally),
        ) {
            if (absente) Nuage(TAILLE_NUAGE)
            Text(
                texte, style = stylePastille(grande), color = if (absente) MaterialTheme.colorScheme.onSurfaceVariant else LocalNuancier.current.surPartie,
                maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
            )
        }
    }
}

/** Une partie : la toucher l'ouvre. Pas encore copiée : pointillés et nuage, et la toucher dit quand elle arrivera. */
@Composable
internal fun PastillePartie(partie: PartieBouton, surOuvrir: (String) -> Unit, modifier: Modifier = Modifier, grande: Boolean = false) {
    val conteneur = LocalConteneur.current
    Pastille(
        texte = partie.libelle,
        absente = !partie.presente,
        description = if (partie.presente) null else stringResource(R.string.bibliotheque_partie_absente, partie.libelle),
        surClic = { if (partie.presente) surOuvrir(partie.uuid) else direAbsente(conteneur, partie.libelle) },
        modifier = modifier.testTag("bouton-partie:${partie.uuid}"),
        grande = grande,
    )
}

/** Pas encore copiée : on le dit, on n'ouvre jamais une autre partie à la place. En scène, le gardien garde le message pour lui. */
internal fun direAbsente(conteneur: Conteneur, libelle: String) =
    conteneur.gardien.signaler(Signalement(conteneur.contexte.getString(R.string.bibliotheque_partie_attendue, libelle)))

/** « +2 » : les parties qui n'ont pas de pastille, dans la feuille du morceau. */
@Composable
internal fun PastillePlus(nombre: Int, oeuvre: String, surClic: () -> Unit, modifier: Modifier = Modifier, grande: Boolean = false) {
    Pastille(
        texte = stringResource(R.string.bibliotheque_plus, nombre),
        absente = false,
        description = pluralStringResource(R.plurals.bibliotheque_autres_parties, nombre, nombre),
        surClic = surClic,
        modifier = modifier.testTag("plus:$oeuvre"),
        grande = grande,
    )
}

/**
 * Les autres parties d'un morceau sous son titre, sur UNE rangée : autant de pastilles entières qu'il en tient, puis
 * « +2 » pour le reste. Jamais de seconde rangée ni de pastille à moitié hors de l'écran.
 */
@Composable
internal fun RangeePastilles(morceau: MorceauFormation, surOuvrir: (String) -> Unit, surPlus: () -> Unit, modifier: Modifier = Modifier) {
    val parties = autresParties(morceau)
    if (parties.isEmpty()) return
    BoxWithConstraints(modifier.fillMaxWidth()) {
        val simples = ColonnesInstruments.simples(morceau)
        val largeurs = largeursPastilles(simples, stylePastille(false))
        val visibles = combienTiennent(largeurs, parties.size, 48.dp, maxWidth)
        // Le premier dessin s'aligne sur le titre ; sa zone tactile déborde de la moitié de l'écart.
        Row(Modifier.offset(x = -DEMI_ECART)) {
            for (p in simples.take(visibles)) PastillePartie(p, surOuvrir)
            if (parties.size > visibles) PastillePlus(parties.size - visibles, morceau.oeuvre.uuid, surPlus)
        }
    }
}

/** Combien de pastilles, prises dans l'ordre, tiennent dans `place` en laissant sa place à « +n » s'il en reste. */
internal fun combienTiennent(largeurs: List<Dp>, total: Int, plus: Dp, place: Dp): Int =
    (largeurs.size downTo 0).first { n -> n == 0 || largeurs.take(n).fold(if (total > n) plus else 0.dp, Dp::plus) <= place }

/** La largeur de chaque pastille, écart compris, à la taille de texte choisie dans Android. */
@Composable
internal fun largeursPastilles(parties: List<PartieBouton>, style: TextStyle): List<Dp> {
    val mesureur = rememberTextMeasurer(cacheSize = 32)
    val densite = LocalDensity.current
    return remember(parties, style, densite) {
        parties.map { p ->
            val texte = with(densite) { mesureur.measure(p.libelle, style, maxLines = 1).size.width.toDp() } + 1.dp
            max(48.dp, texte + (MARGE_TEXTE + DEMI_ECART) * 2 + if (p.presente) 0.dp else TAILLE_NUAGE + 4.dp)
        }
    }
}

/** Une rangée du tableau des grands écrans : une case par instrument, de la largeur de sa colonne. */
@Composable
internal fun CasesInstruments(cases: List<CaseInstrument>, largeurs: List<Dp>, oeuvre: String, surOuvrir: (String) -> Unit, surPlus: () -> Unit) {
    for ((case, largeur) in cases.zip(largeurs)) {
        when (case) {
            is CaseInstrument.Partie -> PastillePartie(case.partie, surOuvrir, Modifier.width(largeur), grande = true)
            is CaseInstrument.Plus -> PastillePlus(case.nombre, oeuvre, surPlus, Modifier.width(largeur), grande = true)
            CaseInstrument.Vide -> Box(Modifier.width(largeur))
        }
    }
}
