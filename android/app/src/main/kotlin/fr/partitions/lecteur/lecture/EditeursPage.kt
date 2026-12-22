package fr.partitions.lecteur.lecture

import android.graphics.Bitmap
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.geometrie.Boite
import fr.partitions.noyau.geometrie.Geometrie
import fr.partitions.noyau.geometrie.PageAPlacer
import fr.partitions.noyau.geometrie.Placement
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.regles.OrdreLecture
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.CancellationException

/**
 * Le rognage manuel d'une page (§5.3), pure géométrie : la page entière est montrée « à l'endroit »
 * (rotation choisie appliquée), le cadre est édité dans le repère de lecture, puis ramené dans le
 * repère des annotations pour être enregistré dans Partie.pages[i].rognage.
 */
object CadreRognage {
    /** Taille minimale du cadre (fraction de la page) : une page ne disparaît jamais. */
    const val TAILLE_MIN = 0.05

    /** Le cadre de départ, dans le repère de lecture : le rognage choisi, sinon l'automatique, sinon la page. */
    fun depart(rognage: List<Double>?, rognageAuto: List<Double>?, rotation: Int): Boite =
        Geometrie.boiteVersLecture(Geometrie.boitePage(rognage, rognageAuto), rotation)

    /** Le rognage à enregistrer (repère des annotations, 4 décimales) pour un cadre du repère de lecture. */
    fun aEnregistrer(cadre: Boite, rotation: Int): List<Double> =
        Geometrie.boiteDepuisLecture(cadre, rotation).liste().map { SessionLecture.arrondir(min(1.0, max(0.0, it))) }

    /** Les bords qu'un doigt posé en (u, v) (repère de lecture) attrape, à `tolerance` près. */
    data class Bords(val gauche: Boolean, val haut: Boolean, val droite: Boolean, val bas: Boolean) {
        val aucun: Boolean get() = !gauche && !haut && !droite && !bas
    }

    fun bordsPres(cadre: Boite, u: Double, v: Double, toleranceU: Double, toleranceV: Double): Bords {
        val dedansV = v >= cadre.y0 - toleranceV && v <= cadre.y1 + toleranceV
        val dedansU = u >= cadre.x0 - toleranceU && u <= cadre.x1 + toleranceU
        val gauche = dedansV && abs(u - cadre.x0) <= toleranceU && abs(u - cadre.x0) <= abs(u - cadre.x1)
        val droite = dedansV && !gauche && abs(u - cadre.x1) <= toleranceU
        val haut = dedansU && abs(v - cadre.y0) <= toleranceV && abs(v - cadre.y0) <= abs(v - cadre.y1)
        val bas = dedansU && !haut && abs(v - cadre.y1) <= toleranceV
        return Bords(gauche, haut, droite, bas)
    }

    /** Déplace les bords attrapés de (du, dv), sans sortir de la page ni passer sous [TAILLE_MIN]. */
    fun deplacer(cadre: Boite, bords: Bords, du: Double, dv: Double): Boite {
        var (x0, y0, x1, y1) = listOf(cadre.x0, cadre.y0, cadre.x1, cadre.y1)
        if (bords.gauche) x0 = (x0 + du).coerceIn(0.0, x1 - TAILLE_MIN)
        if (bords.droite) x1 = (x1 + du).coerceIn(x0 + TAILLE_MIN, 1.0)
        if (bords.haut) y0 = (y0 + dv).coerceIn(0.0, y1 - TAILLE_MIN)
        if (bords.bas) y1 = (y1 + dv).coerceIn(y0 + TAILLE_MIN, 1.0)
        return Boite(x0, y0, x1, y1)
    }
}

