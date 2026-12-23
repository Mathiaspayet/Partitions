package fr.partitions.lecteur.lecture

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.PreparationSetlist
import kotlinx.coroutines.launch

/**
 * La barre d'outils du lecteur, par-dessus le haut de la page ; un toucher au milieu de la page la
 * montre ou la cache, une page tournée la cache (la musique d'abord). En scène, il ne reste que
 * « Aller à » (liste de la setlist) : ni fermeture, ni réglages.
 */
@Composable
fun BarreLecture(
    affichage: Affichage,
    contenu: ContenuLecture?,
    enScene: Boolean,
    panneau: Panneau?,
    surPanneau: (Panneau) -> Unit,
    surFermer: () -> Unit,
    surScene: () -> Unit,
    /** Ouvre les outils d'annotation (null : rien à annoter sur cet écran, page spéciale…). */
    surAnnoter: (() -> Unit)? = null,
) {
    val setlist = contenu as? ContenuLecture.Setlist
    CorpsBarre(
        titre = affichage.titre,
        sousTitre = listOfNotNull(setlist?.titre, affichage.libelle.ifEmpty { null }).joinToString(" · "),
        surFermer = if (enScene) null else surFermer,
        surScene = if (enScene) null else surScene,
        modifier = Modifier.testTag("barre-lecture"),
    ) {
        if (setlist != null) BoutonBarre(R.string.lecture_aller_a, panneau == Panneau.ALLER_A) { surPanneau(Panneau.ALLER_A) }
        if (!enScene) {
            if (oeuvreAffichee(affichage, contenu) != null) {
                BoutonBarre(R.string.lecture_parties, panneau == Panneau.PARTIES) { surPanneau(Panneau.PARTIES) }
            }
            BoutonBarre(R.string.lecture_affichage, panneau == Panneau.AFFICHAGE) { surPanneau(Panneau.AFFICHAGE) }
            if (affichage.partie != null && affichage.pages.isNotEmpty()) {
                BoutonBarre(R.string.lecture_page, panneau == Panneau.PAGE) { surPanneau(Panneau.PAGE) }
            }
            if (surAnnoter != null) BoutonBarre(R.string.lecture_annoter, false, surAnnoter)
        }
    }
}

/**
 * Mesure la zone de lecture, la hauteur de la barre (complète, celle de la répétition) et, en setlist, celle du
 * bandeau « Ensuite », dans la même passe de mise en page, et les donne ensemble à la session : la première
 * page est tout de suite à sa place, entre les deux, et n'en bouge plus quand la barre se cache, ni en scène.
 * Ce qui est mesuré ici n'est ni dessiné, ni touchable, ni lu par l'accessibilité.
 */
@Composable
fun MesureZoneLecture(session: SessionLecture, enSetlist: Boolean) {
    // « Bas » se lit sur la fenêtre : le clavier ouvert pour une annotation ne change pas de mode.
    val bas = ecranBas
    Layout(
        modifier = Modifier.fillMaxSize().clearAndSetSemantics { },
        content = {
            CorpsBarre(titre = "Si♭", sousTitre = "Si♭", surFermer = {}, surScene = {}) {
                if (enSetlist) BoutonBarre(R.string.lecture_aller_a, false) {}
                for (b in listOf(R.string.lecture_parties, R.string.lecture_affichage, R.string.lecture_page, R.string.lecture_annoter)) {
                    BoutonBarre(b, false) {}
                }
            }
            if (enSetlist) BandeauEnsuite("Si♭", note = null, enchainer = true, theme = ThemeLecture.ORIGINAL)
        },
    ) { mesures, contraintes ->
        val hauteurs = mesures.map { it.measure(Constraints(maxWidth = contraintes.maxWidth)).height }
        session.dimensionner(
            contraintes.maxWidth, contraintes.maxHeight, ecranBas = bas,
            hautReserve = hauteurs.first(), basReserve = if (enSetlist) hauteurs.last() else 0,
        )
        layout(contraintes.maxWidth, contraintes.maxHeight) { }
    }
}

