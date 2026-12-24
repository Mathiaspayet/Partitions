package fr.partitions.lecteur.lecture

import android.graphics.ColorMatrixColorFilter
import android.graphics.Paint
import android.graphics.RectF
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerInputScope
import androidx.compose.ui.input.pointer.PointerType
import androidx.compose.ui.input.pointer.changedToDownIgnoreConsumed
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.SemanticsPropertyKey
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.annotations.CalqueAnnotations
import fr.partitions.lecteur.annotations.ServiceAnnotations
import fr.partitions.lecteur.annotations.TournePages
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.MouvementPince
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.commun.SuiviPince
import fr.partitions.lecteur.commun.ZoomPage
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.tournepage.pedaleDeconnectee
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlin.math.abs
import kotlin.math.max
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
 *
 * `zoomPossible` : deux doigts agrandissent et déplacent la page (§12.5) ; faux en scène et sous un panneau.
 * `hautCache` : hauteur (pixels) de la barre du lecteur quand elle est affichée.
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
    zoomPossible: Boolean = false,
    hautCache: Int = 0,
) {
    val session = controleur.session
    val zoom = remember(session) { ZoomEcran(session) }.apply { continu = !estEink }
    val encre = Color(ThemesLecture.encre(affichage.theme))
    // « En scène, pédale seulement » : si la pédale apprise se déconnecte, le toucher reprend le relais.
    val deconnectee = pedaleDeconnectee()
    val zonesActives = GestesLecture.zonesActives(reglages.zones, enScene, reglages.pedaleSeulementEnScene, deconnectee)
    // Sens des zones (gauche/droite ou haut/bas) : réglage du module tourne-page.
    val sens by remember(controleur) {
        controleur.conteneur.reglages.fluxModule(GestesLecture.CLE_SENS_ZONES, "HORIZONTAL")
    }.collectAsState("HORIZONTAL")
    val etatGestes by rememberUpdatedState(
        EtatGestes(affichage, liens, reglages, zonesActives, GestesLecture.vertical(sens), gestesActifs, surBarre, zoomPossible, annote),
    )
    val pente = LocalViewConfiguration.current.touchSlop

    // Page agrandie : ce que les barres cachent, pour pouvoir amener la page hors d'elles.
    val annotations = remember(controleur) { ServiceAnnotations.de(controleur.conteneur) }
    val barres by annotations.margesBarres.collectAsState()
    var hauteurBandeau by remember { mutableIntStateOf(0) }
    val marges = MargesZoom(max(hautCache, barres.haut), max(hauteurBandeau, barres.bas), hautGarde = barres.haut)
    SideEffect { session.marges = marges }
    // Quand le doigt écrit, c'est la saisie qui reçoit les touchers et reconnaît la pince.
    if (zoomPossible) {
        DisposableEffect(annotations, zoom) {
            annotations.brancherZoom(zoom)
            onDispose { annotations.brancherZoom(null) }
        }
    }

    Box(
        Modifier
            .fillMaxSize()
            .pointerInput(controleur) { suivrePinces(zoom, { annotations.contactLarge }) { etatGestes } }
            .pointerInput(controleur, pente) {
                awaitEachGesture {
                    val appui = awaitFirstDown(requireUnconsumed = false)
                    val g = etatGestes
                    // Stylet seulement (A2) : le stylet écrit, il ne tourne jamais la page.
                    val stylet = appui.type == PointerType.Stylus || appui.type == PointerType.Eraser
                    var pris = appui.isConsumed || !g.actifs || (stylet && g.reglages.styletSeulement) || annotations.contactLarge
                    val depart = appui.position
                    var fin = depart
                    var glisse = false // la page agrandie suit le doigt…
                    var pince = false // … jusqu'à ce qu'un second en fasse une pince, qui s'en charge
                    while (true) {
                        val evenement = awaitPointerEvent(PointerEventPass.Main)
                        val doigt = evenement.changes.firstOrNull { it.id == appui.id } ?: break
                        if (doigt.isConsumed || evenement.changes.size > 1) pris = true
                        if (doigt.isConsumed) pince = true
                        val pas = doigt.position - fin
                        if (!pris && g.zoomPossible && !g.affichage.zoom.entier) {
                            if (glisse) {
                                zoom.bouger(MouvementPince(doigt.position.x, doigt.position.y, pas.x, pas.y, 1f))
                                doigt.consume()
                            } else {
                                glisse = (doigt.position - depart).getDistance() >= pente
                            }
                        }
                        fin = doigt.position
                        if (!doigt.pressed) break
                    }
                    if (glisse && !pince) zoom.finir()
                    if (pris || glisse) return@awaitEachGesture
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

        affichage.speciale?.let { PageSpecialeVue(it.titre, it.motif, affichage.theme) }

        if (!annote) Repere(affichage, Modifier.align(Alignment.TopEnd))

        Column(Modifier.align(Alignment.BottomStart).fillMaxWidth()) {
            if (!affichage.zoom.entier) {
                // Au-dessus des outils d'annotation quand ils sont en bas.
                val sousElle = with(LocalDensity.current) { max(0, barres.bas - hauteurBandeau).toDp() }
                val place = Modifier.align(Alignment.CenterHorizontally).padding(bottom = sousElle + 8.dp)
                ApparenceDeLaPage(affichage.theme) { PastilleZoom(affichage.zoom, session::pageEntiere, annotations, place) }
            }
            if (affichage.retourLien) {
                ApparenceDeLaPage(affichage.theme) {
                    BoutonRetourLien(
                        surClic = { controleur.commande(ActionLecture.RETOUR, SourceCommande.INTERFACE) },
                        modifier = Modifier.padding(start = 12.dp, bottom = 12.dp),
                    )
                }
            }
            Box(Modifier.onSizeChanged { hauteurBandeau = it.height }) {
                if (bandeauVisible) {
                    affichage.bandeau?.let { BandeauEnsuite(it.texte, it.note, it.enchainer, affichage.theme, reduit = affichage.bandeauReduit) }
                }
            }
        }

        val ligne = affichage.ligneCoupure
        // Page agrandie, la ligne n'est à l'écran que si l'on voit un peu des deux pages qu'elle sépare.
        val ligneVisible = affichage.pages.all { it.affichee.morceau.decoupe.hauteur > 0.0 }
        if (ligne != null && ligne.modifiable && !enScene && ligneVisible) ApparenceDeLaPage(affichage.theme) { PoigneeCoupure(ligne, session) }
    }
}

/** Faux pendant qu'une image étirée attend d'être remplacée par la page redessinée (pour les tests). */
internal val PagesNettes = SemanticsPropertyKey<Boolean>("PagesNettes")

/** Ce que lit le geste en cours (toujours la dernière valeur, sans relancer la détection). */
private class EtatGestes(
    val affichage: Affichage,
    val liens: List<LienSaut>,
    val reglages: ReglagesAppareil,
    val zonesActives: Boolean,
    val vertical: Boolean,
    val actifs: Boolean,
    val surBarre: () -> Unit,
    val zoomPossible: Boolean,
    val annote: Boolean,
)

/** Une pince ou un glissement → la session. `continu` faux (liseuse) : rien ne bouge avant que les doigts se lèvent. */
private class ZoomEcran(private val session: SessionLecture) : ZoomPage {
    var continu = true

    override fun bouger(mouvement: MouvementPince) = with(mouvement) {
        session.zoomer(facteur.toDouble(), x.toDouble(), y.toDouble(), dx.toDouble(), dy.toDouble(), montrer = continu)
    }

    override fun finir() = session.finirZoom()

    override fun annuler() = if (continu) session.finirZoom() else session.abandonnerZoom()
}

/**
 * Deux doigts sur la page l'agrandissent et la déplacent. Lus avant tout ce qui est posé dessus (gomme,
 * texte, symboles, liens) et avant les gestes du lecteur : une pince leur prend tous les touchers, rien n'est
 * posé ni tourné. Elle n'interrompt pas un tracé déjà commencé avec un outil. Le stylet n'en fait jamais.
 */
private suspend fun PointerInputScope.suivrePinces(zoom: ZoomPage, large: () -> Boolean, etat: () -> EtatGestes) = awaitEachGesture {
    val suivi = SuiviPince(density)
    var stylet = false
    do {
        val evenement = awaitPointerEvent(PointerEventPass.Initial)
        val g = etat()
        var prise = suivi.enCours
        if (evenement.changes.any { it.type == PointerType.Stylus || it.type == PointerType.Eraser }) stylet = true
        val (nouveaux, connus) = evenement.changes.partition { it.changedToDownIgnoreConsumed() }
        for (c in connus) {
            if (c.pressed) suivi.suivre(c.id.value, c.position.x, c.position.y, c.uptimeMillis) else suivi.lever(c.id.value)
        }
        for (c in nouveaux) suivi.poser(c.id.value, c.position.x, c.position.y, c.uptimeMillis, size.width.toFloat(), large = large())
        if (stylet || !g.zoomPossible) {
            when {
                !prise -> Unit
                stylet -> zoom.annuler() // c'était la main
                else -> zoom.finir()
            }
            suivi.oublier()
        } else {
            when {
                suivi.reconnaitre() -> prise = true
                // Avec un outil, le doigt trace ; sinon, page agrandie, il la déplace, même si un pouce tient l'appareil.
                g.annote && !g.reglages.styletSeulement -> if (suivi.trace()) suivi.tiennent()
                !g.affichage.zoom.entier && suivi.reconnaitreGlissement() -> prise = true
            }
            suivi.mouvement()?.let(zoom::bouger)
            if (prise && !suivi.enCours) zoom.finir()
        }
        if (prise) evenement.changes.forEach { it.consume() }
    } while (evenement.changes.any { it.pressed })
}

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
    val place = remember { RectF() }
    val nette = affichage.pages.all { page -> page.tuiles.all { it.echelle == 1f } }
    Canvas(Modifier.fillMaxSize().testTag("pages").semantics { set(PagesNettes, nette) }) {
        drawIntoCanvas { c ->
            val natif = c.nativeCanvas
            affichage.pages.forEachIndexed { i, page ->
                val d = page.affichee.morceau.decoupe
                natif.save()
                natif.clipRect(d.x0.toFloat(), d.y0.toFloat(), d.x1.toFloat(), d.y1.toFloat())
                for (t in page.tuiles) {
                    if (t.image.isRecycled) continue
                    val peinture = peintures.getOrNull(i)
                    if (t.echelle == 1f) {
                        natif.drawBitmap(t.image, t.gauche, t.haut, peinture)
                    } else {
                        // Étirée le temps du geste ; l'image nette arrive quand les doigts se lèvent.
                        peinture?.isFilterBitmap = true
                        place.set(t.gauche, t.haut, t.gauche + t.image.width * t.echelle, t.haut + t.image.height * t.echelle)
                        natif.drawBitmap(t.image, null, place, peinture)
                    }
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
private fun PageSpecialeVue(titre: String, motif: String, theme: ThemeLecture) {
    Column(
        Modifier.fillMaxSize().padding(48.dp).testTag("page-speciale"),
        verticalArrangement = Arrangement.spacedBy(20.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            titre,
            style = MaterialTheme.typography.displaySmall,
            fontWeight = Graisses.FORT,
            color = Color(ThemesLecture.encre(theme)),
            textAlign = TextAlign.Center,
        )
        if (motif.isNotEmpty()) {
            Text(motif, style = MaterialTheme.typography.headlineSmall, color = encreAttenuee(theme, 0.75f), textAlign = TextAlign.Center)
        }
    }
}

/** Repère discret en haut à droite : « 3/7 » en setlist, puis « p. 2/5 ». */
@Composable
private fun Repere(affichage: Affichage, modifier: Modifier) {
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
        style = MaterialTheme.typography.labelLarge.chiffres,
        color = encreAttenuee(affichage.theme, 0.6f),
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
    val encre = Color(ThemesLecture.encre(theme))
    val trait = if (estEink) encre else encre.copy(alpha = 0.3f)
    val epaisseur = LocalNuancier.current.bordure
    Column(
        Modifier
            .fillMaxWidth()
            .background(Color(ThemesLecture.fond(theme)))
            // Un trait le sépare de la page ; il touche déjà les trois autres bords.
            .drawBehind { drawRect(trait, size = Size(size.width, epaisseur.toPx())) }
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
                    fontWeight = Graisses.ACTIF,
                    color = encre,
                )
            }
        }
        if (reduit && ecranEtroit) {
            Text(
                if (enchainer) stringResource(R.string.lecture_enchainer_reduit, texte.removePrefix("Ensuite : ")) else texte,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = if (enchainer) Graisses.ACTIF else null,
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
            Text(note, style = MaterialTheme.typography.bodyMedium, color = encreAttenuee(theme, 0.8f), maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

/**
 * « 150 % · Page entière » : visible seulement quand la page est agrandie, un toucher la remet entière. Elle
 * est déclarée à la saisie au stylet : on peut la toucher pendant qu'on écrit.
 */
@Composable
private fun PastilleZoom(zoom: Zoom, surClic: () -> Unit, annotations: ServiceAnnotations, modifier: Modifier) {
    val cle = remember { Any() }
    DisposableEffect(annotations, cle) { onDispose { annotations.declarerExclusion(cle, null) } }
    Surface(
        onClick = surClic,
        shape = LocalFormes.current.puce,
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.primary,
        border = BorderStroke(LocalNuancier.current.bordure, LocalNuancier.current.bordFort),
        modifier = modifier
            .onGloballyPositioned { c -> c.boundsInRoot().let { annotations.declarerExclusion(cle, RectF(it.left, it.top, it.right, it.bottom)) } }
            .heightIn(min = 48.dp)
            .testTag("pastille-zoom"),
    ) {
        Box(Modifier.padding(horizontal = 18.dp), contentAlignment = Alignment.Center) {
            Text(stringResource(R.string.lecture_zoom_pastille, zoom.pourcent), style = MaterialTheme.typography.labelLarge.chiffres)
        }
    }
}

/** « ← retour » après un lien de saut, jusqu'au prochain changement de page. */
@Composable
private fun BoutonRetourLien(surClic: () -> Unit, modifier: Modifier) {
    Surface(
        onClick = surClic,
        shape = LocalFormes.current.bouton,
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.primary,
        border = BorderStroke(LocalNuancier.current.bordure, LocalNuancier.current.bordFort),
        modifier = modifier.heightIn(min = 48.dp).testTag("retour-lien"),
    ) {
        Box(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), contentAlignment = Alignment.Center) {
            Text(stringResource(R.string.lecture_retour_lien), style = MaterialTheme.typography.titleSmall)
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
                shape = LocalFormes.current.puce,
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(LocalNuancier.current.bordure, LocalNuancier.current.bordFort),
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
