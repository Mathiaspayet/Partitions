package fr.partitions.lecteur.lecture

import android.graphics.ColorMatrixColorFilter
import android.graphics.Paint
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.annotations.CalqueAnnotations
import fr.partitions.lecteur.annotations.TournePages
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.tournepage.pedaleDeconnectee
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * La page (ou les pages) à l'écran : les images rendues, le calque d'annotations de chaque page, et
 * par-dessus, discrets, le repère « 3/7 · p. 2/5 », le bandeau « Ensuite : … », le bouton
 * « ← retour » après un lien et la ligne de la demi-page. Les gestes du doigt (liens, zones,
 * balayage, barre d'outils) sont lus ici, après le calque : un toucher qu'il a pris (stylet,
 * outil d'annotation) n'est jamais compté deux fois.
 *
 * `annote` : on est en train d'annoter. Le repère s'efface (la barre d'outils du calque se poserait
 * dessus), un trait fin montre où s'arrête la page (on n'écrit que dessus), et les boutons « ‹ » « › » de
 * la barre d'outils tournent la page. `bandeauVisible` : faux quand autre chose prend la place du bandeau
 * « Ensuite » (la proposition de scène, sur un téléphone).
 */
@Composable
fun VueLecture(
    affichage: Affichage,
    controleur: ControleurLecture,
    liens: List<LienSaut>,
    reglages: ReglagesAppareil,
    enScene: Boolean,
    gestesActifs: Boolean,
    surBarre: () -> Unit,
    annote: Boolean = false,
    bandeauVisible: Boolean = true,
) {
    val session = controleur.session
    val encre = Color(ThemesLecture.encre(affichage.theme))
    // « En scène, pédale seulement » : si la pédale apprise se déconnecte, le toucher reprend le relais.
    val deconnectee = pedaleDeconnectee()
    val zonesActives = GestesLecture.zonesActives(reglages.zones, enScene, reglages.pedaleSeulementEnScene, deconnectee)
    // Sens des zones (gauche/droite ou haut/bas) : réglage du module tourne-page.
    val sens by remember(controleur) {
        controleur.conteneur.reglages.fluxModule(GestesLecture.CLE_SENS_ZONES, "HORIZONTAL")
    }.collectAsState("HORIZONTAL")
    val etatGestes by rememberUpdatedState(
        EtatGestes(affichage, liens, reglages, zonesActives, GestesLecture.vertical(sens), gestesActifs, surBarre),
    )
    val pente = LocalViewConfiguration.current.touchSlop

    Box(
        Modifier
            .fillMaxSize()
            .pointerInput(controleur, pente) {
                awaitEachGesture {
                    val appui = awaitFirstDown(requireUnconsumed = false)
                    val g = etatGestes
                    // Stylet seulement (A2) : le stylet écrit, il ne tourne jamais la page.
                    val stylet = appui.type == PointerType.Stylus || appui.type == PointerType.Eraser
                    var pris = appui.isConsumed || !g.actifs || (stylet && g.reglages.styletSeulement)
                    val depart = appui.position
                    var fin = depart
                    while (true) {
                        val evenement = awaitPointerEvent(PointerEventPass.Main)
                        val doigt = evenement.changes.firstOrNull { it.id == appui.id } ?: break
                        if (doigt.isConsumed || evenement.changes.size > 1) pris = true
                        fin = doigt.position
                        if (!doigt.pressed) break
                    }
                    if (pris) return@awaitEachGesture
                    val dx = fin.x - depart.x
                    val dy = fin.y - depart.y
                    val largeur = size.width.toFloat()
                    val hauteur = size.height.toFloat()
                    val geste = if (abs(dx) < pente && abs(dy) < pente) {
                        // Un lien de saut passe avant tout (il reste actif en scène).
                        val lien = LienSaut.touche(g.affichage.pages.map { it.affichee }, g.liens, depart.x, depart.y)
                        if (lien != null) {
                            controleur.session.suivreLien(lien.first, lien.second.ciblePage, lien.second.cibleY)
                            return@awaitEachGesture
                        }
                        GestesLecture.toucher(depart.x, depart.y, largeur, hauteur, g.reglages.zones, g.zonesActives, g.vertical)
                    } else {
                        GestesLecture.glisser(dx, dy, largeur, hauteur, g.reglages.zones, g.zonesActives, g.vertical)
                    }
                    when (geste) {
                        is GesteLecture.Tourner ->
                            controleur.commande(geste.action, if (geste.balayage) SourceCommande.BALAYAGE else SourceCommande.TOUCHER)
                        GesteLecture.Barre -> g.surBarre()
                        GesteLecture.Rien -> Unit
                    }
                }
            },
    ) {
        PagesDessinees(affichage, encre, annote)

        // Le calque d'annotations de chaque page, avec la page exacte (contrat PageAffichee).
        for (page in affichage.pages) {
            key(page.affichee.position, page.affichee.morceau.place) {
                CalqueAnnotations(
                    page = page.affichee,
                    modifier = Modifier.fillMaxSize().inverserSi(ThemesLecture.estInverse(affichage.theme)),
                    verrouille = enScene,
                    pages = TournePages(affichage.aPrecedente, affichage.aSuivante) { controleur.commande(it, SourceCommande.INTERFACE) },
                )
            }
        }

        affichage.speciale?.let { PageSpecialeVue(it.titre, it.motif, encre) }

        if (!annote) Repere(affichage, encre, Modifier.align(Alignment.TopEnd))

        Column(Modifier.align(Alignment.BottomStart).fillMaxWidth()) {
            if (affichage.retourLien) {
                BoutonRetourLien(
                    surClic = { controleur.commande(ActionLecture.RETOUR, SourceCommande.INTERFACE) },
                    modifier = Modifier.padding(start = 12.dp, bottom = 12.dp),
                )
            }
            if (bandeauVisible) {
                affichage.bandeau?.let { BandeauEnsuite(it.texte, it.note, it.enchainer, affichage.theme, reduit = affichage.bandeauReduit) }
            }
        }

        val ligne = affichage.ligneCoupure
        if (ligne != null && ligne.modifiable && !enScene) PoigneeCoupure(ligne, session)
    }
}

/** Ce que lit le geste en cours (toujours la dernière valeur, sans relancer la détection). */
private class EtatGestes(
    val affichage: Affichage,
    val liens: List<LienSaut>,
    val reglages: ReglagesAppareil,
    val zonesActives: Boolean,
    val vertical: Boolean,
    val actifs: Boolean,
    val surBarre: () -> Unit,
)

/**
 * Les images des pages, chacune coupée à sa partie visible (rognage, demi-page) et passée par la
 * matrice de couleurs du thème (§12.5) ; la ligne de la demi-page par-dessus. `limites` : un trait fin là
 * où la page s'arrête avant le bord de l'écran.
 */
@Composable
private fun PagesDessinees(affichage: Affichage, encre: Color, limites: Boolean) {
    val fin = with(LocalDensity.current) { 1.dp.toPx() }
    val trait = with(LocalDensity.current) { 2.dp.toPx() }
    val peintures = remember(affichage.theme, affichage.pages.map { it.seuil }) {
        affichage.pages.map { page ->
            Paint().apply {
                ThemesLecture.matrice(affichage.theme, page.seuil ?: ThemesLecture.SEUIL_PAR_DEFAUT)?.let {
                    colorFilter = ColorMatrixColorFilter(it)
                }
            }
        }
    }
    Canvas(Modifier.fillMaxSize().testTag("pages")) {
        drawIntoCanvas { c ->
            val natif = c.nativeCanvas
            affichage.pages.forEachIndexed { i, page ->
                val d = page.affichee.morceau.decoupe
                natif.save()
                natif.clipRect(d.x0.toFloat(), d.y0.toFloat(), d.x1.toFloat(), d.y1.toFloat())
                for (t in page.tuiles) {
                    if (!t.image.isRecycled) natif.drawBitmap(t.image, t.gauche.toFloat(), t.haut.toFloat(), peintures.getOrNull(i))
                }
                natif.restore()
            }
        }
        if (limites) {
            for (page in affichage.pages) {
                val d = page.affichee.rectangleEcran
                val couleur = encre.copy(alpha = 0.35f)
                val place = page.affichee.morceau.place
                if (d.top > fin && place != "bas") drawLine(couleur, Offset(d.left, d.top), Offset(d.right, d.top), fin)
                if (d.bottom < size.height - fin && place != "haut") drawLine(couleur, Offset(d.left, d.bottom), Offset(d.right, d.bottom), fin)
                if (d.left > fin) drawLine(couleur, Offset(d.left, d.top), Offset(d.left, d.bottom), fin)
                if (d.right < size.width - fin) drawLine(couleur, Offset(d.right, d.top), Offset(d.right, d.bottom), fin)
            }
        }
        affichage.ligneCoupure?.let { l ->
            val y = l.y.toFloat()
            drawLine(encre.copy(alpha = 0.6f), Offset(0f, y), Offset(size.width, y), strokeWidth = trait)
        }
    }
}

/** Anthracite et noir : l'encre des annotations devient claire, comme la musique (§8.4, même règle que le web). */
private fun Modifier.inverserSi(inverser: Boolean): Modifier {
    if (!inverser) return this
    val filtre = ColorFilter.colorMatrix(ColorMatrix(ThemesLecture.matriceInversionAnnotations()))
    val peinture = androidx.compose.ui.graphics.Paint().apply { colorFilter = filtre }
    return drawWithContent {
        drawIntoCanvas { c ->
            c.saveLayer(androidx.compose.ui.geometry.Rect(Offset.Zero, size), peinture)
            drawContent()
            c.restore()
        }
    }
}

/** Une page plein écran d'une setlist : titre en gros, motif dessous (Pause, Tacet, Partition manquante…). */
@Composable
private fun PageSpecialeVue(titre: String, motif: String, encre: Color) {
    Column(
        Modifier.fillMaxSize().padding(48.dp).testTag("page-speciale"),
        verticalArrangement = Arrangement.spacedBy(20.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            titre,
            style = MaterialTheme.typography.displaySmall,
            fontWeight = FontWeight.SemiBold,
            color = encre,
            textAlign = TextAlign.Center,
        )
        if (motif.isNotEmpty()) {
            Text(motif, style = MaterialTheme.typography.headlineSmall, color = encre.copy(alpha = 0.75f), textAlign = TextAlign.Center)
        }
    }
}

/** Repère discret en haut à droite : « 3/7 » en setlist, puis « p. 2/5 ». */
@Composable
private fun Repere(affichage: Affichage, encre: Color, modifier: Modifier) {
    val morceaux = listOfNotNull(
        affichage.repere,
        if (affichage.pageLue != null && affichage.nbPages != null) {
            stringResource(R.string.lecture_page_sur, affichage.pageLue, affichage.nbPages)
        } else {
            null
        },
    )
    if (morceaux.isEmpty()) return
    Text(
        morceaux.joinToString(" · "),
        style = MaterialTheme.typography.labelLarge,
        color = encre.copy(alpha = 0.55f),
        modifier = modifier.padding(horizontal = 12.dp, vertical = 6.dp).testTag("repere"),
    )
}

/**
 * « Ensuite : 5/14 Africa – Trompette en Sib 2 », la note, et « → enchaîner » en gros (§12.6). `reduit` :
 * sur un petit téléphone, « → enchaîner » et le morceau tiennent sur une seule ligne basse, pour laisser voir
 * la fin de la page ([Affichage.bandeauReduit]).
 */
@Composable
internal fun BandeauEnsuite(texte: String, note: String?, enchainer: Boolean, theme: ThemeLecture, reduit: Boolean = false) {
    val fond = Color(ThemesLecture.fond(theme))
    val encre = Color(ThemesLecture.encre(theme))
    Column(
        Modifier
            .fillMaxWidth()
            .background(fond)
            .border(BorderStroke(LocalNuancier.current.bordure, encre.copy(alpha = 0.35f)))
            .testTag("bandeau-ensuite")
            .padding(horizontal = 16.dp, vertical = if (reduit && ecranEtroit) 2.dp else 8.dp),
    ) {
        val suivant: @Composable (Modifier) -> Unit = { m ->
            Text(
                texte,
                style = MaterialTheme.typography.titleMedium,
                color = encre,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = m,
            )
        }
        val suite: @Composable () -> Unit = {
            if (enchainer) {
                Text(
                    stringResource(R.string.lecture_enchainer),
                    style = MaterialTheme.typography.headlineMedium,
                    fontWeight = FontWeight.Bold,
                    color = encre,
                )
            }
        }
        if (reduit && ecranEtroit) {
            Text(
                if (enchainer) stringResource(R.string.lecture_enchainer_reduit, texte.removePrefix("Ensuite : ")) else texte,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = if (enchainer) FontWeight.Bold else null,
                color = encre,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        } else if (ecranEtroit) {
            // Téléphone tenu droit : côte à côte, « enchaîner » ne laisserait voir que deux lettres du titre.
            suivant(Modifier)
            suite()
        } else {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                suivant(Modifier.weight(1f, fill = false))
                suite()
            }
        }
        if (!note.isNullOrBlank()) {
            Text(note, style = MaterialTheme.typography.bodyMedium, color = encre.copy(alpha = 0.8f), maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** « ← retour » après un lien de saut, jusqu'au prochain changement de page. */
@Composable
private fun BoutonRetourLien(surClic: () -> Unit, modifier: Modifier) {
    Surface(
        onClick = surClic,
        shape = MaterialTheme.shapes.small,
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.primary,
        border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
        modifier = modifier.heightIn(min = 48.dp).testTag("retour-lien"),
    ) {
        Box(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), contentAlignment = Alignment.Center) {
            Text(stringResource(R.string.lecture_retour_lien), style = MaterialTheme.typography.titleMedium)
        }
    }
}

/**
 * La poignée de la ligne de coupure (demi-page, en répétition) : on la fait glisser, la page se
 * redessine aussitôt, et la coupure est enregistrée dans Partie.pages au lâcher.
 */
@Composable
private fun PoigneeCoupure(ligne: LigneCoupure, session: SessionLecture) {
    val densite = LocalDensity.current
    val taille = 48.dp
    val moitie = with(densite) { (taille / 2).roundToPx() }
    val description = stringResource(R.string.lecture_poignee_coupure)
    val eink = estEink
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.TopCenter) {
        Box(
            Modifier
                .offset { IntOffset(0, ligne.y.roundToInt() - moitie) }
                .size(width = taille * 2, height = taille)
                .semantics { contentDescription = description }
                .testTag("poignee-coupure")
                .pointerInput(session) {
                    detectVerticalDragGestures(
                        onDragEnd = { session.enregistrerCoupure() },
                        onDragCancel = { session.enregistrerCoupure() },
                    ) { changement, dy ->
                        changement.consume()
                        val actuelle = session.affichage.value?.ligneCoupure ?: return@detectVerticalDragGestures
                        session.deplacerCoupure(actuelle.coupurePour(actuelle.y + dy))
                    }
                },
            contentAlignment = Alignment.Center,
        ) {
            Surface(
                shape = RoundedCornerShape(50),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
                shadowElevation = if (eink) 0.dp else 2.dp,
            ) {
                Text(
                    "⇕",
                    style = MaterialTheme.typography.titleLarge,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(horizontal = 20.dp, vertical = 2.dp).widthIn(min = 24.dp),
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}