/** La barre elle-même : fermer et « Scène » (absents en scène), titre sur une ligne, sous-titre, boutons. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CorpsBarre(
    titre: String,
    sousTitre: String,
    surFermer: (() -> Unit)?,
    surScene: (() -> Unit)?,
    modifier: Modifier = Modifier,
    boutons: @Composable () -> Unit,
) {
    val n = LocalNuancier.current
    val etroit = ecranEtroit
    Surface(
        color = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.onSurface,
        modifier = modifier.fillMaxWidth(),
    ) {
        Column {
            Row(
                Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (surFermer != null) {
                    IconButton(onClick = surFermer) {
                        Icon(painterResource(R.drawable.ic_retour), contentDescription = stringResource(R.string.lecture_fermer))
                    }
                } else {
                    Spacer(Modifier.width(12.dp))
                }
                Column(Modifier.weight(1f).padding(horizontal = 4.dp, vertical = 4.dp)) {
                    // Le morceau d'abord (la barre est étroite sur une liseuse en portrait) ; la setlist
                    // passe dans la ligne du dessous, devant la partie.
                    Text(
                        titre,
                        style = MaterialTheme.typography.titleMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.semantics { heading() },
                    )
                    if (sousTitre.isNotEmpty()) {
                        Text(
                            sousTitre,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
                if (!etroit) boutons()
                if (surScene != null) BoutonBarre(R.string.lecture_scene, false, surScene)
            }
            // Téléphone tenu droit : le titre garde sa ligne, avec « Scène » ; les autres boutons passent dessous,
            // sur une seule ligne même en setlist (une seconde si le texte est agrandi) : la page n'a pas à
            // descendre davantage. Aucun n'est jamais hors de l'écran.
            if (etroit) {
                FlowRow(Modifier.fillMaxWidth().padding(horizontal = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) { boutons() }
            }
            HorizontalDivider(thickness = n.bordure, color = if (estEink) MaterialTheme.colorScheme.outline else n.ligne)
        }
    }
}

@Composable
private fun BoutonBarre(texte: Int, choisi: Boolean, surClic: () -> Unit) {
    val etroit = ecranEtroit
    TextButton(
        onClick = surClic,
        modifier = Modifier.heightIn(min = 48.dp).then(if (etroit) Modifier.widthIn(min = 48.dp) else Modifier),
        contentPadding = if (etroit) PaddingValues(horizontal = 6.dp) else ButtonDefaults.TextButtonContentPadding,
    ) {
        Text(
            stringResource(texte),
            style = MaterialTheme.typography.labelLarge,
            fontWeight = if (choisi) FontWeight.Bold else FontWeight.SemiBold,
        )
    }
}

/** L'œuvre du morceau affiché (pour le sélecteur rapide), ou null. */
fun oeuvreAffichee(affichage: Affichage, contenu: ContenuLecture?): String? = when (contenu) {
    is ContenuLecture.Setlist -> contenu.elements.firstOrNull { it.cle == affichage.element }?.takeIf { it.type == "oeuvre" }?.oeuvre
    else -> affichage.partie?.oeuvre
}

/**
 * Les panneaux de la barre (sans animation : un simple `if`, §12.9). Un toucher à côté les ferme et ne
 * tourne pas la page.
 */
@Composable
fun PanneauLecture(
    panneau: Panneau,
    affichage: Affichage,
    controleur: ControleurLecture,
    contenu: ContenuLecture?,
    reglages: ReglagesAppareil,
    surFermer: () -> Unit,
    surChangerPartie: (String) -> Unit,
    surEdition: (EditionPage) -> Unit,
    /** Hauteur de la barre d'outils : le panneau s'ouvre dessous, sans cacher ses boutons. */
    sousLaBarre: Dp = 0.dp,
) {
    Box(
        Modifier
            .fillMaxSize()
            .pointerInput(Unit) {
                awaitEachGesture {
                    awaitFirstDown().consume()
                    var fin = false
                    while (!fin) {
                        val e = awaitPointerEvent()
                        e.changes.forEach { it.consume() }
                        fin = e.changes.none { it.pressed }
                    }
                    surFermer()
                }
            }
            .testTag("fond-panneau"),
    )
    BoxWithConstraints(Modifier.fillMaxSize().padding(top = max(60.dp, sousLaBarre), end = 8.dp, start = 8.dp, bottom = 8.dp), contentAlignment = Alignment.TopEnd) {
        val hauteurMax = maxHeight
        Surface(
            shape = MaterialTheme.shapes.small,
            color = MaterialTheme.colorScheme.surface,
            border = BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
            shadowElevation = if (estEink) 0.dp else 4.dp,
            modifier = Modifier.widthIn(max = 460.dp).heightIn(max = hauteurMax).testTag("panneau-${panneau.name.lowercase()}"),
        ) {
            when (panneau) {
                Panneau.AFFICHAGE -> PanneauAffichage(affichage, controleur, reglages)
                Panneau.ALLER_A -> PanneauAllerA(affichage, controleur, surFermer)
                Panneau.PARTIES -> PanneauParties(affichage, controleur, contenu, surChangerPartie, surFermer)
                Panneau.PAGE -> PanneauPage(affichage, controleur, surEdition)
            }
        }
    }
}

