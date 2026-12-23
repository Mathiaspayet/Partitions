package fr.partitions.lecteur.ui.bibliotheque

import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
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
import java.io.File

/** Opacité d'une ligne « pas sur la tablette » (grisée : visible, mais on comprend qu'elle n'est pas là). */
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

/** Les miniatures déjà lues (une petite image par PDF) : rien n'est relu du disque à chaque affichage. */
private object CacheMiniatures {
    private val cache = object : LruCache<String, ImageBitmap>(8 * 1024 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
    }

    fun charger(fichier: File): ImageBitmap? {
        if (!fichier.isFile) return null
        val cle = "${fichier.absolutePath}:${fichier.lastModified()}"
        cache.get(cle)?.let { return it }
        val image = runCatching { BitmapFactory.decodeFile(fichier.absolutePath)?.asImageBitmap() }.getOrNull() ?: return null
        cache.put(cle, image)
        return image
    }
}

/**
 * La miniature de la première page d'un PDF (`filesDir/miniatures/<sha256>.jpg`, téléchargée par la
 * synchro, jamais calculée ici). Sans miniature : une feuille blanche bordée.
 */
@Composable
fun Miniature(sha256: String?, modifier: Modifier = Modifier, largeur: Dp = 44.dp) {
    val conteneur = LocalConteneur.current
    val image = remember(sha256) { sha256?.takeIf { it.isNotEmpty() }?.let { CacheMiniatures.charger(conteneur.dossiers.miniature(it)) } }
    val n = LocalNuancier.current
    Box(
        modifier
            .size(largeur, largeur * 1.35f)
            .background(MaterialTheme.colorScheme.surface)
            .border(n.bordure, if (estEink) MaterialTheme.colorScheme.outline else n.ligne),
    ) {
        if (image != null) {
            Image(image, contentDescription = null, contentScale = ContentScale.Crop, alignment = Alignment.TopCenter, modifier = Modifier.matchParentSize())
        }
    }
}

/** Ce qu'on dit de ma partie sous le titre d'une œuvre. */
@Composable
fun texteMaPartie(oeuvre: OeuvreResume, partie: PartieResume?): String = when (val m = oeuvre.maPartie) {
    is MaPartie.Partie -> {
        val libelle = partie?.libelle ?: stringResource(R.string.bibliotheque_ma_partie)
        if (oeuvre.disponible) libelle else stringResource(R.string.bibliotheque_absente, libelle)
    }
    MaPartie.Tacet -> stringResource(R.string.bibliotheque_tacet)
    MaPartie.Aucune -> stringResource(R.string.bibliotheque_pas_de_partie)
}

/**
 * Une œuvre dans une liste : miniature, titre, compositeur et ma partie, étoile des favoris, accès à
 * la fiche. Toucher la ligne ouvre ma partie ([ouvrirOeuvre]). Grisée si ma partie n'est pas sur la
 * tablette (« pas sur la tablette »).
 */
@Composable
fun LigneOeuvre(
    oeuvre: OeuvreResume,
    partie: PartieResume?,
    surOuvrir: () -> Unit,
    surFiche: () -> Unit,
    surFavori: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val absente = oeuvre.maPartie is MaPartie.Partie && !oeuvre.disponible
    val detail = listOfNotNull(oeuvre.compositeur.takeIf { it.isNotBlank() }, texteMaPartie(oeuvre, partie)).joinToString(" · ")
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = hauteurLigne)
            .clickable(onClick = surOuvrir)
            .padding(start = 16.dp, end = 4.dp, top = 6.dp, bottom = 6.dp)
            .testTag("oeuvre:${oeuvre.uuid}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Miniature(partie?.sha256, Modifier.alpha(if (absente) OPACITE_ABSENTE else 1f))
        Column(Modifier.weight(1f).alpha(if (absente) OPACITE_ABSENTE else 1f)) {
            Text(oeuvre.titre, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(
                detail,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        BoutonFavori(oeuvre.favori, surFavori)
        IconButton(onClick = surFiche) {
            Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = stringResource(R.string.bibliotheque_voir_fiche, oeuvre.titre))
        }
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
