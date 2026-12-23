package fr.partitions.lecteur.ui.bibliotheque

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.estEink

/**
 * À partir de cette largeur (dp), la navigation est une colonne à gauche ; en dessous (téléphone, tablette
 * debout, liseuse), une barre en bas : la colonne y prendrait le tiers de l'écran (§12.1).
 */
const val LARGEUR_COLONNE_DP = 840

/** La navigation est dans la colonne de gauche. Comme `ecranEtroit`, on regarde la fenêtre, pas l'appareil. */
val navigationEnColonne: Boolean
    @Composable @ReadOnlyComposable
    get() = LocalConfiguration.current.screenWidthDp >= LARGEUR_COLONNE_DP

/** Les cinq entrées de la barre du bas. `cle` : la fin de son étiquette de test (« rubrique:… »). */
enum class Onglet(val cle: String, @StringRes val libelle: Int, @DrawableRes val icone: Int) {
    ACCUEIL(Rubriques.ACCUEIL, R.string.accueil_onglet_accueil, R.drawable.accueil_maison),
    FORMATIONS(Rubriques.FORMATIONS, R.string.accueil_onglet_formations, R.drawable.accueil_formations),
    SETLISTS(Rubriques.SETLISTS, R.string.accueil_onglet_setlists, R.drawable.accueil_setlists),
    MORCEAUX(Rubriques.TOUTES, R.string.accueil_onglet_morceaux, R.drawable.accueil_morceaux),
    PLUS(Rubriques.PLUS, R.string.accueil_onglet_plus, R.drawable.accueil_plus),
    ;

    companion object {
        /** L'entrée de la barre allumée quand cette rubrique est à l'écran. */
        fun de(rubrique: String): Onglet = when {
            rubrique == Rubriques.FORMATIONS || Rubriques.ensemble(rubrique) != null -> FORMATIONS
            rubrique in Rubriques.FILTRES -> MORCEAUX
            rubrique == Rubriques.SETLISTS -> SETLISTS
            rubrique == Rubriques.PLUS -> PLUS
            else -> ACCUEIL
        }
    }
}

/** Le texte d'une entrée de la barre : petit, il vient sous l'icône ; un peu plus grand sur liseuse. */
private val styleOnglet: TextStyle
    @Composable get() = MaterialTheme.typography.labelMedium.let {
        // Sans l'espacement des petites lettres : à 130 % sur 320 dp de large, « Formations » n'y tiendrait plus.
        if (estEink) it.copy(fontSize = 13.5.sp, lineHeight = 16.sp) else it.copy(fontSize = 12.sp, lineHeight = 14.sp, letterSpacing = 0.sp)
    }

/** La hauteur utile de la barre (sans les barres du système) : elle suit la taille de texte d'Android. */
private val hauteurOnglets: Dp
    @Composable get() = when {
        // Téléphone couché : l'icône à côté du texte, la hauteur va à la musique.
        ecranBas -> max(48.dp, hauteurTexte(styleOnglet) + 16.dp)
        else -> max(if (estEink) 66.dp else 64.dp, HAUTEUR_PASTILLE + hauteurTexte(styleOnglet) + 20.dp)
    }

private val HAUTEUR_PASTILLE = 28.dp

/**
 * Toute la place que prend la barre en bas de la fenêtre, barres du système comprises. Calculée, et non mesurée :
 * ce qui est au-dessus (les pages, les messages passagers) est à sa place dès la première image (§12.9).
 */
val hauteurBarreBas: Dp
    @Composable get() = hauteurOnglets + LocalNuancier.current.bordure +
        WindowInsets.systemBars.union(WindowInsets.displayCutout).asPaddingValues().calculateBottomPadding()

/**
 * La barre du bas (moins de [LARGEUR_COLONNE_DP] de large). Elle ne dépend pas de la base : elle est là dès la
 * première image, et reste sous le clavier quand on cherche.
 */
@Composable
fun BarreBas(choisi: Onglet, surChoix: (Onglet) -> Unit, modifier: Modifier = Modifier) {
    val n = LocalNuancier.current
    Surface(color = MaterialTheme.colorScheme.surface, contentColor = MaterialTheme.colorScheme.onSurface, modifier = modifier.fillMaxWidth().height(hauteurBarreBas)) {
        Column {
            HorizontalDivider(thickness = n.bordure, color = if (estEink) MaterialTheme.colorScheme.outline else n.ligne)
            RangeeOnglets(
                Modifier
                    .windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.displayCutout).only(WindowInsetsSides.Horizontal))
                    .fillMaxWidth()
                    .height(hauteurOnglets)
                    .testTag("barre-bas")
                    .selectableGroup(),
            ) {
                for (onglet in Onglet.entries) EntreeBarre(onglet, onglet == choisi) { surChoix(onglet) }
            }
        }
    }
}

/**
 * Cinq entrées de même largeur, ou, si un texte agrandi n'y tient plus (« Formations » à 130 % sur un petit
 * téléphone), chacune la largeur de son texte et sa part du reste : aucun mot n'est coupé.
 */