@Composable
private fun TitrePanneau(texte: String) {
    Text(
        texte,
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 14.dp, bottom = 6.dp).semantics { heading() },
    )
}

/** Une option à choisir (◉ / ○ : pas d'animation de bouton radio en e-ink). */
@Composable
private fun Option(texte: String, choisie: Boolean, surClic: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .clickable(role = Role.RadioButton, onClick = surClic)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(if (choisie) "◉" else "○", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        Text(texte, style = MaterialTheme.typography.bodyLarge, fontWeight = if (choisie) FontWeight.SemiBold else null)
    }
}

/** Mode de page et couleurs : réglages de la tablette (jamais synchronisés). */
@Composable
private fun PanneauAffichage(affichage: Affichage, controleur: ControleurLecture, reglages: ReglagesAppareil) {
    val portee = rememberCoroutineScope()
    val eink = estEink
    fun choisirMode(m: ModePage) = portee.launch { controleur.conteneur.reglages.modifier { it.copy(modePage = m) } }
    fun choisirTheme(t: ThemeLecture) = portee.launch { controleur.conteneur.reglages.modifier { it.copy(themeLecture = t) } }
    val mode = reglages.modePage
    Column(Modifier.verticalScroll(rememberScrollState()).padding(bottom = 8.dp)) {
        TitrePanneau(stringResource(R.string.lecture_mode_de_page))
        Option(stringResource(R.string.lecture_mode_une_page), mode.type == ModePage.UNE_PAGE) { choisirMode(ModePage(ModePage.UNE_PAGE)) }
        Option(stringResource(R.string.lecture_mode_deux_pages), mode.type == ModePage.DEUX_PAGES && mode.avance != 2) {
            choisirMode(ModePage(ModePage.DEUX_PAGES, 1))
        }
        Option(stringResource(R.string.lecture_mode_deux_pages_deux), mode.type == ModePage.DEUX_PAGES && mode.avance == 2) {
            choisirMode(ModePage(ModePage.DEUX_PAGES, 2))
        }
        Option(stringResource(R.string.lecture_mode_demi_page), mode.type == ModePage.DEMI_PAGE) { choisirMode(ModePage(ModePage.DEMI_PAGE)) }
        Option(
            stringResource(if (eink) R.string.lecture_mode_defilement_eink else R.string.lecture_mode_defilement),
            mode.type == ModePage.DEFILEMENT,
        ) { choisirMode(ModePage(ModePage.DEFILEMENT)) }
        if (mode.type == ModePage.DEUX_PAGES && affichage.mode.type != ModePage.DEUX_PAGES && !ecranBas) {
            Text(
                stringResource(R.string.lecture_mode_deux_pages_portrait),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        }
        if (mode.type != ModePage.DEFILEMENT && ecranBas) {
            Text(
                stringResource(R.string.lecture_mode_ecran_bas),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp).testTag("mode-ecran-bas"),
            )
        }
        HorizontalDivider(Modifier.padding(vertical = 6.dp), color = LocalNuancier.current.ligne)
        TitrePanneau(stringResource(R.string.lecture_theme))
        for (t in ThemeLecture.entries) Option(t.libelle, reglages.themeLecture == t) { choisirTheme(t) }
    }
}

