package fr.partitions.lecteur.lecture

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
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
import androidx.compose.runtime.CompositionLocalProvider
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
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
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.BoutonPas
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.ChoixSegments
import fr.partitions.lecteur.ui.composants.FiletReglages
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.LocalMargePage
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.composants.PanneauFlottant
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeePartagee
import fr.partitions.lecteur.ui.reglages.TextesLecture
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.titreBloc
import fr.partitions.lecteur.ui.theme.titreRangee
import fr.partitions.lecteur.ui.theme.valeurRangee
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
            if (surAnnoter != null) BoutonBarre(R.string.lecture_annoter, false, surClic = surAnnoter)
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
                if (surScene != null) BoutonBarre(R.string.lecture_scene, false, accent = true, surClic = surScene)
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

/** Un bouton de la barre : à l'encre, teinté tant que son panneau est ouvert (noir plein sur liseuse). `accent` : « Scène ». */
@Composable
private fun BoutonBarre(texte: Int, choisi: Boolean, accent: Boolean = false, surClic: () -> Unit) {
    val etroit = ecranEtroit
    val schema = MaterialTheme.colorScheme
    val plein = choisi && estEink
    TextButton(
        onClick = surClic,
        modifier = Modifier.heightIn(min = 48.dp).then(if (etroit) Modifier.widthIn(min = 48.dp) else Modifier),
        shape = LocalFormes.current.bouton,
        contentPadding = if (etroit) PaddingValues(horizontal = 6.dp) else ButtonDefaults.TextButtonContentPadding,
        colors = ButtonDefaults.textButtonColors(
            containerColor = if (plein) schema.primary else if (choisi) schema.primaryContainer else Color.Transparent,
            contentColor = if (plein) schema.onPrimary else if (choisi) schema.onPrimaryContainer else if (accent) schema.primary else schema.onSurface,
        ),
    ) { Text(stringResource(texte), style = MaterialTheme.typography.labelLarge, fontWeight = Graisses.BOUTON) }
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
        PanneauFlottant(Modifier.widthIn(max = 440.dp).heightIn(max = hauteurMax).testTag("panneau-${panneau.name.lowercase()}")) {
            CompositionLocalProvider(LocalMargePage provides 18.dp) {
                when (panneau) {
                    Panneau.AFFICHAGE -> PanneauAffichage(affichage, controleur, reglages)
                    Panneau.ALLER_A -> PanneauAllerA(affichage, controleur, surFermer)
                    Panneau.PARTIES -> PanneauParties(affichage, controleur, contenu, surChangerPartie, surFermer)
                    Panneau.PAGE -> PanneauPage(affichage, controleur, surEdition)
                }
            }
        }
    }
}

@Composable
private fun TitrePanneau(texte: String) {
    Text(
        texte,
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(start = 18.dp, end = 18.dp, top = 16.dp, bottom = 4.dp).semantics { heading() },
    )
}