@Composable
private fun RangeeOnglets(modifier: Modifier, contenu: @Composable () -> Unit) {
    Layout(contenu, modifier) { mesurables, contraintes ->
        val total = contraintes.maxWidth
        val hauteur = contraintes.maxHeight
        val egale = total / mesurables.size
        val naturelles = mesurables.map { it.maxIntrinsicWidth(hauteur) }
        val largeurs = if (naturelles.all { it <= egale }) {
            naturelles.map { egale }
        } else {
            val minimales = naturelles.map { maxOf(it, 48.dp.roundToPx()) }
            val reste = (total - minimales.sum()) / minimales.size
            if (reste >= 0) minimales.map { it + reste } else naturelles.map { egale }
        }
        val places = mesurables.mapIndexed { i, m -> m.measure(Constraints.fixed(largeurs[i], hauteur)) }
        layout(total, hauteur) {
            var x = (total - largeurs.sum()) / 2
            for (p in places) {
                p.placeRelative(x, 0)
                x += p.width
            }
        }
    }
}

@Composable
private fun EntreeBarre(onglet: Onglet, choisi: Boolean, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val libelle = stringResource(onglet.libelle)
    // Liseuse : l'entrée choisie est noire, l'icône blanche ; un fond pâle n'y serait pas vu.
    val fond = if (estEink) schema.onSurface else n.accentFond
    val encreIcone = if (choisi) (if (estEink) schema.surface else schema.primary) else if (estEink) schema.onSurface else schema.onSurfaceVariant
    val encreTexte = if (choisi) schema.primary else if (estEink) schema.onSurface else schema.onSurfaceVariant
    val base = Modifier.selectable(selected = choisi, role = Role.Tab, onClick = surClic).testTag("rubrique:${onglet.cle}")
    val texte: @Composable () -> Unit = {
        Text(
            libelle,
            style = styleOnglet,
            fontWeight = if (choisi) FontWeight.Bold else FontWeight.Medium,
            color = encreTexte,
            maxLines = 1,
            softWrap = false,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(horizontal = 1.dp),
        )
    }
    val icone: @Composable (Modifier) -> Unit = { m ->
        Box(m.background(if (choisi) fond else schema.surface, LocalFormes.current.repere), contentAlignment = Alignment.Center) {
            Icon(painterResource(onglet.icone), contentDescription = null, tint = encreIcone)
        }
    }
    if (ecranBas) {
        Row(base, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally)) {
            icone(Modifier.size(width = 44.dp, height = HAUTEUR_PASTILLE))
            texte()
        }
    } else {
        Column(base, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterVertically)) {
            // La pastille cède la place avant le texte : 56 dp seulement si l'entrée les a.
            icone(Modifier.widthIn(max = 56.dp).fillMaxWidth().height(HAUTEUR_PASTILLE))
            texte()
        }
    }
}

/** Ce que montre la colonne, en plus de la rubrique choisie. */
class ContenuColonne(val formations: List<FormationAccueil>, val nbRecues: Int, val synchro: ResumeSynchro)

/** Où mènent les lignes du bas de la colonne et de la page « Plus ». */
class LiensAppli(val synchro: () -> Unit, val recues: () -> Unit, val reglages: () -> Unit, val aide: () -> Unit)

/**
 * La colonne de gauche ([LARGEUR_COLONNE_DP] et plus) : les rubriques, mes formations à un toucher, et en bas
 * ce qu'on règle rarement. Elle défile si la fenêtre est trop basse (téléphone couché).
 */
