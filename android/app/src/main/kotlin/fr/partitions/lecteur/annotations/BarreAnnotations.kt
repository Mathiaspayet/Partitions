package fr.partitions.lecteur.annotations

import android.graphics.RectF
import androidx.activity.compose.BackHandler
import androidx.annotation.DrawableRes
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.PanneauFlottant
import fr.partitions.lecteur.ui.composants.RangeePartagee
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.launch

/** Les outils de la barre, dans l'ordre d'affichage. */
private val OUTILS = listOf(Outil.STYLO, Outil.SURLIGNEUR, Outil.GOMME, Outil.SELECTION, Outil.TEXTE, Outil.SYMBOLE, Outil.LIEN)

/** Hauteurs d'arrivée proposées pour un lien (ordonnée `cible_y` du repère de la page cible). */
private val ARRIVEES = listOf(0.0 to R.string.annotations_lien_haut, 0.35 to R.string.annotations_lien_milieu, 0.65 to R.string.annotations_lien_bas)

@Composable
private fun libelleOutil(outil: Outil): String = stringResource(
    when (outil) {
        Outil.STYLO -> R.string.annotations_outil_stylo
        Outil.SURLIGNEUR -> R.string.annotations_outil_surligneur
        Outil.GOMME -> R.string.annotations_outil_gomme
        Outil.SELECTION -> R.string.annotations_outil_selection
        Outil.TEXTE -> R.string.annotations_outil_texte
        Outil.SYMBOLE -> R.string.annotations_outil_symbole
        Outil.LIEN -> R.string.annotations_outil_lien
        Outil.AUCUN -> R.string.annotations_annoter
    },
)

/** Le dessin d'un outil. */
@DrawableRes
private fun dessinOutil(outil: Outil): Int = when (outil) {
    Outil.SURLIGNEUR -> R.drawable.ic_surligneur
    Outil.GOMME -> R.drawable.ic_gomme
    Outil.SELECTION -> R.drawable.ic_lasso
    Outil.TEXTE -> R.drawable.ic_texte
    Outil.SYMBOLE -> R.drawable.accueil_morceaux
    Outil.LIEN -> R.drawable.ic_lien
    else -> R.drawable.setlists_modifier
}

/**
 * La barre d'annotations, pour un lecteur qui veut la placer lui-même (sinon, le calque d'annotations
 * l'affiche en haut de la vue de lecture). Fermée, c'est un bouton « Annoter » ; ouverte, les outils,
 * « Annuler », « Rétablir », les annotations de l'autre compte et « Terminer », puis les réglages de
 * l'outil (couleurs, épaisseurs, symboles…) ou le formulaire en cours (texte, lien). Elle est déclarée
 * à la saisie au stylet comme zone laissée au doigt (§12.8). Rien en scène (§12.10).
 */
@Composable
fun BarreAnnotations(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val service = remember(conteneur) { ServiceAnnotations.de(conteneur) }
    DisposableEffect(service) {
        service.barreExterne(true)
        onDispose { service.barreExterne(false) }
    }
    BarreAnnotationsInterne(modifier)
}

/** Ce que montre une barre : tout, ou l'une de ses deux moitiés sur un téléphone tenu droit. */
internal enum class PartBarre { TOUTE, COMMANDES, OUTILS }

