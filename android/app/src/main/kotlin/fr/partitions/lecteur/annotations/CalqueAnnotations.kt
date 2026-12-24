package fr.partitions.lecteur.annotations

import android.graphics.Color
import android.graphics.PointF
import android.graphics.RectF
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.key
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.AwaitPointerEventScope
import androidx.compose.ui.input.pointer.PointerId
import androidx.compose.ui.input.pointer.PointerType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.changedToUpIgnoreConsumed
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.SemanticsPropertyKey
import androidx.compose.ui.semantics.SemanticsPropertyReceiver
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.noyau.geometrie.Point
import kotlinx.coroutines.launch
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Pour les tests : la fabrique de la saisie au stylet (null : celle de l'appareil, `conteneur.nouvelleSaisie()`). */
val LocalFabriqueSaisie = staticCompositionLocalOf<(() -> SaisieEncre)?> { null }

/** Les annotations de l'autre compte sont plus pâles (lecture seule, A3). */
const val ATTENUATION_AUTRE_COMPTE = 0.45f

/**
 * Tourner la page sans quitter les outils (§12.8) : quand le doigt écrit, il ne tourne plus les pages ; la
 * barre d'outils montre alors « ‹ » et « › ». Donné par le lecteur ; null : pas de boutons.
 */
class TournePages(val precedente: Boolean, val suivante: Boolean, val tourner: (ActionLecture) -> Unit)

/** Hauteur de la bande où Android laisse à l'appli les gestes partis des bords (sa limite, par bord). */
private val HAUTEUR_BORDS = 200.dp

/** Hauteur de la ligne des commandes de la barre (boutons de 48 dp et marges). */
private val HAUTEUR_COMMANDES = 64.dp

/** Nombre d'annotations dessinées par un calque (lu par les tests ; utile aussi à l'accessibilité). */
val NombreAnnotations = SemanticsPropertyKey<Int>("NombreAnnotations")
var SemanticsPropertyReceiver.nombreAnnotations by NombreAnnotations

/** Le tracé en cours d'un outil du calque (gomme, lasso, rectangle de lien). */
private enum class Trace { AUCUNE, GOMME, LASSO, LIEN }

/** Une annotation telle que le calque la dessine : à moi (modifiable) ou à l'autre compte (pâle). */
internal data class AnnotationVisible(val annotation: AnnotationLocale, val mienne: Boolean)

/**
 * Ce que le calque dessine pour une page : mes annotations, celles de l'autre compte si le réglage les
 * montre (pâles, dessous), et l'aperçu des écritures pas encore revenues de la base. Les surligneurs
 * passent sous le reste (on lit la musique à travers).
 */
internal fun annotationsVisibles(
    toutes: List<AnnotationLocale>,
    apercu: Apercu,
    page: PageAffichee,
    moi: String?,
    autreCompte: Boolean,
): List<AnnotationVisible> {
    val connues = toutes.mapTo(HashSet()) { it.uuid }
    val base = toutes.filter { it.page == page.page && it.partie == page.partie && it.uuid !in apercu.masquees }
        .map { a -> apercu.remplacements[a.uuid]?.let { a.copy(dessin = it) } ?: a }
    val ajouts = apercu.ajouts.values.filter { it.partie == page.partie && it.page == page.page && it.uuid !in connues }
    val visibles = (base + ajouts).mapNotNull { a ->
        val mienne = moi != null && a.utilisateur == moi
        if (mienne || autreCompte) AnnotationVisible(a, mienne) else null
    }
    return visibles.sortedWith(compareBy({ it.mienne }, { if (it.annotation.type == "surligneur") 0 else 1 }))
}

/**
 * Le calque d'annotations posé par le lecteur sur chaque page affichée (A1 à A3, §5.5, §12.8).
 *
 * Contrat avec le lecteur : le calque occupe toute la vue de lecture (même origine que les positions
 * de [PageAffichee]) ; il dessine les annotations de la page, rognées à sa partie visible, et :
 * - outil « Annoter » fermé : il ne prend AUCUN toucher (le lecteur tourne les pages, suit les liens) ;
 * - stylo, surligneur : la saisie au stylet (Onyx ou Jetpack Ink) prend la main sur la page ;
 * - gomme, sélection, texte, symboles, lien : le calque prend les touchers de la page ; en mode
 *   « stylet seulement » (A2), le doigt reste au lecteur. Un toucher pris est « consommé » : les
 *   gestes du lecteur sont posés sur la boîte qui contient pages et calques (un parent du calque,
 *   qui reçoit les touchers après lui) et ignorent les touchers consommés, comme le font
 *   `detectTapGestures` et `detectDragGestures`.
 * `verrouille` (et le mode scène) : dessin seul, aucun outil, aucune barre (§12.10).
 *
 * La barre d'outils et la proposition de reprise (§12.11) sont affichées par UN des calques de
 * l'écran (le plus à gauche), sauf si le lecteur place lui-même [BarreAnnotations]. La barre est en
 * haut ou en bas (bouton « Barre en bas »), et passe à l'opposé d'un formulaire ouvert. Sur un téléphone
 * tenu droit, la page est au milieu de l'écran : la barre se partage entre le blanc du haut (commandes) et
 * celui du bas (outils), pour ne rien cacher de la musique.
 */
@Composable
fun CalqueAnnotations(page: PageAffichee, modifier: Modifier = Modifier, verrouille: Boolean = false, pages: TournePages? = null) {
    val conteneur = LocalConteneur.current
    val service = remember(conteneur) { ServiceAnnotations.de(conteneur) }
    val vue = LocalView.current
    val contexte = LocalContext.current
    val densite = LocalDensity.current
    val fabrique = LocalFabriqueSaisie.current
    val cle = remember { Any() }

    val reglages by conteneur.reglagesActuels.collectAsState()
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val bloque = verrouille || enScene
    val eink = reglages.profilEcran == ProfilEcran.EINK
    // Lus une fois pour toute la partie (et gardés quand la page tourne) : le calque d'une nouvelle page a
    // ses annotations dès sa première image, jamais la page nue puis ses annotations (§12.9).
    val lecture = remember(service, page.partie) { service.lecture(page.partie) }
    val lu = key(lecture) { lecture.collectAsState() }.value
    val moi = lu?.moi
    val toutes = lu?.annotations ?: emptyList()
    val apercu by service.apercu.collectAsState()
    val choix by service.choix.collectAsState()
    val selection by service.selection.collectAsState()
    val demande by service.demande.collectAsState()
    val hote by service.hote.collectAsState()
    val barresExternes by service.barresExternes.collectAsState()
    val hotesReprise by service.hotesReprise.collectAsState()
    // Lus dès que la page est là, avant qu'on annote : la barre s'ouvre complète, et ses deux moitiés ensemble.
    val comptes by service.comptes.collectAsState()

    val peintre = remember(contexte, eink) { Peintre(contexte.assets, PoliceAnnotations.charger(contexte.assets), eink) }
    val visibles = remember(toutes, apercu, page, moi, reglages.annotationsAutreCompte) {
        annotationsVisibles(toutes, apercu, page, moi, reglages.annotationsAutreCompte)
    }

    // --- Tracés en cours (gomme, lasso, rectangle de lien, glissement d'une sélection) ---
    var trace by remember { mutableStateOf<List<Offset>>(emptyList()) }
    var typeTrace by remember { mutableStateOf(Trace.AUCUNE) }
    var gommees by remember { mutableStateOf<Set<String>>(emptySet()) }
    var glissement by remember { mutableStateOf<Point?>(null) }

    // --- Inscription auprès du service (saisie au stylet, barre d'outils) ---
    var origine by remember { mutableStateOf<Offset?>(null) }
    var hauteurVue by remember { mutableIntStateOf(0) }
    origine?.let { o ->
        SideEffect { service.inscrire(cle, vue, page, PointF(o.x, o.y), bloque, fabrique) }
    }
    DisposableEffect(service, cle) { onDispose { service.desinscrire(cle) } }

    val rect = page.rectangleEcran
    val marge = with(densite) { 8.dp.toPx() }
    val emprise = remember(selection, visibles, page) {
        service.empriseSelection(page, visibles.map { it.annotation })?.let { b ->
            val a = page.versEcran(Point(b.x0, b.y0))
            val c = page.versEcran(Point(b.x1, b.y1))
            RectF(min(a.x, c.x).toFloat() - marge, min(a.y, c.y).toFloat() - marge, max(a.x, c.x).toFloat() + marge, max(a.y, c.y).toFloat() + marge)
        }
    }

    // Barre intégrée : en haut ou en bas (choix de la personne), et à l'opposé du formulaire ouvert
    // (texte, lien) pour ne pas cacher l'endroit visé.
    // Sans choix : en haut, sauf sur un téléphone tenu droit, où la page laisse libre le bas de l'écran.
    val positionParDefaut = if (ecranEtroit && !ecranBas) "bas" else "haut"
    val positionChoisie by remember(conteneur) { conteneur.reglages.fluxModule(ServiceAnnotations.CLE_BARRE, "") }.collectAsState(initial = "")
    val positionBarre = positionChoisie.ifEmpty { positionParDefaut }
    val blancEnHaut by service.blancEnHaut.collectAsState()
    val partagee = ecranEtroit && !ecranBas && positionBarre == "bas" && choix.outil != Outil.AUCUN && demande == null &&
        blancEnHaut >= with(densite) { HAUTEUR_COMMANDES.toPx() }
    val barreEnBas = run {
        val o = origine
        val y = if (demande != null && o != null) service.ordonneeDemande() else null
        if (y != null && hauteurVue > 0) y - o!!.y < hauteurVue / 2f else positionBarre == "bas"
    }

    Box(
        modifier.onGloballyPositioned {
            origine = it.positionInRoot()
            hauteurVue = it.size.height
        },
    ) {
        Canvas(Modifier.fillMaxSize().testTag("calque-annotations").semantics { nombreAnnotations = visibles.count { it.annotation.uuid !in gommees } }) {
            drawIntoCanvas { c ->
                val n = c.nativeCanvas
                n.save()
                n.clipRect(rect)
                val (gdx, gdy) = glissement?.let { it.x to it.y } ?: (0.0 to 0.0)
                for (v in visibles) {
                    val a = v.annotation
                    if (a.uuid in gommees) continue
                    val deplacee = selection?.uuids?.contains(a.uuid) == true && glissement != null
                    peintre.dessiner(
                        n, a.type, a.dessin, page,
                        attenuation = if (v.mienne) 1f else ATTENUATION_AUTRE_COMPTE,
                        dx = if (deplacee) gdx else 0.0,
                        dy = if (deplacee) gdy else 0.0,
                    )
                }
                val trait = max(1.5f, densite.density * 1.5f)
                val gris = if (eink) Color.BLACK else Peintre.BLEU_LIEN
                // Cadre de la sélection (suit le glissement).
                emprise?.let { e ->
                    val r = RectF(e)
                    glissement?.let { g ->
                        val o = page.versEcran(Point(0.0, 0.0))
                        val d = page.versEcran(Point(g.x, g.y))
                        r.offset((d.x - o.x).toFloat(), (d.y - o.y).toFloat())
                    }
                    peintre.dessinerCadre(n, r, gris, trait)
                }
                // Gomme, lasso, rectangle de lien en cours.
                val points = trace.map { PointF(it.x, it.y) }
                when (typeTrace) {
                    Trace.GOMME -> points.lastOrNull()?.let { p ->
                        peintre.dessinerTrace(n, points, gris, trait, pointilles = false)
                        val rayon = service.rayonGomme(page) * Conversion.pixelsParLargeur(page)
                        peintre.dessinerCadre(n, RectF(p.x - rayon.toFloat(), p.y - rayon.toFloat(), p.x + rayon.toFloat(), p.y + rayon.toFloat()), gris, trait)
                    }
                    Trace.LASSO -> peintre.dessinerTrace(n, points, gris, trait, pointilles = true, fermer = true)
                    Trace.LIEN -> if (points.size >= 2) {
                        val a = points.first()
                        val b = points.last()
                        peintre.dessinerCadre(n, RectF(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)), gris, trait)
                    }
                    Trace.AUCUNE -> Unit
                }
                // Emplacement du texte ou du lien en cours de saisie dans le formulaire.
                when (val d = demande) {
                    is Demande.Texte -> if (d.partie == page.partie && d.page == page.page) {
                        val p = page.versEcran(Point(d.x, d.y))
                        val h = (d.taille * Conversion.pixelsParLargeur(page)).toFloat()
                        peintre.dessinerCadre(n, RectF(p.x.toFloat(), p.y.toFloat(), p.x.toFloat() + 6 * h, p.y.toFloat() + h), gris, trait)
                    }
                    is Demande.Lien -> if (d.partie == page.partie && d.page == page.page) {
                        val a = page.versEcran(Point(d.x, d.y))
                        val b = page.versEcran(Point(d.x + d.largeur, d.y + d.hauteur))
                        peintre.dessinerCadre(n, RectF(min(a.x, b.x).toFloat(), min(a.y, b.y).toFloat(), max(a.x, b.x).toFloat(), max(a.y, b.y).toFloat()), gris, trait)
                    }
                    null -> Unit
                }
                n.restore()
            }
        }

        // --- Les touchers des outils du calque, sur la partie visible de la page ---
        val outilsCalque = !bloque && choix.outil != Outil.AUCUN && demande == null
        if (outilsCalque && rect.width() > 0 && rect.height() > 0) {
            val choixActuel by rememberUpdatedState(choix)
            val visiblesActuelles by rememberUpdatedState(visibles)
            val moiActuel by rememberUpdatedState(moi)
            val styletSeulement by rememberUpdatedState(reglages.styletSeulement)
            val empriseActuelle by rememberUpdatedState(emprise)
            val pageActuelle by rememberUpdatedState(page)
            val portee = conteneur.portee
            val seuil = with(densite) { 8.dp.toPx() }
            val taillePage = with(densite) { androidx.compose.ui.unit.DpSize(rect.width().toDp(), rect.height().toDp()) }
            Box(
                Modifier
                    .offset { IntOffset(rect.left.roundToInt(), rect.top.roundToInt()) }
                    .size(taillePage)
                    .testTag("calque-entree")
                    .pointerInput(service) {
                        awaitEachGesture {
                            val down = awaitFirstDown()
                            val p = pageActuelle
                            val decalage = Offset(p.rectangleEcran.left, p.rectangleEcran.top)
                            val outil = if (down.type == PointerType.Eraser) Outil.GOMME else choixActuel.outil
                            // Le doigt en mode « stylet seulement », et les outils d'encre (pris par la
                            // saisie au stylet), ne sont pas pour le calque : on laisse passer.
                            if (down.type == PointerType.Touch && styletSeulement) return@awaitEachGesture
                            if (outil == Outil.AUCUN || outil.encre) return@awaitEachGesture
                            down.consume()
                            val o = origine ?: Offset.Zero
                            val x = down.position.x + decalage.x + o.x
                            val bords = bordsDuRetour(vue)
                            service.gesteVu(
                                down.position.y + decalage.y + o.y,
                                auBord = bords != null && (x < bords.left || x > vue.width - bords.right),
                            )
                            val depart = down.position + decalage
                            val annotations = visiblesActuelles.map { it.annotation }
                            when (outil) {
                                Outil.GOMME -> {
                                    var points = listOf(depart)
                                    typeTrace = Trace.GOMME
                                    trace = points
                                    gommees = service.toucheesParGomme(p, annotations, moiActuel, listOf(PointF(depart.x, depart.y))).toSet()
                                    val fin = suivre(down.id) { pos ->
                                        val q = pos + decalage
                                        val avant = points.last()
                                        points = points + q
                                        trace = points
                                        gommees = gommees + service.toucheesParGomme(p, annotations, moiActuel, listOf(PointF(avant.x, avant.y), PointF(q.x, q.y)))
                                    }
                                    typeTrace = Trace.AUCUNE
                                    trace = emptyList()
                                    val ids = gommees
                                    if (fin == null || ids.isEmpty()) {
                                        gommees = emptySet()
                                    } else {
                                        portee.launch {
                                            service.supprimer(ids, annotations)
                                            gommees = emptySet()
                                        }
                                    }
                                }
                                Outil.SELECTION -> {
                                    val cadre = empriseActuelle
                                    if (cadre != null && cadre.contains(depart.x, depart.y)) {
                                        // Glisser la sélection.
                                        val a = p.versRepere(depart.x, depart.y)
                                        var dernier = depart
                                        val fin = suivre(down.id) { pos ->
                                            dernier = pos + decalage
                                            val b = p.versRepere(dernier.x, dernier.y)
                                            glissement = Point(b.x - a.x, b.y - a.y)
                                        }
                                        val b = p.versRepere(dernier.x, dernier.y)
                                        if (fin != null && (dernier - depart).getDistance() > seuil) {
                                            portee.launch {
                                                service.deplacerSelection(p, b.x - a.x, b.y - a.y)
                                                glissement = null
                                            }
                                        } else {
                                            glissement = null
                                        }
                                    } else {
                                        var points = listOf(depart)
                                        typeTrace = Trace.LASSO
                                        trace = points
                                        val fin = suivre(down.id) { pos ->
                                            points = points + (pos + decalage)
                                            trace = points
                                        }
                                        typeTrace = Trace.AUCUNE
                                        trace = emptyList()
                                        val etendue = points.maxOf { (it - depart).getDistance() }
                                        if (fin != null && points.size >= 3 && etendue > seuil) {
                                            val lasso = points.map { PointF(it.x, it.y) }
                                            portee.launch { service.selectionnerLasso(p, lasso) }
                                        } else if (fin != null) {
                                            service.effacerSelection()
                                        }
                                    }
                                }
                                Outil.TEXTE, Outil.SYMBOLE -> {
                                    var bouge = false
                                    val fin = suivre(down.id) { pos -> if ((pos - down.position).getDistance() > seuil) bouge = true }
                                    if (fin != null && !bouge) {
                                        if (outil == Outil.TEXTE) {
                                            service.demanderTexte(p, depart.x, depart.y, annotations, moiActuel)
                                        } else {
                                            portee.launch { service.poserSymbole(p, depart.x, depart.y) }
                                        }
                                    }
                                }
                                Outil.LIEN -> {
                                    var dernier = depart
                                    typeTrace = Trace.LIEN
                                    trace = listOf(depart, depart)
                                    val fin = suivre(down.id) { pos ->
                                        dernier = pos + decalage
                                        trace = listOf(depart, dernier)
                                    }
                                    typeTrace = Trace.AUCUNE
                                    trace = emptyList()
                                    if (fin != null) {
                                        val r = RectF(min(depart.x, dernier.x), min(depart.y, dernier.y), max(depart.x, dernier.x), max(depart.y, dernier.y))
                                        if (r.width() > 3 * seuil && r.height() > 2 * seuil) {
                                            portee.launch { service.demanderLien(p, r) }
                                        } else if (r.width() <= seuil && r.height() <= seuil) {
                                            // Un toucher sur un de mes liens : le modifier.
                                            val lien = Liens.aLaPosition(annotations, p, depart.x, depart.y, moiActuel, autreCompte = false)
                                            val a = lien?.let { l -> annotations.firstOrNull { it.uuid == l.uuid } }
                                            if (a != null) portee.launch { service.modifierLien(p, a) }
                                        }
                                    }
                                }
                                else -> Unit
                            }
                        }
                    },
            )
        }

        // --- Bords réservés (§12.8) : un trait qui part du bord n'est pas le geste « retour » d'Android ---
        // Android n'accorde que 200 dp par bord : la bande suit l'endroit où la personne écrit.
        if (outilsCalque && hote === cle && hauteurVue > 0) {
            val dernierGeste by service.dernierGeste.collectAsState()
            val bande = min(with(densite) { HAUTEUR_BORDS.toPx() }, hauteurVue.toFloat())
            val milieu = dernierGeste?.minus(origine?.y ?: 0f) ?: rect.centerY()
            val haut = (milieu - bande / 2).coerceIn(0f, hauteurVue - bande)
            Box(
                Modifier.offset { IntOffset(0, haut.roundToInt()) }.fillMaxWidth()
                    .height(with(densite) { bande.toDp() }).systemGestureExclusion(),
            )
        }

        // --- Barre d'outils intégrée et proposition de reprise (un seul calque de l'écran) ---
        if (!bloque && hote === cle && barresExternes == 0) {
            if (partagee) {
                BarreAnnotationsInterne(Modifier.align(Alignment.TopCenter).fillMaxWidth(), enBas = true, part = PartBarre.COMMANDES, pages = pages, comptes = comptes)
                BarreAnnotationsInterne(Modifier.align(Alignment.BottomCenter).fillMaxWidth(), enBas = true, part = PartBarre.OUTILS, comptes = comptes)
            } else {
                BarreAnnotationsInterne(
                    Modifier.align(if (barreEnBas) Alignment.BottomCenter else Alignment.TopCenter).fillMaxWidth(), enBas = barreEnBas, pages = pages, comptes = comptes,
                )
            }
        }
        if (!bloque && hotesReprise[page.partie] === cle) {
            val sousLesCommandes = if (partagee) HAUTEUR_COMMANDES else 0.dp
            PropositionReprise(
                page.partie,
                Modifier.align(if (barreEnBas) Alignment.TopCenter else Alignment.BottomCenter).padding(top = sousLesCommandes).padding(16.dp),
            )
        }
    }
}

/**
 * Suit un doigt (ou un stylet) jusqu'à ce qu'il se lève, en consommant ses mouvements. Renvoie sa
 * dernière position, ou null si le geste a été interrompu (annulation, ou second doigt : la pince du lecteur,
 * qui lit les touchers avant le calque et les consomme).
 */
private suspend fun AwaitPointerEventScope.suivre(id: PointerId, mouvement: (Offset) -> Unit): Offset? {
    while (true) {
        val evenement = awaitPointerEvent()
        val change = evenement.changes.firstOrNull { it.id == id } ?: return null
        if (change.isConsumed) return null
        if (change.changedToUpIgnoreConsumed()) {
            change.consume()
            return change.position
        }
        if (!change.pressed) return null
        if (change.positionChange() != Offset.Zero) mouvement(change.position)
        change.consume()
    }
}