/** Une ligne de panneau à toucher ; celle qu'on lit est teintée et cochée (noire sur liseuse). */
@Composable
private fun LignePanneau(titre: String, detail: String, courante: Boolean, actif: Boolean = true, numero: String? = null, surClic: () -> Unit) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    val plein = courante && estEink
    val encre = if (plein) schema.surface else if (courante) schema.onPrimaryContainer else if (actif) schema.onSurface else n.discret
    val encre2 = if (plein) schema.surface else if (actif || courante) schema.onSurfaceVariant else n.discret
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (plein) schema.onSurface else if (courante) schema.primaryContainer else Color.Transparent)
            .heightIn(min = 56.dp)
            .clickable(enabled = actif, onClick = surClic)
            .padding(horizontal = 18.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (numero != null) Text(numero, style = valeurRangee.chiffres, color = encre2, modifier = Modifier.widthIn(min = 34.dp))
        Column(Modifier.weight(1f)) {
            Text(titre, style = titreBloc, color = encre, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (detail.isNotEmpty()) Text(detail, style = valeurRangee, color = encre2, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (courante) Icon(painterResource(R.drawable.accueil_coche), contentDescription = stringResource(R.string.lecture_en_cours), tint = encre, modifier = Modifier.size(22.dp))
    }
}

/** Une phrase d'explication dans un panneau. */
@Composable
private fun NotePanneau(texte: String, modifier: Modifier = Modifier) = Text(
    texte,
    style = valeurRangee,
    color = MaterialTheme.colorScheme.onSurfaceVariant,
    modifier = modifier.padding(horizontal = 18.dp, vertical = 4.dp),
)

/** Les pages et le papier : réglages de la tablette (jamais synchronisés). Tout est visible et se choisit d'un seul toucher, sans menu. */
@Composable
private fun PanneauAffichage(affichage: Affichage, controleur: ControleurLecture, reglages: ReglagesAppareil) {
    val portee = rememberCoroutineScope()
    val eink = estEink
    fun choisirMode(m: ModePage) = portee.launch { controleur.conteneur.reglages.modifier { it.copy(modePage = m) } }
    fun choisirTheme(t: ThemeLecture) = portee.launch { controleur.conteneur.reglages.modifier { it.copy(themeLecture = t) } }
    val mode = reglages.modePage
    Carte(Modifier.verticalScroll(rememberScrollState()), cadre = false) {
        BlocCarte(stringResource(R.string.lecture_mode_de_page)) {
            RangeePartagee(Modifier.fillMaxWidth().selectableGroup()) {
                for ((type, icone) in TextesLecture.ICONES) TuileMode(type, icone, mode.type == type) { choisirMode(mode.copy(type = type)) }
            }
            // Une ligne, seulement si la page montrée n'est pas celle qu'on a choisie.
            when {
                mode.type != ModePage.DEFILEMENT && ecranBas -> NoteBloc(R.string.lecture_mode_ecran_bas, Modifier.testTag("mode-ecran-bas"))
                mode.type == ModePage.DEUX_PAGES && affichage.mode.type != ModePage.DEUX_PAGES -> NoteBloc(R.string.lecture_mode_deux_pages_portrait)
                mode.type == ModePage.DEFILEMENT && eink -> NoteBloc(R.string.lecture_mode_defilement_eink)
            }
        }
        if (mode.type == ModePage.DEUX_PAGES) {
            BlocCarte(stringResource(R.string.lecture_avance)) {
                ChoixSegments(
                    listOf(Option(1, stringResource(R.string.lecture_avance_une)), Option(2, stringResource(R.string.lecture_avance_deux))), mode.avance,
                ) { choisirMode(mode.copy(avance = it)) }
            }
        }
        BlocCarte(stringResource(R.string.lecture_theme), aide = if (eink) null else reglages.themeLecture.libelle) {
            ChoixTheme(reglages.themeLecture) { choisirTheme(it) }
        }
    }
}

@Composable
private fun NoteBloc(texte: Int, modifier: Modifier = Modifier) =
    Text(stringResource(texte), style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = modifier.padding(top = 10.dp))

/** Une façon de montrer les pages : son dessin et son nom. */
@Composable
private fun TuileMode(type: String, icone: Int, choisi: Boolean, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    val forme = LocalFormes.current.bouton
    val plein = choisi && estEink
    val encre = if (plein) schema.surface else if (choisi) schema.onPrimaryContainer else schema.onSurface
    Column(
        Modifier.clip(forme).background(if (plein) schema.onSurface else if (choisi) schema.primaryContainer else Color.Transparent)
            .selectable(choisi, role = Role.RadioButton, onClick = surClic).testTag("mode:$type").heightIn(min = 68.dp).padding(horizontal = 4.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Icon(painterResource(icone), contentDescription = null, tint = encre, modifier = Modifier.size(24.dp))
        Text(TextesLecture.court(type), style = MaterialTheme.typography.labelMedium, fontWeight = if (choisi) Graisses.FORT else Graisses.CHOIX, color = encre, textAlign = TextAlign.Center, maxLines = 1)
    }
}

/** La liste de la setlist (« aller à »), aussi en scène. */
@Composable
private fun PanneauAllerA(affichage: Affichage, controleur: ControleurLecture, surFermer: () -> Unit) {
    val morceaux by controleur.session.morceaux.collectAsState()
    Column {
        TitrePanneau(stringResource(R.string.lecture_aller_a_titre))
        ListePanneau(morceaux, cle = { it.cle }, parPage = 7, hauteurMax = 640.dp) { m ->
            LignePanneau(
                titre = m.titre.ifEmpty { m.motif },
                detail = if (m.etat in PreparationSetlist.JOUABLES) m.libelle else m.motif,
                courante = m.cle == affichage.element,
                numero = PreparationSetlist.repere(m) ?: "—",
            ) {
                controleur.session.allerAElement(m.cle)
                surFermer()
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
            NotePanneau(stringResource(R.string.lecture_parties_aucune), Modifier.padding(bottom = 14.dp))
            return@Column
        }
        if (setlist != null) {
            NotePanneau(stringResource(R.string.lecture_parties_seance))
        }
        ListePanneau(liste, cle = { it.uuid }, parPage = 7, hauteurMax = 560.dp) { p ->
            val courante = p.uuid == affichage.partie?.uuid
            LignePanneau(
                titre = p.libelle,
                detail = listOfNotNull(
                    if (p.correspond) stringResource(R.string.lecture_parties_correspond) else null,
                    if (!p.presente) stringResource(R.string.lecture_parties_absente) else null,
                ).joinToString(" · "),
                courante = courante,
                actif = p.presente && !courante,
            ) {
                if (setlist != null) {
                    controleur.lirePartieDansSetlist(oeuvre, p.uuid)
                    surFermer()
                } else {
                    surChangerPartie(p.uuid)
                }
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
            elements.forEachIndexed { i, e ->
                key(cle(e)) {
                    if (i > 0) FiletReglages()
                    ligne(e)
                }
            }
        }
    } else {
        ListeAdaptee(elements, cle = cle, parPage = parPage, modifier = Modifier.heightIn(max = hauteurMax)) { ligne(it) }
    }
}

/** Réglages de la page affichée (répétition) : agrandir, rotation, rognage, ordre de lecture. */
@Composable
private fun PanneauPage(affichage: Affichage, controleur: ControleurLecture, surEdition: (EditionPage) -> Unit) {
    val partie = affichage.partie ?: return
    val page = affichage.pages.firstOrNull() ?: return
    Column(defilementVertical()) {
        TitrePanneau(stringResource(R.string.lecture_page_titre, page.affichee.page + 1))
        Carte(cadre = false) {
            LigneZoom(affichage.zoom, controleur.session::cranZoom)
            if (!partie.modifiable) {
                NotePanneau(stringResource(R.string.lecture_page_recue), Modifier.padding(vertical = 10.dp))
            } else {
                Rangee(stringResource(R.string.lecture_tourner_page), icone = R.drawable.ic_tourner, fin = {}) {
                    controleur.ecritures.rotation(partie.uuid, page.affichee.page, (page.affichee.rotation + 90) % 360)
                }
                Rangee(stringResource(R.string.lecture_rogner_page), icone = R.drawable.ic_rogner) { surEdition(EditionPage.Rognage(partie, page)) }
                Rangee(stringResource(R.string.lecture_ordre_lecture), icone = R.drawable.accueil_setlists) {
                    surEdition(EditionPage.Ordre(partie, affichage.nbPages ?: partie.nbPagesFiche))
                }
            }
        }
    }
}

/** Agrandir sans pincer (liseuse, un seul doigt, lecteur d'écran) : « − », l'agrandissement, « + ». */
@Composable
private fun LigneZoom(zoom: Zoom, surCran: (plus: Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = 18.dp, end = 16.dp, top = 6.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(stringResource(R.string.lecture_zoom_titre), style = titreRangee, modifier = Modifier.weight(1f))
        BoutonPas("−", stringResource(R.string.lecture_zoom_moins), actif = zoom.cran(plus = false) != null, Modifier.testTag("zoom-moins")) { surCran(false) }
        Text(
            stringResource(R.string.lecture_zoom_pourcent, zoom.pourcent),
            style = MaterialTheme.typography.titleSmall.chiffres,
            textAlign = TextAlign.Center,
            modifier = Modifier.widthIn(min = 64.dp).testTag("zoom-pourcent"),
        )
        BoutonPas("+", stringResource(R.string.lecture_zoom_plus), actif = zoom.cran(plus = true) != null, Modifier.testTag("zoom-plus")) { surCran(true) }
    }
}

/**
 * « Concert aujourd'hui : passer en mode scène ? » : un bandeau, jamais une fenêtre. `reduit` : sur un petit
 * téléphone, une seule ligne basse (« Concert aujourd'hui » et les deux réponses), pour laisser voir la
 * dernière portée ; pas quand le texte est agrandi, il n'y tiendrait pas.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PropositionScene(surEntrer: () -> Unit, surRefuser: () -> Unit, modifier: Modifier = Modifier, reduit: Boolean = false) {
    val schema = MaterialTheme.colorScheme
    val uneLigne = reduit && ecranEtroit && LocalDensity.current.fontScale <= 1.1f
    Surface(
        color = LocalNuancier.current.doux,
        contentColor = schema.onSurface,
        // Sur liseuse le fond est blanc comme la page : un cadre l'en détache.
        border = if (estEink) BorderStroke(LocalNuancier.current.bordure, schema.outline) else null,
        modifier = modifier.fillMaxWidth().testTag("proposition-scene"),
    ) {
        val question: @Composable (Modifier) -> Unit = { m ->
            // Téléphone : la question seule, sur une ligne, pour tenir dans le blanc sous la page.
            val texte = if (ecranEtroit) R.string.lecture_proposition_scene_courte else R.string.lecture_proposition_scene
            Text(stringResource(texte), style = MaterialTheme.typography.bodyMedium, modifier = m.padding(vertical = 6.dp))
        }
        val marges = if (uneLigne) PaddingValues(horizontal = 6.dp) else ButtonDefaults.TextButtonContentPadding
        val reponses: @Composable () -> Unit = {
            TextButton(surRefuser, Modifier.heightIn(min = 48.dp), contentPadding = marges, colors = ButtonDefaults.textButtonColors(contentColor = schema.onSurfaceVariant)) {
                Text(stringResource(R.string.lecture_pas_maintenant), style = MaterialTheme.typography.labelLarge)
            }
            TextButton(onClick = surEntrer, contentPadding = marges, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(stringResource(R.string.lecture_entrer_scene), style = MaterialTheme.typography.labelLarge, fontWeight = Graisses.ACTIF)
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