/**
 * `enBas` : la barre intégrée au calque est en bas de l'écran (null : barre placée par le lecteur,
 * sans bouton pour la déplacer). `part` : une moitié de la barre partagée (téléphone, voir
 * [CalqueAnnotations]). `pages` : de quoi tourner la page quand le doigt écrit. `comptes` : lus par le calque, les mêmes
 * pour les deux moitiés.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun BarreAnnotationsInterne(
    modifier: Modifier = Modifier,
    enBas: Boolean? = null,
    part: PartBarre = PartBarre.TOUTE,
    pages: TournePages? = null,
    comptes: ComptesLus? = ServiceAnnotations.de(LocalConteneur.current).comptes.collectAsState().value,
) {
    val conteneur = LocalConteneur.current
    val service = remember(conteneur) { ServiceAnnotations.de(conteneur) }
    val vue = LocalView.current
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val choix by service.choix.collectAsState()
    val cle = remember { Any() }
    DisposableEffect(service, cle) { onDispose { service.declarerExclusion(cle, null) } }
    if (enScene) return

    val exclusion = Modifier.onGloballyPositioned { c ->
        val b = c.boundsInRoot()
        service.declarerExclusion(cle, RectF(b.left, b.top, b.right, b.bottom))
    }

    if (choix.outil == Outil.AUCUN) {
        if (part == PartBarre.OUTILS) return
        Box(modifier, contentAlignment = if (enBas == true) Alignment.BottomEnd else Alignment.TopEnd) {
            BoutonOutil(
                texte = stringResource(R.string.annotations_annoter),
                choisi = false,
                onClick = { service.choisirOutil(Outil.STYLO) },
                modifier = Modifier.padding(8.dp).then(exclusion).testTag("annoter"),
                encadre = true,
            )
        }
        return
    }

    val annulation by service.annulation.collectAsState()
    val selection by service.selection.collectAsState()
    val demande by service.demande.collectAsState()
    val reglages by conteneur.reglagesActuels.collectAsState()
    // Tant que la base n'a pas répondu (quelques millisecondes), la barre n'est pas affichée : ni « pas
    // encore reliée » (faux pour une tablette reliée), ni des outils auxquels s'ajouterait un instant après
    // le bouton de l'autre compte. Sur une liseuse, chaque changement est un rafraîchissement (§12.9) : la
    // barre apparaît une fois, complète.
    val lu = comptes ?: return
    val autres = lu.autres
    val portee = conteneur.portee
    val nuancier = LocalNuancier.current
    val compacte = barreCompacte

    // Les outils, les commandes, puis « Terminer ».
    val outils: @Composable () -> Unit = {
        for (o in OUTILS) {
            // Au téléphone, le dessin seul : les sept outils tiennent côte à côte. Ailleurs, le nom aussi.
            BoutonOutil(libelleOutil(o), choisi = choix.outil == o, onClick = { service.choisirOutil(o) }, modifier = Modifier.testTag("outil-${o.name.lowercase()}"), icone = dessinOutil(o), sansTexte = compacte)
        }
    }
    // D'un seul tenant : si la place manque, elles passent ensemble à la ligne.
    val commandes: @Composable () -> Unit = {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            BoutonOutil(stringResource(R.string.annotations_annuler), choisi = false, actif = annulation.peutAnnuler, onClick = { portee.launch { service.annuler() } }, modifier = Modifier.testTag("annuler"), icone = R.drawable.ic_annuler, sansTexte = true)
            BoutonOutil(stringResource(R.string.annotations_retablir), choisi = false, actif = annulation.peutRefaire, onClick = { portee.launch { service.refaire() } }, modifier = Modifier.testTag("retablir"), icone = R.drawable.ic_retablir, sansTexte = true)
            if (autres.isNotEmpty()) {
                val seul = autres.singleOrNull()
                BoutonOutil(
                    seul?.let { stringResource(R.string.annotations_autre_compte, it.nomAffiche) } ?: stringResource(R.string.annotations_autres_comptes),
                    choisi = reglages.annotationsAutreCompte,
                    onClick = { portee.launch { conteneur.reglages.modifier { it.copy(annotationsAutreCompte = !it.annotationsAutreCompte) } } },
                    modifier = Modifier.testTag("autre-compte"), icone = R.drawable.accueil_formations,
                    court = seul?.nomAffiche ?: stringResource(R.string.annotations_autres_court),
                )
            }
            if (enBas != null && demande == null) {
                BoutonOutil(
                    stringResource(if (enBas) R.string.annotations_barre_haut else R.string.annotations_barre_bas),
                    choisi = false,
                    onClick = { portee.launch { conteneur.reglages.ecrireModule(ServiceAnnotations.CLE_BARRE, if (enBas) "haut" else "bas") } },
                    modifier = Modifier.testTag("deplacer-barre"), icone = if (enBas) R.drawable.ic_barre_haut else R.drawable.ic_barre_bas, sansTexte = true,
                )
            }
        }
    }
    // Le doigt écrit : il ne tourne plus les pages, ces deux boutons le font (toujours visibles).
    val avecPages = pages != null && !reglages.styletSeulement && (pages.precedente || pages.suivante)
    val boutonsPage: @Composable () -> Unit = {
        if (pages != null && avecPages) {
            BoutonPage(R.drawable.ic_retour, R.string.annotations_page_precedente, pages.precedente, Modifier.testTag("page-precedente")) { pages.tourner(ActionLecture.PRECEDENTE) }
            BoutonPage(R.drawable.bibliotheque_suite, R.string.annotations_page_suivante, pages.suivante, Modifier.testTag("page-suivante")) { pages.tourner(ActionLecture.SUIVANTE) }
        }
    }
    val terminer: @Composable () -> Unit = {
        val finir = {
            service.terminer()
            conteneur.rafraichisseur.menuFerme(vue)
        }
        val texte = stringResource(R.string.annotations_terminer)
        // Le bouton plein de la barre ; un formulaire ouvert a le sien, et sur liseuse le noir plein dit l'outil choisi.
        if (demande != null || estEink) {
            BoutonOutil(texte, choisi = false, encadre = true, onClick = finir, modifier = Modifier.testTag("terminer"))
        } else {
            BoutonPrincipal(texte, finir, Modifier.testTag("terminer"))
        }
    }

    // Page agrandie : on peut l'amener au-dessus ou au-dessous de la barre.
    val auPied = enBas == true && part != PartBarre.COMMANDES
    DisposableEffect(service, cle) { onDispose { service.declarerBarre(cle, false, null) } }
    val trait = if (estEink) MaterialTheme.colorScheme.outline else nuancier.ligne
    Surface(
        modifier = modifier.then(exclusion).onGloballyPositioned { service.declarerBarre(cle, auPied, it.size.height) }
            .testTag(if (part == PartBarre.COMMANDES) "barre-commandes" else "barre-annotations")
            // Un seul trait, du côté de la musique : la barre touche déjà les autres bords.
            .drawWithContent {
                drawContent()
                val epaisseur = nuancier.bordure.toPx()
                drawRect(trait, Offset(0f, if (auPied) 0f else size.height - epaisseur), Size(size.width, epaisseur))
            },
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.onSurface,
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!compacte) {
                // Repliés sur deux lignes si la place manque, « Terminer » toujours à droite.
                Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                        outils()
                        Separateur()
                        commandes()
                    }
                    terminer()
                }
            } else if (demande == null) {
                // Téléphone : des lignes qui se font glisser, la musique garde la place. Pendant qu'un
                // formulaire (texte, lien) est ouvert, elles s'effacent : « Fermer » y ramène.
                if (part != PartBarre.OUTILS) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        LigneGlissante(Modifier.weight(1f), 4.dp) {
                            if (ecranBas) {
                                outils()
                                Separateur()
                            }
                            commandes()
                        }
                        boutonsPage()
                        terminer()
                    }
                }
                if (!ecranBas && part != PartBarre.COMMANDES) {
                    BoxWithConstraints {
                        // Les sept outils se partagent la largeur ; plus étroit que sept boutons, ils se font glisser.
                        if (maxWidth >= 48.dp * OUTILS.size) RangeePartagee(Modifier.fillMaxWidth()) { outils() } else LigneGlissante(espace = 0.dp) { outils() }
                    }
                }
            }
            if (part == PartBarre.COMMANDES) return@Column
            val d = demande
            val s = selection
            val reglagesOutil: @Composable () -> Unit = {
                when {
                    lu.moi == null -> Aide(stringResource(R.string.annotations_pas_appairee))
                    d is Demande.Texte -> FormulaireTexte(d, service)
                    d is Demande.Lien -> FormulaireLien(d, service)
                    choix.outil == Outil.SELECTION && s != null -> PanneauSelection(s, service)
                    else -> PanneauOutil(choix, service, reglages.styletSeulement, courte = ecranBas || part == PartBarre.OUTILS)
                }
            }
            if (compacte || !avecPages || d != null) {
                reglagesOutil()
            } else {
                // Tablette et liseuse : « ‹ » « › » sous « Terminer », à droite des couleurs. À côté de
                // « Terminer », ils feraient passer des boutons à la ligne et la barre cacherait une portée de plus.
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.weight(1f)) { reglagesOutil() }
                    boutonsPage()
                }
            }
        }
    }
}

/**
 * Sur un téléphone, la barre entière cacherait les deux tiers de la page : outils, couleurs et symboles
 * tiennent chacun sur une ligne qui se fait glisser de côté.
 */