/** L'éditeur du rognage d'une page (répétition seulement ; plein écran, sans animation). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun EditeurRognage(edition: EditionPage.Rognage, controleur: ControleurLecture, surFermer: () -> Unit) {
    val affichee = edition.page.affichee
    val numero = affichee.page
    val rotation = affichee.rotation
    val reglage = edition.partie.reglages.getOrNull(numero)
    var cadre by remember(edition) { mutableStateOf(CadreRognage.depart(reglage?.rognage, reglage?.rognageAuto, rotation)) }
    Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.fillMaxSize().testTag("editeur-rognage")) {
        Column(Modifier.fillMaxSize()) {
            val explication: @Composable (Modifier) -> Unit = { m ->
                Column(m) {
                    Text(stringResource(R.string.lecture_rognage_titre, numero + 1), style = MaterialTheme.typography.titleLarge)
                    Text(
                        stringResource(R.string.lecture_rognage_aide),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            val boutons: @Composable () -> Unit = {
                BoutonTexte(stringResource(R.string.lecture_annuler), surFermer)
                BoutonSecondaire(stringResource(R.string.lecture_rognage_auto), {
                    controleur.ecritures.rognage(edition.partie.uuid, numero, null)
                    surFermer()
                })
                BoutonPrincipal(stringResource(R.string.lecture_enregistrer), {
                    controleur.ecritures.rognage(edition.partie.uuid, numero, CadreRognage.aEnregistrer(cadre, rotation))
                    surFermer()
                })
            }
            if (ecranEtroit) {
                Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    explication(Modifier.fillMaxWidth())
                    FlowRow(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) { boutons() }
                }
            } else {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    explication(Modifier.weight(1f))
                    boutons()
                }
            }
            BoxWithConstraints(Modifier.fillMaxWidth().weight(1f).padding(24.dp)) {
                val densite = LocalDensity.current
                val largeur = with(densite) { maxWidth.toPx() }
                val hauteur = with(densite) { maxHeight.toPx() }
                val placement = remember(largeur, hauteur, affichee.tailleRepere, rotation) {
                    Geometrie.mettreEnPage(listOf(PageAPlacer(affichee.tailleRepere, rotation)), Taille(largeur.toDouble(), hauteur.toDouble()), "une_page", true)[0]
                }
                PageAEditer(edition, controleur, placement, cadre) { cadre = it }
            }
        }
    }
}

@Composable
private fun PageAEditer(
    edition: EditionPage.Rognage,
    controleur: ControleurLecture,
    p: Placement,
    cadre: Boite,
    surCadre: (Boite) -> Unit,
) {
    val fichier = edition.partie.fichier ?: return
    val affichee = edition.page.affichee
    val gauche = floor(p.x).toInt()
    val haut = floor(p.y).toInt()
    val largeur = max(1, ceil(p.x + p.largeur).toInt() - gauche)
    val hauteur = max(1, ceil(p.y + p.hauteur).toInt() - haut)
    var image by remember { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(p, fichier) {
        val m = p.matrice
        val tuile = Tuile.de(fichier, affichee.page, listOf(m[0], m[1], m[2], m[3], m[4] - gauche, m[5] - haut), largeur, hauteur)
        image = try {
            RenduPages.pour(controleur.conteneur).imageSeule(tuile)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // Page illisible : le cadre reste utilisable sur fond vide (rien ne plante).
            controleur.conteneur.journal("attention", "Lecteur : page à rogner illisible (${e.message})")
            null
        }
    }
    // L'image appartient à l'éditeur (hors cache) : rendue à la mémoire quand elle est remplacée ou fermée.
    DisposableEffect(image) {
        val actuelle = image
        onDispose { actuelle?.recycle() }
    }
    val cadreActuel by rememberUpdatedState(cadre)
    val tolerance = with(LocalDensity.current) { 32.dp.toPx() }
    val trait = with(LocalDensity.current) { (if (estEink) 3.dp else 2.dp).toPx() }
    val couleurCadre = MaterialTheme.colorScheme.primary
    val voile = if (estEink) Color(0x99AAAAAA) else Color(0x80000000)
    // « image-a-rogner » : repère des tests, posé quand l'image est prête.
    Box(Modifier.fillMaxSize().then(if (image != null) Modifier.testTag("image-a-rogner") else Modifier)) {
        Canvas(
            Modifier
                .fillMaxSize()
                .testTag("page-a-rogner")
                .pointerInput(p) {
                    var bords = CadreRognage.Bords(false, false, false, false)
                    detectDragGestures(
                        onDragStart = { o ->
                            val u = (o.x - p.pageX) / p.pageLargeur
                            val v = (o.y - p.pageY) / p.pageHauteur
                            bords = CadreRognage.bordsPres(cadreActuel, u, v, tolerance / p.pageLargeur, tolerance / p.pageHauteur)
                        },
                    ) { changement, delta ->
                        if (bords.aucun) return@detectDragGestures
                        changement.consume()
                        surCadre(CadreRognage.deplacer(cadreActuel, bords, delta.x / p.pageLargeur, delta.y / p.pageHauteur))
                    }
                },
        ) {
            image?.let { drawImage(it.asImageBitmap(), topLeft = Offset(gauche.toFloat(), haut.toFloat())) }
            val l = (p.pageX + cadre.x0 * p.pageLargeur).toFloat()
            val t = (p.pageY + cadre.y0 * p.pageHauteur).toFloat()
            val r = (p.pageX + cadre.x1 * p.pageLargeur).toFloat()
            val b = (p.pageY + cadre.y1 * p.pageHauteur).toFloat()
            val pl = p.x.toFloat()
            val pt = p.y.toFloat()
            val pr = (p.x + p.largeur).toFloat()
            val pb = (p.y + p.hauteur).toFloat()
            // Ce qui sera caché, voilé ; le cadre gardé, encadré.
            drawRect(voile, Offset(pl, pt), Size(pr - pl, max(0f, t - pt)))
            drawRect(voile, Offset(pl, b), Size(pr - pl, max(0f, pb - b)))
            drawRect(voile, Offset(pl, t), Size(max(0f, l - pl), b - t))
            drawRect(voile, Offset(r, t), Size(max(0f, pr - r), b - t))
            drawRect(couleurCadre, Offset(l, t), Size(r - l, b - t), style = Stroke(trait))
            val poignee = trait * 6
            for ((x, y) in listOf((l + r) / 2 to t, (l + r) / 2 to b, l to (t + b) / 2, r to (t + b) / 2)) {
                drawRect(couleurCadre, Offset(x - poignee / 2, y - poignee / 2), Size(poignee, poignee))
            }
        }
    }
}

/** L'ordre de lecture (§5.3) : « 1-3, 1-2, 4 », lu et vérifié par le noyau. */
@Composable
fun EditeurOrdreLecture(edition: EditionPage.Ordre, controleur: ControleurLecture, surFermer: () -> Unit) {
    var texte by remember(edition) { mutableStateOf(OrdreLecture.ecrire(edition.partie.ordreLecture)) }
    var erreur by remember(edition) { mutableStateOf<String?>(null) }
    Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.fillMaxSize().testTag("editeur-ordre")) {
        Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.TopCenter) {
            Surface(
                shape = MaterialTheme.shapes.small,
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
                modifier = Modifier.widthIn(max = 640.dp),
            ) {
                Column(
                    Modifier.verticalScroll(rememberScrollState()).padding(24.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text(stringResource(R.string.lecture_ordre_titre), style = MaterialTheme.typography.titleLarge)
                    Text(stringResource(R.string.lecture_ordre_aide), style = MaterialTheme.typography.bodyMedium)
                    Text(
                        stringResource(R.string.lecture_ordre_pages, edition.nbPages),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedTextField(
                        value = texte,
                        onValueChange = {
                            texte = it
                            erreur = null
                        },
                        singleLine = true,
                        isError = erreur != null,
                        supportingText = erreur?.let { { Text(it) } },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii),
                        modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp).testTag("champ-ordre"),
                    )
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.End)) {
                        BoutonTexte(stringResource(R.string.lecture_annuler), surFermer)
                        BoutonPrincipal(stringResource(R.string.lecture_enregistrer), {
                            try {
                                val ordre = OrdreLecture.lire(texte, edition.nbPages)
                                controleur.ecritures.ordreLecture(edition.partie.uuid, ordre)
                                surFermer()
                            } catch (e: OrdreLecture.Erreur) {
                                erreur = e.message
                            }
                        })
                    }
                }
            }
        }
    }
}