@Composable
fun ColonneNavigation(rubrique: String, contenu: ContenuColonne, liens: LiensAppli, surChoix: (String) -> Unit, modifier: Modifier = Modifier) {
    Surface(color = MaterialTheme.colorScheme.surface, contentColor = MaterialTheme.colorScheme.onSurface, modifier = modifier) {
        // Les barres du système seulement : le clavier passe devant la colonne, il ne la pousse pas.
        BoxWithConstraints(Modifier.fillMaxHeight().windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.displayCutout).only(WindowInsetsSides.Bottom))) {
            Column(
                Modifier.fillMaxHeight().then(defilementVertical()).heightIn(min = maxHeight).padding(horizontal = 12.dp, vertical = 10.dp).testTag("rubriques"),
                verticalArrangement = Arrangement.SpaceBetween,
            ) {
                Column {
                    @Composable
                    fun ligne(cle: String, @StringRes libelle: Int, @DrawableRes icone: Int) =
                        LigneNavigation(stringResource(libelle), { surChoix(cle) }, choisie = rubrique == cle, tag = "rubrique:$cle") { IconeNavigation(icone, rubrique == cle) }
                    ligne(Rubriques.ACCUEIL, R.string.accueil_onglet_accueil, R.drawable.accueil_maison)
                    ligne(Rubriques.SETLISTS, R.string.accueil_onglet_setlists, R.drawable.accueil_setlists)
                    // « Récents » n'a pas de ligne à lui : c'est un filtre de « Morceaux ».
                    val morceaux = rubrique == Rubriques.TOUTES || rubrique == Rubriques.RECENTS
                    LigneNavigation(stringResource(R.string.accueil_onglet_morceaux), { surChoix(Rubriques.TOUTES) }, choisie = morceaux, tag = "rubrique:${Rubriques.TOUTES}") {
                        IconeNavigation(R.drawable.accueil_morceaux, morceaux)
                    }
                    ligne(Rubriques.FAVORIS, R.string.bibliotheque_rubrique_favoris, R.drawable.accueil_favoris)
                    val (miennes, autres) = contenu.formations.partition { it.mienne }
                    for ((titre, liste) in listOf(R.string.bibliotheque_mes_formations to miennes, R.string.bibliotheque_autres_formations to autres)) {
                        if (liste.isEmpty()) continue
                        TitreGroupe(stringResource(titre), Modifier.padding(start = 12.dp, end = 12.dp, top = 14.dp, bottom = 4.dp))
                        for (f in liste) {
                            val cle = Rubriques.formation(f.formation.uuid)
                            LigneNavigation(f.formation.nom, { surChoix(cle) }, choisie = rubrique == cle, compte = f.nbEnCours, compteDit = nombreMorceaux(f.nbEnCours), tag = "rubrique:$cle") {
                                CarreFormation(f.formation, 28.dp)
                            }
                        }
                    }
                }
                Column(Modifier.padding(top = 14.dp)) {
                    val recues = rubrique == Rubriques.RECUES
                    LigneNavigation(
                        stringResource(R.string.accueil_filtre_recues),
                        { surChoix(Rubriques.RECUES) },
                        choisie = recues,
                        compte = contenu.nbRecues.takeIf { it > 0 },
                        compteDit = pluralStringResource(R.plurals.bibliotheque_recues_attente, contenu.nbRecues, contenu.nbRecues),
                        tag = "rubrique:${Rubriques.RECUES}",
                    ) { IconeNavigation(R.drawable.accueil_recues, recues) }
                    LigneNavigation(stringResource(R.string.bibliotheque_lien_synchro), liens.synchro, detail = contenu.synchro) { IconeNavigation(R.drawable.accueil_synchro, false) }
                    LigneNavigation(stringResource(R.string.bibliotheque_lien_reglages), liens.reglages) { IconeNavigation(R.drawable.accueil_reglages, false) }
                    LigneNavigation(stringResource(R.string.bibliotheque_lien_aide), liens.aide) { IconeNavigation(R.drawable.accueil_aide, false) }
                }
            }
        }
    }
}

/** Le titre d'un groupe de formations (« Mes formations »). */
@Composable
internal fun TitreGroupe(texte: String, modifier: Modifier = Modifier) {
    Text(texte, style = MaterialTheme.typography.labelLarge.copy(fontSize = 14.sp, lineHeight = 18.sp), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = modifier.semantics { heading() })
}

@Composable
private fun IconeNavigation(@DrawableRes icone: Int, choisie: Boolean) {
    Box(Modifier.width(28.dp), contentAlignment = Alignment.Center) {
        Icon(painterResource(icone), contentDescription = null, tint = if (choisie) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Une ligne de la colonne : choisie, elle est surlignée (encadrée sur liseuse). */
@Composable
private fun LigneNavigation(
    titre: String,
    surClic: () -> Unit,
    modifier: Modifier = Modifier,
    choisie: Boolean = false,
    compte: Int? = null,
    /** Le nombre, dit en entier par TalkBack (« 12 morceaux »). */
    compteDit: String = "",
    detail: ResumeSynchro? = null,
    tag: String? = null,
    debut: @Composable () -> Unit,
) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val forme = LocalFormes.current.bouton
    val encre = if (choisie) schema.primary else schema.onSurface
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = if (estEink) 56.dp else 48.dp)
            .then(
                when {
                    !choisie -> Modifier
                    estEink -> Modifier.border(n.bordure * 2, schema.onSurface, forme)
                    else -> Modifier.background(n.accentFond, forme)
                },
            )
            .clickable(role = Role.Button, onClick = surClic)
            .semantics { if (tag != null) selected = choisie }
            .padding(horizontal = 8.dp, vertical = 6.dp)
            .then(if (tag != null) Modifier.testTag(tag) else Modifier),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        debut()
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            // Un nom de formation long passe sur deux lignes : la colonne est étroite.
            Text(
                titre,
                style = MaterialTheme.typography.titleSmall.copy(fontSize = 15.sp, lineHeight = 20.sp),
                fontWeight = if (choisie) FontWeight.Bold else FontWeight.Medium,
                color = encre,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (detail != null) TexteSynchro(detail, MaterialTheme.typography.bodySmall.copy(fontSize = 12.5.sp, lineHeight = 16.sp))
        }
        if (compte != null) {
            Text(
                compte.toString(),
                style = MaterialTheme.typography.bodySmall,
                color = if (choisie) schema.primary else schema.onSurfaceVariant,
                modifier = Modifier.padding(start = 8.dp, end = 4.dp).semantics { contentDescription = compteDit },
            )
        }
    }
}