private val barreCompacte: Boolean
    @Composable get() = ecranEtroit || ecranBas

/** Une ligne plus large que l'écran, qui se fait glisser du doigt (téléphone). */
@Composable
private fun LigneGlissante(modifier: Modifier = Modifier, espace: Dp = 8.dp, contenu: @Composable () -> Unit) {
    Row(
        modifier.horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(espace),
        verticalAlignment = Alignment.CenterVertically,
    ) { contenu() }
}

/**
 * Un formulaire de la barre : ses champs, puis ses boutons. Sur un téléphone, les champs défilent si la
 * place manque (écran couché, clavier ouvert) et les boutons restent toujours visibles.
 */
@Composable
private fun Formulaire(repere: String, champs: @Composable () -> Unit, boutons: @Composable () -> Unit) {
    val espace = Arrangement.spacedBy(6.dp)
    Column(Modifier.widthIn(max = 640.dp).testTag(repere), verticalArrangement = espace) {
        if (barreCompacte) {
            Column(Modifier.weight(1f, fill = false).then(defilementVertical()), verticalArrangement = espace) { champs() }
        } else {
            champs()
        }
        boutons()
    }
}

@Composable
private fun Separateur() {
    Box(Modifier.width(LocalNuancier.current.bordure).height(32.dp).background(LocalNuancier.current.ligne))
}

