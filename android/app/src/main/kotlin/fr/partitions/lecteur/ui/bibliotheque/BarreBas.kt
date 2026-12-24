package fr.partitions.lecteur.ui.bibliotheque

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BarreFlottante
import fr.partitions.lecteur.ui.composants.ColonneFlottante
import fr.partitions.lecteur.ui.composants.EntreeBarre
import fr.partitions.lecteur.ui.composants.EntreeColonne
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * À partir de cette largeur (dp), la navigation est une colonne à gauche ; en dessous (téléphone, tablette
 * debout, liseuse), une barre en bas : la largeur va aux partitions (§12.1).
 */
const val LARGEUR_COLONNE_DP = 840

/** La navigation est dans la colonne de gauche. Comme `ecranEtroit`, on regarde la fenêtre, pas l'appareil. */
val navigationEnColonne: Boolean
    @Composable @ReadOnlyComposable
    get() = LocalConfiguration.current.screenWidthDp >= LARGEUR_COLONNE_DP

/** Les cinq entrées de la navigation. `cle` : la fin de son étiquette de test (« rubrique:… »). */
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

/**
 * La barre flottante du téléphone, de la tablette debout et de la liseuse (moins de [LARGEUR_COLONNE_DP] de large). Elle ne
 * dépend pas de la base : elle est là dès la première image. `attente` : quelque chose attend dans « Plus » ([IconeOnglet]).
 */
@Composable
fun BarreBas(choisi: Onglet, surChoix: (Onglet) -> Unit, modifier: Modifier = Modifier, attente: Boolean = false) {
    BarreFlottante(modifier.testTag("barre-bas")) {
        for (onglet in Onglet.entries) {
            EntreeBarre(stringResource(onglet.libelle), onglet == choisi, { surChoix(onglet) }, Modifier.testTag("rubrique:${onglet.cle}")) { encre ->
                IconeOnglet(onglet, encre, attente && onglet == Onglet.PLUS)
            }
        }
    }
}

/**
 * L'icône d'une entrée, et la pastille de « Plus » quand quelque chose y attend : des partitions reçues à ranger, une
 * synchronisation qui demande de l'aide. Posée sur l'icône : elle ne déplace rien quand elle arrive ou s'en va.
 */
@Composable
private fun IconeOnglet(onglet: Onglet, encre: Color, attente: Boolean) {
    Box(Modifier.size(23.dp)) {
        Icon(painterResource(onglet.icone), contentDescription = null, tint = encre, modifier = Modifier.fillMaxSize())
        if (attente) {
            val dit = stringResource(R.string.accueil_plus_attente)
            val couleur = if (estEink) encre else LocalNuancier.current.attention
            Box(Modifier.align(Alignment.TopEnd).offset(x = 3.dp, y = 2.dp).size(PASTILLE).background(couleur, LocalFormes.current.puce).semantics { contentDescription = dit }.testTag("attente"))
        }
    }
}

private val PASTILLE = 8.dp

/**
 * La colonne flottante ([LARGEUR_COLONNE_DP] et plus) : les entrées de la barre du bas, les formations à un toucher. « Plus »
 * reste toujours visible en bas : les réglages et l'aide n'ont pas d'autre chemin.
 * `formations` null : la base n'est pas encore lue, la colonne garde seulement sa place. `attente` : quelque chose attend
 * dans « Plus » ([IconeOnglet]).
 */
@Composable
fun ColonneNavigation(rubrique: String, formations: List<FormationAccueil>?, surChoix: (String) -> Unit, modifier: Modifier = Modifier, attente: Boolean = false) {
    @Composable
    fun entree(onglet: Onglet) = EntreeColonne(stringResource(onglet.libelle), Onglet.de(rubrique) == onglet, { surChoix(onglet.cle) }, Modifier.testTag("rubrique:${onglet.cle}")) { encre ->
        IconeOnglet(onglet, encre, attente && onglet == Onglet.PLUS)
    }
    ColonneFlottante(modifier.testTag("rubriques"), bas = { if (formations != null) entree(Onglet.PLUS) }) {
        if (formations == null) return@ColonneFlottante
        entree(Onglet.ACCUEIL)
        // Les miennes d'abord.
        for (f in formations.sortedBy { !it.mienne }) {
            val cle = Rubriques.formation(f.formation.uuid)
            EntreeColonne(f.formation.nom, rubrique == cle, { surChoix(cle) }, Modifier.testTag("rubrique:$cle")) { CarreFormation(f.formation, 40.dp) }
        }
        entree(Onglet.MORCEAUX)
        entree(Onglet.SETLISTS)
    }
}
