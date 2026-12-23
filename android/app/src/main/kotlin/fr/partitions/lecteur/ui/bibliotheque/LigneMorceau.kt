package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.regles.Normalisation

/** Le titre d'un morceau dans une liste. `grand` : tablette et liseuse, lues de plus loin. */
@Composable
internal fun styleTitre(grand: Boolean): TextStyle = MaterialTheme.typography.titleMedium.copy(
    fontSize = if (grand) 17.sp else 16.sp, lineHeight = if (grand) 21.sp else 20.sp, fontWeight = FontWeight.Medium, letterSpacing = 0.sp,
)

/** Le compositeur, ma partie : une taille en dessous. */
@Composable
internal fun styleDetail(grand: Boolean): TextStyle = MaterialTheme.typography.bodyMedium.copy(
    fontSize = if (grand) 14.sp else 13.sp, lineHeight = if (grand) 19.sp else 17.sp, letterSpacing = 0.sp,
)

private val PREMIER_MOT = Regex("^\\s*(\\p{L}+)(\\s+|['’]\\s*)(?=\\S)")

/** La longueur de l'article en tête d'un titre, 0 s'il n'y en a pas : les mêmes articles que le rangement (titre_tri). */
internal fun longueurArticle(titre: String): Int =
    PREMIER_MOT.find(titre)?.takeIf { Normalisation.normaliser(it.groupValues[1]) in Normalisation.ARTICLES }?.value?.length ?: 0

/** « La **bicyclette** » : l'article en retrait, car la liste est rangée au mot qui suit. */
@Composable
internal fun titreAllege(titre: String): AnnotatedString {
    val fin = longueurArticle(titre)
    if (fin == 0) return AnnotatedString(titre)
    return buildAnnotatedString {
        withStyle(SpanStyle(color = MaterialTheme.colorScheme.onSurfaceVariant, fontWeight = FontWeight.Normal)) { append(titre.take(fin)) }
        append(titre.drop(fin))
    }
}

/** Les mesures d'une ligne, selon la place et l'écran. */
internal data class MesuresLigne(val vignette: DpSize, val marge: Dp, val ecart: Dp, val grand: Boolean, val lignesTitre: Int = 2, val hauteur: Dp = 60.dp, val fixe: Boolean = false)

/** Une ligne ordinaire : le titre sur deux lignes au plus, et une ligne de détail. */
@Composable
internal fun mesuresLigne(grand: Boolean): MesuresLigne = when {
    estEink -> MesuresLigne(DpSize(76.dp, 48.dp), 12.dp, 10.dp, grand = true, hauteur = hauteurFixe(2), fixe = true)
    grand -> MesuresLigne(DpSize(96.dp, 56.dp), 24.dp, 16.dp, grand = true, hauteur = 64.dp)
    else -> MesuresLigne(DpSize(80.dp, 52.dp), 12.dp, 12.dp, grand = false)
}

/** La même ligne parmi d'autres rubriques (accueil, morceaux, recherche) : alignée sur leurs titres. */
@Composable
internal fun mesuresLigneRubrique(): MesuresLigne = mesuresLigne(grand = !ecranEtroit).copy(marge = 16.dp)

/** La hauteur d'une ligne sur liseuse, toujours la même : les pages sont remplies d'avance. */
@Composable
internal fun hauteurFixe(lignesTitre: Int, pastilles: Boolean = false): Dp =
    max(if (pastilles) 0.dp else 66.dp, hauteurTexte(styleTitre(true)) * lignesTitre + hauteurTexte(styleDetail(true)) + if (pastilles) hauteurPastilles + 4.dp else 6.dp)

/** Un morceau avec ses pastilles sous le titre : la page prend toute la hauteur de la ligne. */
@Composable
internal fun mesuresPastilles(grand: Boolean): MesuresLigne = when {
    estEink -> hauteurFixe(1, pastilles = true).let { MesuresLigne(DpSize(86.dp, it - 12.dp), 12.dp, 12.dp, grand = true, lignesTitre = 1, hauteur = it, fixe = true) }
    else -> MesuresLigne(DpSize(if (grand) 96.dp else 80.dp, 76.dp), if (grand) 24.dp else 12.dp, if (grand) 16.dp else 12.dp, grand, hauteur = 88.dp)
}

