package fr.partitions.lecteur.aide

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteSujetAide
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Résultat d'une lecture des assets : `null` tant qu'elle n'est pas finie. */
private class Lu<T>(val valeur: T)

/**
 * L'aide intégrée (§12.1) : la liste des sujets, lus dans les fichiers Markdown du dossier
 * `assets/aide` (copiés depuis `aide/` du dépôt à la construction). Tout se lit sans réseau.
 */
@Composable
fun EcranAide(navigateur: Navigateur) {
    val titre = stringResource(R.string.aide_titre)
    val contexte = LocalContext.current
    val source = remember(contexte) { SourceAide(contexte.assets) }
    val sujets by produceState<Lu<List<SujetAide>>?>(null, source) { value = Lu(withContext(Dispatchers.IO) { source.sujets() }) }
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        val liste = sujets?.valeur
        when {
            liste == null -> Chargement()
            liste.isEmpty() -> EcranVide(
                titre = "L'aide est absente",
                message = "Cette version de l'appli ne contient pas les pages d'aide. Elles sont aussi sur le site du NAS, rubrique Aide.",
            )
            else -> Column(Modifier.fillMaxSize()) {
                Text(
                    "Ces pages se lisent sans réseau. Certaines parlent du site du NAS, à ouvrir sur un ordinateur.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 24.dp, vertical = 12.dp),
                )
                ListeAdaptee(liste, cle = { it.sujet }, modifier = Modifier.weight(1f), parPage = if (estEink) 8 else 12) { s ->
                    LigneSujet(s) { navigateur.aller(RouteSujetAide(s.sujet)) }
                }
            }
        }
    }
}

@Composable
private fun LigneSujet(sujet: SujetAide, surClic: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 64.dp)
            .clickable(role = Role.Button, onClick = surClic)
            .padding(horizontal = 24.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(sujet.titre, style = MaterialTheme.typography.titleMedium)
            if (sujet.resume.isNotEmpty()) {
                Text(sujet.resume, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2)
            }
        }
        Text("›", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 12.dp))
    }
}

/** Un sujet d'aide (`route.sujet` = nom du fichier sans « .md »). Les liens vers un autre sujet l'ouvrent. */
@Composable
fun EcranSujetAide(route: RouteSujetAide, navigateur: Navigateur) {
    val aide = stringResource(R.string.aide_titre)
    val contexte = LocalContext.current
    val source = remember(contexte) { SourceAide(contexte.assets) }
    val page by produceState<Lu<PageAide?>?>(null, source, route.sujet) { value = Lu(withContext(Dispatchers.IO) { source.page(route.sujet) }) }
    val p = page?.valeur
    EcranAvecBarre(
        titre = p?.titre ?: aide,
        sousTitre = if (p != null) aide else null,
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:$aide"),
    ) {
        when {
            page == null -> Chargement()
            p == null -> EcranVide(
                titre = "Page d'aide introuvable",
                message = "Cette page n'existe pas dans cette version de l'appli.",
                action = "Voir tous les sujets",
                surAction = { navigateur.aller(RouteAide) },
            )
            else -> PageDefilee { ContenuPage(p, navigateur) }
        }
    }
}