@Composable
private fun Aide(texte: String) {
    Text(texte, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** Le fond de ce qui se choisit dans la barre : rien au repos, teinté une fois choisi ; noir plein sur liseuse. */
@Composable
private fun Modifier.fondChoix(choisi: Boolean): Modifier {
    val forme = LocalFormes.current.bouton
    return clip(forme).background(if (!choisi) Color.Transparent else if (estEink) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.primaryContainer, forme)
}

/** Ce qu'on écrit sur [fondChoix]. */
@Composable
private fun encreChoix(choisi: Boolean): Color = when {
    !choisi -> MaterialTheme.colorScheme.onSurface
    estEink -> MaterialTheme.colorScheme.onPrimary
    else -> MaterialTheme.colorScheme.onPrimaryContainer
}

/**
 * Un bouton de la barre, à l'encre ; `encadre` pour une action qui n'est pas un outil. `sansTexte` : le dessin seul, le nom
 * étant dit par le lecteur d'écran.
 */
@Composable
internal fun BoutonOutil(
    texte: String,
    choisi: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    actif: Boolean = true,
    encadre: Boolean = false,
    largeurMin: Dp = 0.dp,
    @DrawableRes icone: Int? = null,
    sansTexte: Boolean = false,
    /** Ce qui s'écrit à la place de `texte`, que le lecteur d'écran dit en entier. */
    court: String? = null,
) {
    val n = LocalNuancier.current
    val forme = LocalFormes.current.bouton
    val encre = if (actif) encreChoix(choisi) else n.discret
    Row(
        modifier
            .heightIn(min = 48.dp)
            .widthIn(min = if (sansTexte) 48.dp else largeurMin)
            .fondChoix(choisi)
            .then(if (encadre) Modifier.border(n.bordure, if (actif) n.cadre else n.ligne, forme) else Modifier)
            .selectable(selected = choisi, enabled = actif, role = Role.Button, onClick = onClick)
            .then(if (sansTexte || court != null) Modifier.semantics { contentDescription = texte } else Modifier)
            .then(if (sansTexte) Modifier else Modifier.padding(horizontal = 11.dp, vertical = 10.dp)),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(7.dp, Alignment.CenterHorizontally),
    ) {
        if (icone != null) Icon(painterResource(icone), contentDescription = null, tint = encre, modifier = Modifier.size(if (sansTexte) 24.dp else 20.dp))
        if (!sansTexte) Text(court ?: texte, color = encre, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center)
    }
}

/** La page d'à côté, sans quitter les outils. */
@Composable
private fun BoutonPage(@DrawableRes icone: Int, description: Int, actif: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val n = LocalNuancier.current
    val texte = stringResource(description)
    Box(
        modifier
            .size(48.dp)
            .clip(LocalFormes.current.bouton)
            .border(n.bordure, if (actif) n.cadre else n.ligne, LocalFormes.current.bouton)
            .clickable(enabled = actif, role = Role.Button, onClick = onClick)
            .semantics { contentDescription = texte },
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(icone), contentDescription = null, tint = if (actif) MaterialTheme.colorScheme.onSurface else n.discret, modifier = Modifier.size(24.dp))
    }
}

/** Une couleur ou une taille proposée : son aperçu et son nom, sans cadre ; celle qui sert est sur fond doux. */
@Composable
private fun Proposition(nom: String, choisie: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier, apercu: @Composable () -> Unit) {
    Row(
        modifier
            .heightIn(min = 48.dp)
            .fondChoix(choisie)
            .selectable(selected = choisie, role = Role.RadioButton, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        apercu()
        Text(nom, style = MaterialTheme.typography.bodyMedium, fontWeight = if (choisie) Graisses.FORT else null, color = encreChoix(choisie))
    }
}

/** Une couleur : pastille et nom (le nom compte en e-ink, où les couleurs se ressemblent). */
@Composable
private fun Pastille(couleur: Couleur, choisie: Boolean, onClick: () -> Unit) =
    Proposition(couleur.nom, choisie, onClick, Modifier.testTag("couleur-${couleur.nom.lowercase()}")) {
        val rond = LocalFormes.current.puce
        val cerne = if (choisie && estEink) MaterialTheme.colorScheme.onPrimary else LocalNuancier.current.cadre
        Box(Modifier.size(22.dp).background(Color(Peintre.couleur(couleur.valeur)), rond).border(LocalNuancier.current.bordure, cerne, rond))
    }

/** Une taille (épaisseur, taille de texte ou de symbole) et un aperçu de trait. */
@Composable
private fun ChoixMesure(mesure: Mesure, rang: Int, choisie: Boolean, onClick: () -> Unit) = Proposition(mesure.nom, choisie, onClick) {
    val encre = if (choisie && estEink) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface
    Box(Modifier.width(22.dp).height((2 + 3 * rang).dp).background(encre, LocalFormes.current.puce))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Ligne(titre: String, contenu: @Composable () -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        Text(titre, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.widthIn(min = 84.dp))
        contenu()
    }
}

/** Les réglages d'un outil sur une seule ligne (couleurs | tailles), repliée (ou glissante) si la place manque. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LigneReglages(contenu: @Composable () -> Unit) {
    if (barreCompacte) return LigneGlissante(espace = 4.dp) { contenu() }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        contenu()
    }
}

/** Les réglages de l'outil choisi, et une phrase qui dit comment s'en servir. */
@Composable
private fun PanneauOutil(choix: ChoixOutils, service: ServiceAnnotations, styletSeulement: Boolean, courte: Boolean) {
    val eink = estEink
    // Téléphone : la phrase d'aide laisse la place à la musique quand l'outil a déjà ses réglages.
    val avecAide = !courte
    @Composable
    fun Couleurs(choisie: String, surligneur: Boolean, changer: (ChoixOutils, String) -> ChoixOutils) {
        val actuelle = Palettes.pourProfil(choisie, eink, surligneur)
        val permises = if (surligneur) Palettes.couleursSurligneur(eink) else Palettes.couleursStylo(eink)
        for (c in permises) Pastille(c, c.valeur == actuelle) { service.modifierChoix { changer(it, c.valeur) } }
    }

    @Composable
    fun Mesures(mesures: List<Mesure>, choisie: Double, changer: (ChoixOutils, Double) -> ChoixOutils) {
        mesures.forEachIndexed { i, m -> ChoixMesure(m, i, m.valeur == choisie) { service.modifierChoix { changer(it, m.valeur) } } }
    }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        when (choix.outil) {
            Outil.STYLO -> {
                LigneReglages {
                    Couleurs(choix.couleurStylo, surligneur = false) { c, v -> c.copy(couleurStylo = v) }
                    Separateur()
                    Mesures(Palettes.EPAISSEURS_STYLO, choix.epaisseurStylo) { c, v -> c.copy(epaisseurStylo = v) }
                }
                if (avecAide) Aide(stringResource(if (styletSeulement) R.string.annotations_aide_stylo_stylet else R.string.annotations_aide_stylo))
            }
            Outil.SURLIGNEUR -> {
                LigneReglages {
                    Couleurs(choix.couleurSurligneur, surligneur = true) { c, v -> c.copy(couleurSurligneur = v) }
                    Separateur()
                    Mesures(Palettes.EPAISSEURS_SURLIGNEUR, choix.epaisseurSurligneur) { c, v -> c.copy(epaisseurSurligneur = v) }
                }
                if (avecAide) Aide(stringResource(R.string.annotations_aide_surligneur))
            }
            Outil.GOMME -> Aide(stringResource(R.string.annotations_aide_gomme))
            Outil.SELECTION -> Aide(stringResource(R.string.annotations_aide_selection))
            Outil.TEXTE -> {
                LigneReglages {
                    Couleurs(choix.couleurTexte, surligneur = false) { c, v -> c.copy(couleurTexte = v) }
                    Separateur()
                    Mesures(Palettes.TAILLES_TEXTE, choix.tailleTexte) { c, v -> c.copy(tailleTexte = v) }
                }
                if (avecAide) Aide(stringResource(R.string.annotations_aide_texte))
            }
            Outil.SYMBOLE -> {
                PaletteSymboles(choix.symbole) { nom -> service.modifierChoix { it.copy(symbole = nom) } }
                LigneReglages {
                    Couleurs(choix.couleurSymbole, surligneur = false) { c, v -> c.copy(couleurSymbole = v) }
                    Separateur()
                    Mesures(Palettes.TAILLES_SYMBOLE, choix.tailleSymbole) { c, v -> c.copy(tailleSymbole = v) }
                }
                if (avecAide) Aide(stringResource(R.string.annotations_aide_symbole))
            }
            Outil.LIEN -> Aide(stringResource(R.string.annotations_aide_lien))
            Outil.AUCUN -> Unit
        }
    }
}

/** Les 25 symboles de contrats/symboles, dessinés depuis leurs SVG (comme sur la page). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PaletteSymboles(choisi: String, modifier: Modifier = Modifier, choisir: (String) -> Unit) {
    val contexte = LocalContext.current
    val peintre = remember(contexte) { Peintre(contexte.assets, PoliceAnnotations.charger(contexte.assets)) }
    @Composable
    fun Cases(noms: List<String>) {
        for (nom in noms) {
            val libelle = Symboles.libelle(nom)
            val estChoisi = nom == choisi
            val encre = encreChoix(estChoisi)
            val chemin = remember(nom) { Symboles.chemin(contexte.assets, nom) }
            Box(
                Modifier
                    .size(52.dp)
                    .fondChoix(estChoisi)
                    .selectable(selected = estChoisi, role = Role.RadioButton, onClick = { choisir(nom) })
                    .semantics { contentDescription = libelle }
                    .testTag("symbole-$nom"),
                contentAlignment = Alignment.Center,
            ) {
                Canvas(Modifier.size(40.dp)) {
                    if (chemin != null) {
                        drawIntoCanvas { c ->
                            peintre.dessinerSymbole(c.nativeCanvas, chemin, size.width / 2, size.height / 2, size.height, android.graphics.Color.argb(255, (encre.red * 255).toInt(), (encre.green * 255).toInt(), (encre.blue * 255).toInt()))
                        }
                    }
                }
            }
        }
    }
    if (barreCompacte) {
        // Deux rangées qui se font glisser ensemble (une seule sur un écran couché).
        val rangees = if (ecranBas) 1 else 2
        Column(modifier.horizontalScroll(rememberScrollState()).testTag("palette-symboles"), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            for (rangee in Symboles.NOMS.chunked((Symboles.NOMS.size + rangees - 1) / rangees)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { Cases(rangee) }
            }
        }
    } else {
        FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) { Cases(Symboles.NOMS) }
    }
}

/** Les annotations entourées au lasso : combien, et ce qu'on peut en faire. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PanneauSelection(selection: SelectionAnnotations, service: ServiceAnnotations) {
    val portee = LocalConteneur.current.portee
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        Text(pluralStringResource(R.plurals.annotations_selection_nombre, selection.uuids.size, selection.uuids.size), style = MaterialTheme.typography.titleSmall)
        BoutonSecondaire(stringResource(R.string.annotations_supprimer), onClick = { portee.launch { service.supprimerSelection() } }, modifier = Modifier.testTag("supprimer-selection"))
        BoutonTexte(stringResource(R.string.annotations_deselectionner), onClick = { service.effacerSelection() })
        Aide(stringResource(R.string.annotations_selection_aide))
    }
}

/** Le formulaire d'un texte posé sur la page (nouveau ou modifié). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FormulaireTexte(demande: Demande.Texte, service: ServiceAnnotations) {
    val portee = LocalConteneur.current.portee
    var texte by remember(demande) { mutableStateOf(demande.texte) }
    val focus = remember { FocusRequester() }
    LaunchedEffect(demande) {
        try {
            focus.requestFocus()
        } catch (ignoree: IllegalStateException) {
            // Champ pas encore attaché : la personne touchera le champ elle-même.
        }
    }
    // « Retour » ferme le formulaire sans perdre ce qui est tapé : le texte est posé (« Annuler » l'enlève).
    BackHandler {
        if (texte.isBlank() || texte == demande.texte) service.fermerDemande() else portee.launch { service.validerTexte(demande, texte) }
    }
    Formulaire("formulaire-texte", champs = {
        Text(
            stringResource(if (demande.uuid == null) R.string.annotations_texte_titre else R.string.annotations_texte_modifier_titre),
            style = MaterialTheme.typography.titleMedium,
        )
        OutlinedTextField(
            value = texte,
            onValueChange = { texte = it },
            label = { Text(stringResource(R.string.annotations_texte_champ)) },
            maxLines = 3,
            modifier = Modifier.fillMaxWidth().focusRequester(focus).testTag("champ-texte"),
        )
        if (demande.uuid != null) Aide(stringResource(R.string.annotations_texte_vide))
    }, boutons = {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            BoutonPrincipal(
                stringResource(if (demande.uuid == null) R.string.annotations_texte_poser else R.string.annotations_enregistrer),
                onClick = { portee.launch { service.validerTexte(demande, texte) } },
                actif = demande.uuid != null || texte.isNotBlank(),
                modifier = Modifier.testTag("valider-texte"),
            )
            BoutonTexte(stringResource(R.string.annotations_fermer), onClick = { service.fermerDemande() })
        }
    })
}

/** Le formulaire d'un lien de saut : page d'arrivée, hauteur, libellé. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FormulaireLien(demande: Demande.Lien, service: ServiceAnnotations) {
    val portee = LocalConteneur.current.portee
    var cible by remember(demande) { mutableIntStateOf(demande.ciblePage) }
    var arrivee by remember(demande) { mutableStateOf(ARRIVEES.minBy { kotlin.math.abs(it.first - (demande.cibleY ?: 0.0)) }.first) }
    var libelle by remember(demande) { mutableStateOf(demande.libelle) }
    val derniere = (demande.nbPages ?: 999) - 1
    val moins = stringResource(R.string.annotations_lien_moins)
    val plus = stringResource(R.string.annotations_lien_plus)
    BackHandler { service.fermerDemande() }
    Formulaire("formulaire-lien", champs = {
        Text(
            stringResource(if (demande.uuid == null) R.string.annotations_lien_titre else R.string.annotations_lien_modifier_titre),
            style = MaterialTheme.typography.titleMedium,
        )
        Ligne(stringResource(R.string.annotations_lien_mene)) {
            // Groupés : sur un écran étroit, « + » ne part pas seul à la ligne suivante.
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                BoutonOutil("−", choisi = false, encadre = true, actif = cible > 0, onClick = { cible = maxOf(0, cible - 1) }, modifier = Modifier.semantics { contentDescription = moins }, largeurMin = 48.dp)
                Text(
                    if (demande.nbPages != null) {
                        stringResource(R.string.annotations_lien_page_sur, cible + 1, demande.nbPages)
                    } else {
                        stringResource(R.string.annotations_lien_page, cible + 1)
                    },
                    style = MaterialTheme.typography.titleSmall.chiffres,
                    modifier = Modifier.testTag("page-cible"),
                )
                BoutonOutil("+", choisi = false, encadre = true, actif = cible < derniere, onClick = { cible = minOf(derniere, cible + 1) }, modifier = Modifier.semantics { contentDescription = plus }, largeurMin = 48.dp)
            }
        }
        Ligne(stringResource(R.string.annotations_lien_arrivee)) {
            for ((valeur, texte) in ARRIVEES) BoutonOutil(stringResource(texte), choisi = arrivee == valeur, onClick = { arrivee = valeur })
        }
        OutlinedTextField(
            value = libelle,
            onValueChange = { libelle = it.take(40) },
            label = { Text(stringResource(R.string.annotations_lien_libelle)) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth().testTag("champ-libelle"),
        )
        Aide(stringResource(R.string.annotations_lien_exemple))
    }, boutons = {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            BoutonPrincipal(
                stringResource(if (demande.uuid == null) R.string.annotations_lien_creer else R.string.annotations_enregistrer),
                onClick = { portee.launch { service.validerLien(demande, cible, arrivee, libelle) } },
                modifier = Modifier.testTag("valider-lien"),
            )
            if (demande.uuid != null) {
                BoutonSecondaire(stringResource(R.string.annotations_lien_supprimer), onClick = { portee.launch { service.supprimerLien(demande) } })
            }
            BoutonTexte(stringResource(R.string.annotations_fermer), onClick = { service.fermerDemande() })
        }
    })
}

/**
 * « Reprendre mes N annotations de l'ancienne version » (§12.11) : proposé à l'ouverture d'une
 * nouvelle version de partie si j'avais annoté une version précédente, et si la nouvelle ne porte encore
 * aucune de mes annotations (sinon doublons, §4.1). Une fois accepté ou refusé, ce n'est plus proposé
 * pour cette partie. Jamais en scène. Le calque l'affiche de lui-même (sur la
 * première page affichée de la partie) ; un lecteur peut aussi le placer.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PropositionReprise(partie: String, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val service = remember(conteneur) { ServiceAnnotations.de(conteneur) }
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    var reprise by remember(partie) { mutableStateOf<Reprise?>(null) }
    var resultat by remember(partie) { mutableStateOf<ResultatReprise?>(null) }
    var enCours by remember(partie) { mutableStateOf(false) } // un second toucher pendant la copie ne compte pas
    LaunchedEffect(partie) { reprise = service.aReprendre(partie) }
    if (enScene) return
    val portee = conteneur.portee
    val r = reprise
    val fait = resultat
    if (r == null && fait == null) return
    PanneauFlottant(modifier.widthIn(max = 640.dp).testTag("reprise")) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (fait != null) {
                // Rien copié : les copies faites ailleurs (site, autre appareil) sont arrivées par la
                // synchro entre l'affichage du bandeau et le toucher. On le dit, sans « 0 reprise ».
                val texte = if (fait.copiees == 0) {
                    stringResource(R.string.annotations_reprise_deja)
                } else {
                    pluralStringResource(R.plurals.annotations_reprise_faite, fait.copiees, fait.copiees)
                }
                Text(texte, style = MaterialTheme.typography.bodyLarge)
                BoutonSecondaire(stringResource(R.string.annotations_reprise_ok), onClick = {
                    resultat = null
                    reprise = null
                })
                return@Column
            }
            r ?: return@Column
            val copiables = r.nombre - r.horsPages
            Text(pluralStringResource(R.plurals.annotations_reprise_question, r.nombre, r.nombre), style = MaterialTheme.typography.bodyLarge)
            if (r.horsPages > 0) Aide(pluralStringResource(R.plurals.annotations_reprise_hors_pages, r.horsPages, r.horsPages))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                if (copiables > 0) {
                    BoutonPrincipal(
                        pluralStringResource(R.plurals.annotations_reprise_bouton, copiables, copiables),
                        onClick = {
                            if (!enCours) portee.launch {
                                enCours = true
                                val res = service.reprendre(r.partie)
                                enCours = false
                                reprise = null
                                resultat = res
                            }
                        },
                        modifier = Modifier.testTag("reprendre"),
                    )
                }
                BoutonTexte(stringResource(if (copiables > 0) R.string.annotations_reprise_non else R.string.annotations_reprise_ok), onClick = {
                    reprise = null
                    portee.launch { service.refuserReprise(r.partie) }
                })
            }
        }
    }
}