/** La liste de la setlist (« aller à »), aussi en scène. */
@Composable
private fun PanneauAllerA(affichage: Affichage, controleur: ControleurLecture, surFermer: () -> Unit) {
    val morceaux by controleur.session.morceaux.collectAsState()
    Column {
        TitrePanneau(stringResource(R.string.lecture_aller_a_titre))
        ListePanneau(morceaux, cle = { it.cle }, parPage = 7, hauteurMax = 640.dp) { m ->
            val courant = m.cle == affichage.element
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 56.dp)
                    .clickable {
                        controleur.session.allerAElement(m.cle)
                        surFermer()
                    }
                    .padding(horizontal = 16.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(
                    PreparationSetlist.repere(m) ?: "—",
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.widthIn(min = 44.dp),
                )
                Column(Modifier.weight(1f)) {
                    Text(
                        m.titre.ifEmpty { m.motif },
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = if (courant) FontWeight.Bold else null,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val detail = if (m.etat in PreparationSetlist.JOUABLES) m.libelle else m.motif
                    if (detail.isNotEmpty()) {
                        Text(
                            detail,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
                if (courant) {
                    Text(stringResource(R.string.lecture_en_cours), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                }
            }
        }
    }
}

/**
 * Sélecteur rapide (§12.6) : les autres parties de l'œuvre, celles de mon pupitre d'abord ; celles
 * qui ne sont pas sur la tablette sont grisées « pas sur la tablette ».
 */
@Composable
private fun PanneauParties(
    affichage: Affichage,
    controleur: ControleurLecture,
    contenu: ContenuLecture?,
    surChangerPartie: (String) -> Unit,
    surFermer: () -> Unit,
) {
    val oeuvre = oeuvreAffichee(affichage, contenu) ?: return
    val setlist = contenu as? ContenuLecture.Setlist
    var parties by remember(oeuvre) { mutableStateOf<List<PartieProposee>?>(null) }
    LaunchedEffect(oeuvre) { parties = controleur.chargement.autresParties(oeuvre, setlist?.ensemble) }
    Column {
        TitrePanneau(stringResource(R.string.lecture_parties_titre))
        val liste = parties ?: return@Column
        if (liste.isEmpty()) {
            Text(
                stringResource(R.string.lecture_parties_aucune),
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(16.dp),
            )
            return@Column
        }
        if (setlist != null) {
            Text(
                stringResource(R.string.lecture_parties_seance),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        }
        ListePanneau(liste, cle = { it.uuid }, parPage = 7, hauteurMax = 560.dp) { p ->
            val courante = p.uuid == affichage.partie?.uuid
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 56.dp)
                    .clickable(enabled = p.presente && !courante) {
                        if (setlist != null) {
                            controleur.lirePartieDansSetlist(oeuvre, p.uuid)
                            surFermer()
                        } else {
                            surChangerPartie(p.uuid)
                        }
                    }
                    .padding(horizontal = 16.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                val couleur = if (p.presente) MaterialTheme.colorScheme.onSurface else LocalNuancier.current.discret
                Column(Modifier.weight(1f)) {
                    Text(
                        p.libelle,
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = if (courante) FontWeight.Bold else null,
                        color = couleur,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val details = listOfNotNull(
                        if (p.correspond) stringResource(R.string.lecture_parties_correspond) else null,
                        if (!p.presente) stringResource(R.string.lecture_parties_absente) else null,
                    )
                    if (details.isNotEmpty()) {
                        Text(details.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = LocalNuancier.current.discret)
                    }
                }
                if (courante) Text(stringResource(R.string.lecture_en_cours), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}

/**
 * Une liste de panneau : à sa juste taille quand elle tient (pas de grand vide sous une setlist
 * courte), sinon défilante sur tablette et par pages sur liseuse ([ListeAdaptee]).
 */
@Composable
private fun <T> ListePanneau(
    elements: List<T>,
    cle: (T) -> Any,
    parPage: Int,
    hauteurMax: Dp,
    ligne: @Composable (T) -> Unit,
) {
    if (elements.size <= parPage) {
        // Défile si l'écran est trop bas (téléphone couché) : le dernier morceau reste atteignable.
        Column(defilementVertical().padding(vertical = 4.dp)) {
            for (e in elements) {
                key(cle(e)) {
                    ligne(e)
                    HorizontalDivider(thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)
                }
            }
        }
    } else {
        ListeAdaptee(elements, cle = cle, parPage = parPage, modifier = Modifier.heightIn(max = hauteurMax)) { ligne(it) }
    }
}

/** Réglages de la page affichée (répétition) : rotation, rognage, ordre de lecture. */
@Composable
private fun PanneauPage(affichage: Affichage, controleur: ControleurLecture, surEdition: (EditionPage) -> Unit) {
    val partie = affichage.partie ?: return
    val page = affichage.pages.firstOrNull() ?: return
    Column(defilementVertical().padding(bottom = 8.dp)) {
        TitrePanneau(stringResource(R.string.lecture_page_titre, page.affichee.page + 1))
        LigneZoom(affichage.zoom, controleur.session::cranZoom)
        if (!partie.modifiable) {
            Text(
                stringResource(R.string.lecture_page_recue),
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(16.dp),
            )
            return@Column
        }
        ActionPanneau(stringResource(R.string.lecture_tourner_page)) {
            controleur.ecritures.rotation(partie.uuid, page.affichee.page, (page.affichee.rotation + 90) % 360)
        }
        ActionPanneau(stringResource(R.string.lecture_rogner_page)) { surEdition(EditionPage.Rognage(partie, page)) }
        ActionPanneau(stringResource(R.string.lecture_ordre_lecture)) {
            surEdition(EditionPage.Ordre(partie, affichage.nbPages ?: partie.nbPagesFiche))
        }
    }
}

/** Agrandir sans pincer (liseuse, un seul doigt, lecteur d'écran) : « − », l'agrandissement, « + ». */
@Composable
private fun LigneZoom(zoom: Zoom, surCran: (plus: Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(stringResource(R.string.lecture_zoom_titre), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
        BoutonCran("−", R.string.lecture_zoom_moins, actif = zoom.cran(plus = false) != null, Modifier.testTag("zoom-moins")) { surCran(false) }
        Text(
            stringResource(R.string.lecture_zoom_pourcent, zoom.pourcent),
            style = MaterialTheme.typography.titleMedium,
            textAlign = TextAlign.Center,
            modifier = Modifier.widthIn(min = 64.dp).testTag("zoom-pourcent"),
        )
        BoutonCran("+", R.string.lecture_zoom_plus, actif = zoom.cran(plus = true) != null, Modifier.testTag("zoom-plus")) { surCran(true) }
    }
}

@Composable
private fun BoutonCran(signe: String, description: Int, actif: Boolean, modifier: Modifier, surClic: () -> Unit) {
    val dit = stringResource(description)
    TextButton(onClick = surClic, enabled = actif, modifier = modifier.size(56.dp, 48.dp).semantics { contentDescription = dit }) {
        Text(signe, style = MaterialTheme.typography.headlineSmall)
    }
}

@Composable
private fun ActionPanneau(texte: String, surClic: () -> Unit) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyLarge,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .clickable(onClick = surClic)
            .padding(horizontal = 16.dp, vertical = 12.dp),
    )
}

/**
 * « Concert aujourd'hui : passer en mode scène ? » : un bandeau, jamais une fenêtre. `reduit` : sur un petit
 * téléphone, une seule ligne basse (« Concert aujourd'hui » et les deux réponses), pour laisser voir la
 * dernière portée ; pas quand le texte est agrandi, il n'y tiendrait pas.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PropositionScene(surEntrer: () -> Unit, surRefuser: () -> Unit, modifier: Modifier = Modifier, reduit: Boolean = false) {
    val n = LocalNuancier.current
    val uneLigne = reduit && ecranEtroit && LocalDensity.current.fontScale <= 1.1f
    Surface(
        color = n.accentFond,
        contentColor = MaterialTheme.colorScheme.primary,
        border = BorderStroke(n.bordure, if (estEink) MaterialTheme.colorScheme.outline else n.ligne),
        modifier = modifier.fillMaxWidth().testTag("proposition-scene"),
    ) {
        val question: @Composable (Modifier) -> Unit = { m ->
            // Téléphone : la question seule, sur une ligne, pour tenir dans le blanc sous la page.
            val texte = if (ecranEtroit) R.string.lecture_proposition_scene_courte else R.string.lecture_proposition_scene
            Text(stringResource(texte), style = MaterialTheme.typography.bodyMedium, modifier = m.padding(vertical = 6.dp))
        }
        val marges = if (uneLigne) PaddingValues(horizontal = 6.dp) else ButtonDefaults.TextButtonContentPadding
        val reponses: @Composable () -> Unit = {
            TextButton(onClick = surRefuser, contentPadding = marges, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(stringResource(R.string.lecture_pas_maintenant), style = MaterialTheme.typography.labelLarge)
            }
            TextButton(onClick = surEntrer, contentPadding = marges, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(stringResource(R.string.lecture_entrer_scene), style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
            }
        }
        if (uneLigne) {
            Row(Modifier.padding(start = 12.dp, end = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.lecture_proposition_scene_reduite), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                reponses()
            }
        } else if (ecranEtroit) {
            Column(Modifier.padding(start = 16.dp, end = 8.dp, top = 4.dp)) {
                question(Modifier)
                FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) { reponses() }
            }
        } else {
            Row(
                Modifier.padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp).heightIn(min = 56.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                question(Modifier.weight(1f))
                reponses()
            }
        }
    }
}