/** Le contenu d'une page d'aide, bloc par bloc. */
@Composable
fun ContenuPage(page: PageAide, navigateur: Navigateur) {
    val ouvrir: (String) -> Unit = { navigateur.aller(RouteSujetAide(it)) }
    Column(
        Modifier.widthIn(max = 760.dp).fillMaxWidth().padding(horizontal = 24.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        for (bloc in page.blocs) {
            when (bloc) {
                is BlocAide.Titre -> Text(
                    texteMisEnForme(bloc.texte, ouvrir),
                    style = when (bloc.niveau) {
                        2 -> MaterialTheme.typography.titleLarge
                        3 -> MaterialTheme.typography.titleMedium
                        else -> MaterialTheme.typography.titleSmall
                    },
                    modifier = Modifier.padding(top = 8.dp).semantics { heading() },
                )
                is BlocAide.Paragraphe -> Text(texteMisEnForme(bloc.texte, ouvrir), style = MaterialTheme.typography.bodyLarge)
                is BlocAide.Liste -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    bloc.elements.forEachIndexed { i, element ->
                        Row {
                            Text(
                                if (bloc.numerotee) "${i + 1}." else "•",
                                style = MaterialTheme.typography.bodyLarge,
                                textAlign = TextAlign.End,
                                modifier = Modifier.widthIn(min = 28.dp).padding(end = 8.dp),
                            )
                            Text(texteMisEnForme(element, ouvrir), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
                        }
                    }
                }
                is BlocAide.Encadre -> Box(
                    Modifier
                        .fillMaxWidth()
                        .background(LocalNuancier.current.accentFond, RoundedCornerShape(8.dp))
                        .border(LocalNuancier.current.bordure, LocalNuancier.current.ligne, RoundedCornerShape(8.dp))
                        .padding(16.dp),
                ) {
                    Text(texteMisEnForme(bloc.texte, ouvrir), style = MaterialTheme.typography.bodyLarge)
                }
            }
        }
        BoutonTexte("Tous les sujets d'aide", { navigateur.aller(RouteAide) }, Modifier.padding(top = 8.dp))
    }
}

/** Gras, italique, code, et liens vers un autre sujet (soulignés, dans la couleur d'accent). */
@Composable
fun texteMisEnForme(segments: List<Segment>, ouvrir: (String) -> Unit): AnnotatedString {
    val lien = TextLinkStyles(SpanStyle(color = MaterialTheme.colorScheme.primary, textDecoration = TextDecoration.Underline, fontWeight = FontWeight.Medium))
    val fondCode = LocalNuancier.current.accentFond
    return buildAnnotatedString {
        for (s in segments) {
            val style = SpanStyle(
                fontWeight = if (s.gras) FontWeight.Bold else null,
                fontStyle = if (s.italique) FontStyle.Italic else null,
                fontFamily = if (s.code) FontFamily.Monospace else null,
                background = if (s.code) fondCode else androidx.compose.ui.graphics.Color.Unspecified,
            )
            val sujet = s.sujet
            if (sujet != null) {
                withLink(LinkAnnotation.Clickable(sujet, lien) { ouvrir(sujet) }) { withStyle(style) { append(s.texte) } }
            } else {
                withStyle(style) { append(s.texte) }
            }
        }
    }
}

/**
 * Une page qui défile sur tablette classique. Sur liseuse, pas de défilement lancé (illisible en
 * e-ink) : des boutons « Précédente » / « Suivante » sautent d'un écran à l'autre, sans animation.
 */
@Composable
internal fun PageDefilee(contenu: @Composable () -> Unit) {
    val defilement = rememberScrollState()
    if (!estEink) {
        Box(Modifier.fillMaxSize().verticalScroll(defilement), contentAlignment = Alignment.TopCenter) { contenu() }
        return
    }
    val portee = rememberCoroutineScope()
    val recouvrement = with(LocalDensity.current) { 32.dp.roundToPx() }
    Column(Modifier.fillMaxSize()) {
        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(defilement, enabled = false), contentAlignment = Alignment.TopCenter) { contenu() }
        val max = defilement.maxValue
        if (max in 1 until Int.MAX_VALUE) {
            // Chaque saut garde une ligne de l'écran précédent, pour ne pas perdre le fil.
            val pas = (defilement.viewportSize - recouvrement).coerceAtLeast(1)
            val nbPages = 1 + (max + pas - 1) / pas
            val pageActuelle = if (defilement.value >= max) nbPages else 1 + defilement.value / pas
            BarrePages(
                page = pageActuelle,
                nbPages = nbPages,
                surPrecedente = { portee.launch { defilement.scrollTo((defilement.value - pas).coerceAtLeast(0)) } },
                surSuivante = { portee.launch { defilement.scrollTo((defilement.value + pas).coerceAtMost(max)) } },
            )
        }
    }
}

@Composable
private fun BarrePages(page: Int, nbPages: Int, surPrecedente: () -> Unit, surSuivante: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        BoutonSecondaire("Précédente", surPrecedente, actif = page > 1)
        Text("Page $page sur $nbPages", style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
        BoutonSecondaire("Suivante", surSuivante, actif = page < nbPages)
    }
}
