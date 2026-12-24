package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.gestures.FlingBehavior
import androidx.compose.foundation.gestures.ScrollScope
import androidx.compose.foundation.gestures.ScrollableDefaults
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/** Hauteur minimale d'une ligne de liste : 56 dp en e-ink (grandes zones tactiles), 64 dp sinon. */
val hauteurLigne: Dp
    @Composable get() = if (estEink) 76.dp else 68.dp

/** Le nombre de lignes qui tiennent dans `hauteur` (listes par pages du profil e-ink). */
fun lignesParPage(hauteur: Dp, ligne: Dp, reserve: Dp = 72.dp): Int = ((hauteur - reserve) / ligne).toInt().coerceIn(3, 30)

/**
 * Ouvre une œuvre comme le veut L10 : directement MA partie si elle est sur la tablette ; sinon
 * (pas de partie pour moi, tacet, PDF pas encore copié) sa fiche, qui explique et propose un choix.
 * L'appli n'ouvre JAMAIS une autre partie d'elle-même.
 */
fun ouvrirOeuvre(navigateur: Navigateur, oeuvre: OeuvreResume, ensemble: String?) {
    val ma = oeuvre.maPartie
    if (ma is MaPartie.Partie && oeuvre.disponible) {
        navigateur.aller(RouteLecture(partie = ma.uuid))
    } else {
        navigateur.aller(RouteOeuvre(oeuvre.uuid, ensemble))
    }
}

/** Défilement sans élan (e-ink) : la page suit le doigt et s'arrête net, sans animation. */
private object SansElan : FlingBehavior {
    override suspend fun ScrollScope.performFling(initialVelocity: Float): Float = initialVelocity
}

/**
 * Le défilement vertical d'une colonne : ordinaire sur tablette classique ; sur liseuse, sans élan
 * (un défilement lancé y est illisible), pour qu'aucun contenu ne reste hors d'atteinte.
 */
@Composable
fun defilementVertical(): Modifier =
    Modifier.verticalScroll(rememberScrollState(), flingBehavior = if (estEink) SansElan else ScrollableDefaults.flingBehavior())

/**
 * Un morceau dans une liste qui n'est pas celle d'une formation (favoris, tous, recherche) : la même ligne que dans une
 * formation, avec ma partie avant le compositeur. Toucher la ligne ouvre ma partie ([ouvrirOeuvre]) ; « ⋮ » : la fiche
 * (`nbParties` : combien de parties elle montre), le favori et l'ajout à une setlist. Rien à archiver ici : on archive dans une formation.
 */
@Composable
fun LigneOeuvre(
    oeuvre: OeuvreResume,
    partie: PartieResume?,
    surOuvrir: () -> Unit,
    surFiche: () -> Unit,
    surFavori: () -> Unit,
    surNouvelleSetlist: () -> Unit,
    modifier: Modifier = Modifier,
    nbParties: Int = 0,
) {
    val attendue = oeuvre.maPartie is MaPartie.Partie && !oeuvre.disponible
    val tacet = oeuvre.maPartie == MaPartie.Tacet
    LignePartition(
        titre = oeuvre.titre,
        detail = detailOeuvre(oeuvre, partie),
        mesures = mesuresLigneRubrique(),
        sha256 = partie?.sha256,
        surOuvrir = surOuvrir,
        feuille = { fermer ->
            FeuilleMorceau(
                MorceauDeFeuille(oeuvre.uuid, oeuvre.titre, oeuvre.compositeur, partie?.sha256, oeuvre.favori, nbParties = nbParties),
                ActionsMorceau(surPartie = {}, surFiche = surFiche, surFavori = surFavori, surNouvelleSetlist = surNouvelleSetlist), fermer,
            )
        },
        modifier = modifier,
        etiquette = "oeuvre:${oeuvre.uuid}",
        favori = oeuvre.favori,
        absente = attendue,
        discret = tacet,
    )
}

/** « Baryton · Hector Berlioz » : ma partie, ou ce qui empêche de l'ouvrir, puis le compositeur. */
@Composable
private fun detailOeuvre(oeuvre: OeuvreResume, partie: PartieResume?): AnnotatedString {
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = Graisses.FORT)
    val alerte = SpanStyle(color = LocalNuancier.current.attention, fontWeight = Graisses.FORT)
    val debut = when (oeuvre.maPartie) {
        is MaPartie.Partie -> partie?.libelle ?: stringResource(R.string.bibliotheque_ma_partie)
        MaPartie.Tacet -> stringResource(R.string.bibliotheque_tacet)
        MaPartie.Aucune -> stringResource(R.string.bibliotheque_pas_de_partie)
    }
    val aCopier = stringResource(R.string.bibliotheque_a_copier)
    return buildAnnotatedString {
        when (oeuvre.maPartie) {
            is MaPartie.Partie -> withStyle(fort) { append(debut) }
            MaPartie.Tacet -> append(debut)
            MaPartie.Aucune -> withStyle(alerte) { append(debut) }
        }
        if (oeuvre.maPartie is MaPartie.Partie && !oeuvre.disponible) append(aere(" · $aCopier"))
        if (oeuvre.compositeur.isNotBlank()) append(aere(" · ${oeuvre.compositeur}"))
    }
}