/**
 * LA ligne d'un morceau, la même partout (formation, favoris, récents, recherche…) : la page, le titre, un détail,
 * l'étoile seulement si c'est un favori, et « ⋮ ». Toucher la ligne ouvre la partie ; « ⋮ » ou un appui long ouvre la
 * feuille `feuille` (l'appui long n'est qu'un raccourci : le bouton est toujours là).
 *
 * `absente` : le PDF n'est pas encore sur l'appareil ; `discret` : archivé, ou pas joué.
 * `dessous` : les pastilles, sous le titre ; `aCote` : le tableau des instruments d'un grand écran.
 */
@Composable
internal fun LignePartition(
    titre: String,
    detail: AnnotatedString?,
    mesures: MesuresLigne,
    sha256: String?,
    surOuvrir: () -> Unit,
    feuille: @Composable (fermer: () -> Unit) -> Unit,
    modifier: Modifier = Modifier,
    etiquette: String = "",
    favori: Boolean = false,
    absente: Boolean = false,
    discret: Boolean = false,
    dessous: (@Composable (ouvrirFeuille: () -> Unit) -> Unit)? = null,
    aCote: (@Composable RowScope.(ouvrirFeuille: () -> Unit) -> Unit)? = null,
) {
    var ouverte by rememberSaveable { mutableStateOf(false) }
    val ouvrirFeuille = { ouverte = true }
    val schema = MaterialTheme.colorScheme
    val haut = dessous != null
    Row(
        modifier
            .fillMaxWidth()
            .then(if (mesures.fixe) Modifier.height(mesures.hauteur) else Modifier.heightIn(min = mesures.hauteur))
            .combinedClickable(onLongClickLabel = stringResource(R.string.bibliotheque_actions), onLongClick = ouvrirFeuille, onClick = surOuvrir)
            .padding(start = mesures.marge, end = if (mesures.grand && !estEink) 12.dp else 0.dp)
            .testTag(etiquette),
        verticalAlignment = if (haut) Alignment.Top else Alignment.CenterVertically,
    ) {
        MiniatureTitre(sha256, mesures.vignette, Modifier.padding(vertical = if (haut) 6.dp else 4.dp), absente, pale = discret)
        Spacer(Modifier.width(mesures.ecart))
        Column(Modifier.weight(1f).padding(top = if (haut) 4.dp else 3.dp, bottom = if (haut) 0.dp else 3.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    titreAllege(titre), style = styleTitre(mesures.grand), color = if (discret) schema.onSurfaceVariant else schema.onSurface,
                    fontWeight = if (discret) FontWeight.Normal else null, maxLines = mesures.lignesTitre, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                if (favori) EtoileFavori(Modifier.padding(top = 1.dp))
            }
            if (!detail.isNullOrEmpty()) {
                Text(detail, style = styleDetail(mesures.grand), color = schema.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            dessous?.invoke(ouvrirFeuille)
        }
        aCote?.invoke(this, ouvrirFeuille)
        BoutonActions(titre, etiquette.substringAfter(':'), ouverte, ouvrirFeuille) { feuille { ouverte = false } }
    }
}

/** L'étoile d'un favori : un repère, pas un bouton (on l'ajoute et on la retire dans la feuille du morceau). */
@Composable
internal fun EtoileFavori(modifier: Modifier = Modifier, taille: Dp = 18.dp) {
    Icon(
        painterResource(R.drawable.bibliotheque_etoile), contentDescription = stringResource(R.string.bibliotheque_favori),
        tint = LocalNuancier.current.etoile, modifier = modifier.size(taille),
    )
}

/** « ⋮ », et la feuille du morceau accrochée à lui. */
@Composable
internal fun BoutonActions(titre: String, oeuvre: String, ouverte: Boolean, surClic: () -> Unit, feuille: @Composable () -> Unit) {
    Box {
        IconButton(onClick = surClic, modifier = Modifier.widthIn(min = 48.dp).testTag("actions:$oeuvre")) {
            Icon(painterResource(R.drawable.bibliotheque_points), contentDescription = stringResource(R.string.bibliotheque_actions_titre, titre), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (ouverte) feuille()
    }
}

/** Ma partie n'est pas encore copiée sur l'appareil : sa page est un nuage en pointillés. */
internal val MorceauFormation.attendue: Boolean
    get() = if (oeuvre.maPartie is MaPartie.Partie) !oeuvre.disponible else parties.isNotEmpty() && parties.none { it.presente }

/** En retrait : archivé, ou je ne le joue pas. */
internal val MorceauFormation.enRetrait: Boolean get() = archive || oeuvre.maPartie == MaPartie.Tacet

/**
 * Sous le titre : ce que j'ouvre en touchant la ligne, puis le compositeur. `nommerMaPartie` : faux quand chaque morceau
 * n'a qu'une partie, toujours la même (le haut de l'écran dit déjà « Saxophone baryton »). `jyJoue` : faux dans une
 * formation où je n'ai pas de pupitre ; « Pas de partie pour moi » à chaque morceau n'y apprendrait rien.
 */
@Composable
internal fun detailMorceau(morceau: MorceauFormation, nommerMaPartie: Boolean, jyJoue: Boolean): AnnotatedString {
    val o = morceau.oeuvre
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Medium)
    val alerte = SpanStyle(color = LocalNuancier.current.attention, fontWeight = FontWeight.Medium)
    val mienne = morceau.parties.firstOrNull { it.mienne }?.libelle
    val tacet = stringResource(R.string.bibliotheque_tacet)
    val aucune = stringResource(R.string.bibliotheque_pas_de_partie)
    val aCopier = stringResource(R.string.bibliotheque_a_copier)
    return buildAnnotatedString {
        fun suite(texte: String) = append(if (length > 0) " · $texte" else texte)
        when {
            o.maPartie == MaPartie.Tacet -> append(tacet)
            o.maPartie == MaPartie.Aucune -> if (jyJoue) withStyle(alerte) { append(aucune) }
            mienne != null && (nommerMaPartie || morceau.attendue) -> withStyle(fort) { append(mienne) }
        }
        if (morceau.attendue && o.maPartie != MaPartie.Tacet) suite(if (length > 0) aCopier else aCopier.replaceFirstChar(Char::uppercaseChar))
        if (o.compositeur.isNotBlank()) suite(o.compositeur)
    }
}

/** Un morceau dans la liste d'une formation. `cases` : le tableau des instruments (grand écran), sinon des pastilles sous le titre. */
@Composable
internal fun LigneMorceau(
    morceau: MorceauFormation,
    plusieurs: Boolean,
    jyJoue: Boolean,
    mesures: MesuresLigne,
    legende: String?,
    actions: ActionsMorceau,
    surOuvrir: () -> Unit,
    modifier: Modifier = Modifier,
    cases: (@Composable RowScope.(surPlus: () -> Unit) -> Unit)? = null,
) {
    val o = morceau.oeuvre
    Box(modifier.testTag("morceau:${o.uuid}")) {
        LignePartition(
            titre = o.titre,
            detail = detailMorceau(morceau, plusieurs, jyJoue),
            mesures = mesures,
            sha256 = morceau.vitrine,
            surOuvrir = surOuvrir,
            feuille = { fermer -> FeuilleMorceau(deFeuille(morceau, legende), actions, fermer) },
            etiquette = "oeuvre:${o.uuid}",
            favori = o.favori,
            absente = morceau.attendue,
            discret = morceau.enRetrait,
            dessous = if (plusieurs && cases == null) ({ surPlus -> RangeePastilles(morceau, actions.surPartie, surPlus) }) else null,
            aCote = cases,
        )
    }
}

internal fun deFeuille(morceau: MorceauFormation, legende: String?): MorceauDeFeuille {
    val o = morceau.oeuvre
    return MorceauDeFeuille(o.uuid, o.titre, o.compositeur, morceau.vitrine, o.favori, morceau.archive, morceau.parties, morceau.nbParties, legende)
}
