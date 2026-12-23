package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.FlingBehavior
import androidx.compose.foundation.gestures.ScrollScope
import androidx.compose.foundation.gestures.ScrollableDefaults
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink

/** Opacité d'une ligne « pas sur l'appareil » (grisée : visible, mais on comprend qu'elle n'est pas là). */
const val OPACITE_ABSENTE = 0.5f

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

/** Titre d'une section (« Setlists à venir »), avec une action discrète à droite (« Toutes les setlists »). */
@Composable
fun EnTeteSection(titre: String, modifier: Modifier = Modifier, action: String? = null, surAction: () -> Unit = {}) {
    Row(
        modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 12.dp, bottom = 2.dp).heightIn(min = 40.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            titre,
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.weight(1f).semantics { heading() },
        )
        if (action != null) BoutonTexte(action, surAction)
    }
}

/**
 * Un morceau dans une liste qui n'est pas celle d'une formation (favoris, tous, recherche) : la même ligne que dans une
 * formation, avec ma partie avant le compositeur. Toucher la ligne ouvre ma partie ([ouvrirOeuvre]) ; « ⋮ » : la fiche
 * (`nbParties` : combien de parties elle montre) et le favori. Rien à archiver ici : on archive dans une formation.
 */
@Composable
fun LigneOeuvre(
    oeuvre: OeuvreResume,
    partie: PartieResume?,
    surOuvrir: () -> Unit,
    surFiche: () -> Unit,
    surFavori: () -> Unit,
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
                ActionsMorceau(surPartie = {}, surFiche = surFiche, surFavori = surFavori), fermer,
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
    val fort = SpanStyle(color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Medium)
    val alerte = SpanStyle(color = LocalNuancier.current.attention, fontWeight = FontWeight.Medium)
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
        if (oeuvre.maPartie is MaPartie.Partie && !oeuvre.disponible) append(" · $aCopier")
        if (oeuvre.compositeur.isNotBlank()) append(" · ${oeuvre.compositeur}")
    }
}

/** L'étoile des favoris (pleine : favori). */
@Composable
fun BoutonFavori(favori: Boolean, surClic: () -> Unit, modifier: Modifier = Modifier) {
    IconButton(onClick = surClic, modifier = modifier) {
        Icon(
            painterResource(if (favori) R.drawable.bibliotheque_etoile else R.drawable.bibliotheque_etoile_vide),
            contentDescription = stringResource(if (favori) R.string.bibliotheque_retirer_favori else R.string.bibliotheque_ajouter_favori),
            tint = if (favori && !estEink) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** Une ligne simple (titre, détail) cliquable, pour les setlists, récents et partitions reçues. */
@Composable
fun LigneSimple(
    titre: String,
    detail: String?,
    surClic: () -> Unit,
    modifier: Modifier = Modifier,
    estompee: Boolean = false,
    debut: (@Composable () -> Unit)? = null,
    fin: (@Composable () -> Unit)? = null,
    /** `fin` est une étiquette : sur un écran étroit, elle passe sous le texte (le titre garde sa place). */
    finDessous: Boolean = false,
) {
    val dessous = finDessous && ecranEtroit
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = hauteurLigne)
            .clickable(onClick = surClic)
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        debut?.invoke()
        Column(Modifier.weight(1f).alpha(if (estompee) OPACITE_ABSENTE else 1f)) {
            Text(titre, style = MaterialTheme.typography.titleMedium, maxLines = if (ecranEtroit) 2 else 1, overflow = TextOverflow.Ellipsis)
            if (!detail.isNullOrBlank()) {
                Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            if (dessous && fin != null) Box(Modifier.padding(top = 4.dp)) { fin() }
        }
        if (!dessous) fin?.invoke()
    }
}

/**
 * Une petite étiquette d'état (« Prête hors ligne », « 2 problèmes »). `ok` : ton de succès ;
 * sinon ton d'attention (jamais le rouge des erreurs : rien n'est cassé). En e-ink, noir sur blanc
 * pour « ok », blanc sur noir pour un problème.
 */
@Composable
fun Etiquette(texte: String, ok: Boolean, modifier: Modifier = Modifier) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val (fond, encre) = when {
        estEink && ok -> schema.surface to schema.onSurface
        estEink -> schema.onSurface to schema.surface
        ok -> n.accentFond to n.succes
        else -> n.attentionFond to n.attention
    }
    Box(
        modifier
            .background(fond, MaterialTheme.shapes.small)
            .border(n.bordure, if (estEink) schema.outline else fond, MaterialTheme.shapes.small)
            .padding(horizontal = 10.dp, vertical = 4.dp),
    ) {
        Text(texte, style = MaterialTheme.typography.labelLarge, color = encre, fontWeight = FontWeight.SemiBold, maxLines = 1)
    }
}
