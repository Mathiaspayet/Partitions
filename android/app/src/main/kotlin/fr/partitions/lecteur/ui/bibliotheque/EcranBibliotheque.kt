package fr.partitions.lecteur.ui.bibliotheque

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
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.maj.BandeauMiseAJour
import fr.partitions.lecteur.scene.RepereScene
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.etat.BandeauEtat
import fr.partitions.lecteur.ui.etat.SituationSynchro
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.etat.situationSynchro
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteRecues
import fr.partitions.lecteur.ui.navigation.RouteReglages
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.navigation.RouteSetlists
import fr.partitions.lecteur.ui.setlists.EtatSetlistHorsLigne
import fr.partitions.lecteur.ui.setlists.EtiquetteEtat
import fr.partitions.lecteur.ui.setlists.LigneSetlist
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import java.time.Duration
import java.time.Instant
import java.time.LocalDate

/**
 * Les rubriques de l'accueil (colonne de gauche). Gardées sous forme de texte pour survivre à une
 * rotation de l'écran : "accueil", "favoris", "recents", "recues", "toutes" ou "formation:<uuid>".
 */
object Rubriques {
    const val ACCUEIL = "accueil"
    const val FAVORIS = "favoris"
    const val RECENTS = "recents"
    const val RECUES = "recues"
    const val TOUTES = "toutes"
    private const val PREFIXE_FORMATION = "formation:"

    fun formation(uuid: String) = PREFIXE_FORMATION + uuid
    fun ensemble(rubrique: String): String? = rubrique.removePrefix(PREFIXE_FORMATION).takeIf { rubrique.startsWith(PREFIXE_FORMATION) }
}

/** Au-delà de ce délai, une annotation pas encore envoyée au NAS mérite un bandeau (L1). */
val DELAI_ANNOTATIONS: Duration = Duration.ofHours(24)

/** Tout ce que l'accueil affiche, lu en continu dans la base locale (jamais sur le réseau). */
private class DonneesAccueil(conteneur: Conteneur, source: SourceBibliotheque) {
    val etat = conteneur.bibliotheque.etatSynchro()
    val profils = conteneur.bibliotheque.profils()
    val formations = source.formations()
    val catalogue = source.catalogue()
    val setlists = source.setlistsAVenir()
    val recentes = source.recentes()
    val recues = source.recues()
}

/**
 * L'écran d'accueil (L1, L8) : mes formations et leur répertoire, les setlists à venir et leur état
 * hors ligne, les partitions ouvertes récemment, les favoris, les partitions reçues pas encore rangées
 * et la recherche instantanée. Tout vient de la tablette : il marche NAS éteint.
 *
 * Sur un grand écran, les rubriques sont dans une colonne à gauche ; sur un écran étroit, dans une
 * rangée de boutons en haut. Les bandeaux discrets (annotations en attente, NAS hors de portée, mise
 * à jour) ne s'affichent jamais en mode scène ; à leur place, le repère « Mode scène » et sa sortie
 * ([RepereScene]).
 */
@Composable
fun EcranBibliotheque(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val flux = remember(source) { DonneesAccueil(conteneur, source) }
    val etat by flux.etat.collectAsState(initial = null)
    // null : la base n'a pas encore répondu (jamais confondu avec « aucune »).
    val profilsLus by flux.profils.collectAsState(initial = null)
    val formationsLues by flux.formations.collectAsState(initial = null)
    val catalogue by flux.catalogue.collectAsState(initial = null)
    val oeuvres = catalogue?.oeuvres
    val parties = catalogue?.parties.orEmpty()
    val recuesLues by flux.recues.collectAsState(initial = null)
    // Un écran ne s'affiche pas par morceaux (§12.9) : rubriques (formations, nombres), sous-titre (nom
    // du compte) et contenu attendent ensemble la première réponse de la base, puis arrivent d'un coup.
    // Sinon les formations s'insèrent dans la colonne après coup : second rafraîchissement sur une
    // liseuse, et les liens du bas (« Synchronisation », « Réglages ») descendent sous le doigt.
    // Les bandeaux aussi : arrivés après coup, ils feraient descendre « Jouer la setlist » sous le doigt.
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val maintenant = remember { conteneur.horloges.maintenant() }
    val avis = lireAvis(conteneur, maintenant)
    val lu = etat != null && catalogue != null && profilsLus != null && formationsLues != null && recuesLues != null && (enScene || avis != null)
    val profils = profilsLus.orEmpty()
    val formations = formationsLues.orEmpty()
    val recues = recuesLues.orEmpty()
    var rubrique by rememberSaveable { mutableStateOf(Rubriques.ACCUEIL) }
    var recherche by rememberSaveable { mutableStateOf("") }

    val moi = etat?.utilisateur
    val nomMoi = profils.firstOrNull { it.uuid == moi }?.nomAffiche
    val sousTitre = when {
        !lu -> "" // sa ligne est gardée : la barre ne grandit pas ensuite en poussant le repère de scène
        moi == null -> stringResource(R.string.bibliotheque_pas_reliee)
        else -> listOfNotNull(
            nomMoi,
            Formats.instant(etat?.derniereSynchro)?.let { stringResource(R.string.bibliotheque_synchronisee, Formats.moment(it, maintenant)) }
                ?: stringResource(R.string.bibliotheque_jamais_synchronisee),
        ).joinToString(" · ")
    }
    val liste = oeuvres.orEmpty()
    val rubriques = listOf(
        EntreeRubrique(Rubriques.ACCUEIL, stringResource(R.string.bibliotheque_rubrique_accueil), null),
    ) + formations.map { f ->
        EntreeRubrique(Rubriques.formation(f.formation.uuid), f.formation.nom, f.nbEnCours, groupe = if (f.mienne) 1 else 2, couleur = f.formation.couleur)
    } + listOf(
        EntreeRubrique(Rubriques.FAVORIS, stringResource(R.string.bibliotheque_rubrique_favoris), liste.count { it.favori }),
        EntreeRubrique(Rubriques.RECENTS, stringResource(R.string.bibliotheque_rubrique_recents), null),
        EntreeRubrique(Rubriques.RECUES, stringResource(R.string.bibliotheque_rubrique_recues), recues.size),
        EntreeRubrique(Rubriques.TOUTES, stringResource(R.string.bibliotheque_rubrique_toutes), liste.size),
    )
    // Une formation disparue (archivée, retirée du périmètre) : retour à l'accueil.
    if (rubriques.none { it.cle == rubrique } && formations.isNotEmpty()) rubrique = Rubriques.ACCUEIL
    val liens = listOf(
        stringResource(R.string.bibliotheque_lien_setlists) to { navigateur.aller(RouteSetlists) },
        stringResource(R.string.bibliotheque_lien_synchro) to { navigateur.aller(RouteEtatSynchro) },
        stringResource(R.string.bibliotheque_lien_reglages) to { navigateur.aller(RouteReglages) },
        stringResource(R.string.bibliotheque_lien_aide) to { navigateur.aller(RouteAide) },
    )

    EcranAvecBarre(
        titre = stringResource(R.string.bibliotheque_titre),
        sousTitre = sousTitre,
        modifier = Modifier.testTag("ecran:Bibliothèque"),
    ) {
        Column(Modifier.fillMaxSize()) {
            // En scène (relance de l'appli, « Revenir » d'une partie illisible) : le dire, la sortie et
            // « Reprendre », sans attendre la base (une grande bibliothèque est longue à lire, §12.10).
            RepereScene(navigateur)
            if (!lu) Chargement() else TirerPourSynchroniser(Modifier.weight(1f).fillMaxWidth()) {
                BoxWithConstraints(Modifier.fillMaxSize()) {
                    val large = maxWidth >= 600.dp
                    val contenu: @Composable (Modifier) -> Unit = { m ->
                        Column(m.fillMaxHeight()) {
                            ChampRecherche(recherche, { recherche = it }, Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 4.dp))
                            // Tablette pas encore reliée : l'écran vide le dit déjà (et le bouton « Relier la tablette »).
                            if (!enScene && avis != null) Bandeaux(avis, navigateur, etatSynchro = !(moi == null && liste.isEmpty()))
                            Box(Modifier.weight(1f).fillMaxWidth()) {
                                when {
                                    oeuvres == null -> Chargement()
                                    recherche.isNotBlank() -> {
                                        val resultats = remember(recherche, liste, recues) { rechercher(recherche, liste, recues) }
                                        ResultatsRecherche(recherche, resultats, parties, maintenant, navigateur)
                                    }
                                    moi == null && liste.isEmpty() -> EcranVide(
                                        titre = stringResource(R.string.bibliotheque_pas_reliee_titre),
                                        message = stringResource(R.string.bibliotheque_pas_reliee_message),
                                        action = stringResource(R.string.bibliotheque_relier),
                                        surAction = { navigateur.aller(RouteAppairage()) },
                                    )
                                    else -> key(rubrique) {
                                        ContenuRubrique(rubrique, flux, source, liste, parties, recues, formations, maintenant, navigateur) { rubrique = it }
                                    }
                                }
                            }
                        }
                    }
                    if (large) {
                        Row(Modifier.fillMaxSize()) {
                            ColonneRubriques(rubriques, rubrique, { rubrique = it; recherche = "" }, liens, Modifier.width(if (estEink) 250.dp else 270.dp))
                            VerticalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
                            contenu(Modifier.weight(1f))
                        }
                    } else {
                        Column(Modifier.fillMaxSize()) {
                            RangeeRubriques(rubriques, rubrique, { rubrique = it; recherche = "" }, liens)
                            HorizontalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
                            contenu(Modifier.weight(1f))
                        }
                    }
                }
            }
        }
    }
}

/** Une rubrique de la colonne de gauche. `groupe` : 0 en tête, 1 mes formations, 2 les autres, 3 la suite. */
private data class EntreeRubrique(
    val cle: String,
    val titre: String,
    val compte: Int?,
    val groupe: Int = if (cle.startsWith("formation:")) 1 else if (cle == Rubriques.ACCUEIL) 0 else 3,
    val couleur: String? = null,
)

/** Ce que disent les bandeaux de l'accueil. */
private class Avis(val situation: SituationSynchro, val enAttente: Int, val nasInjoignable: Boolean)

/** Lit ce que disent les bandeaux ; null : tout n'est pas encore lu. */
@Composable
private fun lireAvis(conteneur: Conteneur, maintenant: Instant): Avis? {
    val situation = situationSynchro(conteneur)
    val enAttente by remember(conteneur, maintenant) {
        conteneur.bibliotheque.annotationsEnAttenteDepuis(maintenant.minus(DELAI_ANNOTATIONS))
    }.collectAsState(initial = null)
    val nasInjoignable by remember(conteneur) { ServicesBibliotheque.synchro(conteneur).nasInjoignable }.collectAsState(initial = null)
    return Avis(situation ?: return null, enAttente ?: return null, nasInjoignable ?: return null)
}

/**
 * Les bandeaux discrets de l'accueil (jamais rouges, jamais en scène). `etatSynchro = false` : sans le
 * bandeau d'état de la synchro (tablette pas encore reliée, que l'écran vide dit déjà).
 */
@Composable
private fun Bandeaux(avis: Avis, navigateur: Navigateur, etatSynchro: Boolean = true) {
    val enAttente = avis.enAttente
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (etatSynchro) BandeauEtat(Modifier.fillMaxWidth(), annotationsEtNas = false, situation = avis.situation)
        BandeauMiseAJour(Modifier.fillMaxWidth())
        if (enAttente > 0) {
            BandeauInfo(
                texte = pluralStringResource(R.plurals.bibliotheque_annotations_en_attente, enAttente, enAttente),
                ton = TonBandeau.ATTENTION,
                action = stringResource(R.string.bibliotheque_details),
                surAction = { navigateur.aller(RouteEtatSynchro) },
                modifier = Modifier.testTag("bandeau-annotations"),
            )
        }
        if (avis.nasInjoignable) {
            BandeauInfo(
                texte = stringResource(R.string.bibliotheque_nas_injoignable),
                ton = TonBandeau.INFO,
                modifier = Modifier.testTag("bandeau-nas"),
            )
        }
    }
}

/** La colonne des rubriques (grand écran) : accueil, formations, favoris…, puis les autres écrans. */
@Composable
private fun ColonneRubriques(
    rubriques: List<EntreeRubrique>,
    choisie: String,
    surChoix: (String) -> Unit,
    liens: List<Pair<String, () -> Unit>>,
    modifier: Modifier = Modifier,
) {
    Column(modifier.fillMaxHeight().then(defilementVertical()).padding(vertical = 8.dp).testTag("rubriques")) {
        var groupe = -1
        for (r in rubriques) {
            if (r.groupe != groupe) {
                when (r.groupe) {
                    1 -> TitreGroupe(stringResource(R.string.bibliotheque_mes_formations))
                    2 -> TitreGroupe(stringResource(R.string.bibliotheque_autres_formations))
                    3 -> HorizontalDivider(Modifier.padding(vertical = 6.dp, horizontal = 12.dp), color = LocalNuancier.current.ligne)
                }
                groupe = r.groupe
            }
            LigneRubrique(r, r.cle == choisie) { surChoix(r.cle) }
        }
        HorizontalDivider(Modifier.padding(vertical = 6.dp, horizontal = 12.dp), color = LocalNuancier.current.ligne)
        for ((texte, action) in liens) {
            Row(
                Modifier.fillMaxWidth().heightIn(min = if (estEink) 56.dp else 48.dp).clickable(onClick = action).padding(horizontal = 20.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(texte, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}

@Composable
private fun TitreGroupe(texte: String) {
    Text(
        texte.uppercase(),
        style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = 20.dp, end = 12.dp, top = 14.dp, bottom = 4.dp),
    )
}

/** Une rubrique : sélectionnée, elle est surlignée (encadrée et en gras sur liseuse). */
@Composable
private fun LigneRubrique(rubrique: EntreeRubrique, choisie: Boolean, surClic: () -> Unit) {
    val n = LocalNuancier.current
    val forme = MaterialTheme.shapes.small
    Row(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 1.dp)
            .heightIn(min = if (estEink) 56.dp else 48.dp)
            .then(
                when {
                    !choisie -> Modifier
                    estEink -> Modifier.border(n.bordure * 2, MaterialTheme.colorScheme.onSurface, forme)
                    else -> Modifier.background(n.accentFond, forme)
                },
            )
            .clickable(onClick = surClic)
            .padding(horizontal = 12.dp)
            .testTag("rubrique:${rubrique.cle}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        val couleur = rubrique.couleur?.let { lireCouleur(it) }
        if (couleur != null && !estEink) {
            Box(Modifier.size(10.dp).background(couleur, CircleShape))
        }
        Text(
            rubrique.titre,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = if (choisie) FontWeight.Bold else FontWeight.Medium,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        if (rubrique.compte != null) {
            Text(rubrique.compte.toString(), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** La rangée de rubriques des écrans étroits (défilement horizontal), puis les autres écrans. */
@Composable
private fun RangeeRubriques(rubriques: List<EntreeRubrique>, choisie: String, surChoix: (String) -> Unit, liens: List<Pair<String, () -> Unit>>) {
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp, vertical = 6.dp).testTag("rubriques"),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        for (r in rubriques) {
            if (r.cle == choisie) {
                BoutonPrincipal(r.titre, { surChoix(r.cle) }, Modifier.testTag("rubrique:${r.cle}"))
            } else {
                BoutonSecondaire(r.titre, { surChoix(r.cle) }, Modifier.testTag("rubrique:${r.cle}"))
            }
        }
        for ((texte, action) in liens) BoutonTexte(texte, action)
    }
}

/** "#1E88E5" → la couleur ; null si le texte n'est pas une couleur. */
fun lireCouleur(texte: String): Color? {
    val hex = texte.trim().removePrefix("#")
    if (hex.length != 6) return null
    return hex.toLongOrNull(16)?.let { Color(0xFF000000 or it) }
}

/** Le contenu de la rubrique choisie. */
@Composable
private fun ContenuRubrique(
    rubrique: String,
    flux: DonneesAccueil,
    source: SourceBibliotheque,
    oeuvres: List<OeuvreResume>,
    parties: Map<String, PartieResume>,
    recues: List<EnvoiImport>,
    formations: List<FormationAccueil>,
    maintenant: Instant,
    navigateur: Navigateur,
    surRubrique: (String) -> Unit,
) {
    val ensemble = Rubriques.ensemble(rubrique)
    when {
        ensemble != null -> {
            val formation = formations.firstOrNull { it.formation.uuid == ensemble }
            RepertoireFormation(ensemble, formation?.formation?.nom.orEmpty(), "", navigateur, Modifier.fillMaxSize()) {
                formation?.let { f ->
                    Column(Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp)) {
                        Text(f.formation.nom, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(detailFormation(f), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
        rubrique == Rubriques.FAVORIS -> ListeOeuvres(oeuvres.filter { it.favori }, parties, null, navigateur, Modifier.testTag("favoris")) {
            EcranVide(stringResource(R.string.bibliotheque_favoris_vide_titre), stringResource(R.string.bibliotheque_favoris_vide_message))
        }
        rubrique == Rubriques.TOUTES -> ListeOeuvres(oeuvres, parties, null, navigateur, Modifier.testTag("toutes")) {
            EcranVide(stringResource(R.string.bibliotheque_vide_titre), stringResource(R.string.bibliotheque_vide_message))
        }
        rubrique == Rubriques.RECENTS -> {
            // null : la base n'a pas encore répondu (jamais « Aucune partition ouverte récemment » à tort).
            val recentesLues by flux.recentes.collectAsState(initial = null)
            val recentes = recentesLues
            if (recentes == null) {
                Chargement()
            } else if (recentes.isEmpty()) {
                EcranVide(stringResource(R.string.bibliotheque_recents_vide_titre), stringResource(R.string.bibliotheque_recents_vide_message))
            } else {
                BoxWithConstraints(Modifier.fillMaxSize()) {
                    ListeAdaptee(recentes, cle = { it.partie.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { r ->
                        LigneRecente(r, maintenant, navigateur)
                    }
                }
            }
        }
        rubrique == Rubriques.RECUES -> Column(Modifier.fillMaxSize()) {
            val explication: @Composable (Modifier) -> Unit = { m ->
                Text(
                    stringResource(R.string.bibliotheque_recues_explication),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = m,
                )
            }
            val gerer: @Composable () -> Unit = {
                BoutonTexte(stringResource(R.string.bibliotheque_gerer_recues), { navigateur.aller(RouteRecues) })
            }
            if (ecranEtroit) {
                explication(Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp))
                gerer()
            } else {
                Row(
                    Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    explication(Modifier.weight(1f))
                    gerer()
                }
            }
            if (recues.isEmpty()) {
                EcranVide(stringResource(R.string.bibliotheque_recues_vide_titre), stringResource(R.string.bibliotheque_recues_vide_message))
            } else {
                BoxWithConstraints(Modifier.weight(1f)) {
                    ListeAdaptee(recues, cle = { it.uuid }, parPage = lignesParPage(maxHeight, hauteurLigne + 4.dp)) { r ->
                        LigneRecue(r, maintenant, navigateur)
                    }
                }
            }
        }
        else -> Accueil(flux, source, oeuvres, recues, formations, maintenant, navigateur, surRubrique)
    }
}

/**
 * La rubrique « Accueil » : la setlist du jour en grand, les setlists à venir avec leur état hors
 * ligne, les partitions ouvertes récemment, et un rappel des partitions reçues.
 */
@Composable
private fun Accueil(
    flux: DonneesAccueil,
    source: SourceBibliotheque,
    oeuvres: List<OeuvreResume>,
    recues: List<EnvoiImport>,
    formations: List<FormationAccueil>,
    maintenant: Instant,
    navigateur: Navigateur,
    surRubrique: (String) -> Unit,
) {
    // null : la base n'a pas encore répondu (rien n'est affiché à tort, comme « Aucune setlist prévue »).
    val setlistsLues by flux.setlists.collectAsState(initial = null)
    val recentesLues by flux.recentes.collectAsState(initial = null)
    val setlists = setlistsLues.orEmpty()
    val recentes = recentesLues.orEmpty()
    val aujourdHui = remember(source) { source.aujourdHui() }
    val duJour = setlists.filter { it.date == aujourdHui }
    val aVenir = setlists.filter { it.date != aujourdHui }
    val montrees = duJour.take(2) + aVenir.take(if (estEink) 2 else 3)
    val etats by remember(montrees.map { it.uuid }) { source.etatsSetlists(montrees.map { it.uuid }) }.collectAsState(initial = emptyMap())
    val noms = formations.associate { it.formation.uuid to it.formation.nom }

    // L'accueil attend que la base ait répondu. Sur une liseuse, il attend aussi l'état hors ligne des
    // setlists montrées : chaque changement de l'écran y est un rafraîchissement, l'accueil s'affiche
    // donc une seule fois, complet (pas d'étiquettes « Prête hors ligne » qui arrivent après coup).
    if (setlistsLues == null || recentesLues == null || (estEink && !montrees.all { it.uuid in etats })) {
        Chargement()
        return
    }
    if (oeuvres.isEmpty() && setlists.isEmpty() && recues.isEmpty()) {
        EcranVide(stringResource(R.string.bibliotheque_vide_titre), stringResource(R.string.bibliotheque_vide_message))
        return
    }
    Column(Modifier.fillMaxSize().then(defilementVertical()).padding(bottom = 16.dp).testTag("accueil")) {
        for (s in duJour.take(2)) {
            CarteDuJour(s, etats[s.uuid], aujourdHui, noms[s.ensemble], navigateur)
        }
        EnTeteSection(
            stringResource(R.string.bibliotheque_setlists_a_venir),
            action = stringResource(R.string.bibliotheque_toutes_setlists),
            surAction = { navigateur.aller(RouteSetlists) },
        )
        val suivantes = aVenir.take(if (estEink) 2 else 3)
        if (suivantes.isEmpty()) {
            TexteDiscret(stringResource(R.string.bibliotheque_aucune_setlist_a_venir))
        }
        for (s in suivantes) {
            LigneSetlist(s, etats[s.uuid], aujourdHui, { navigateur.aller(RouteSetlist(s.uuid)) }, formation = noms[s.ensemble])
            HorizontalDivider(Modifier.padding(horizontal = 16.dp), color = LocalNuancier.current.ligne)
        }
        EnTeteSection(
            stringResource(R.string.bibliotheque_ouvertes_recemment),
            action = if (recentes.size > 3) stringResource(R.string.bibliotheque_voir_tout) else null,
            surAction = { surRubrique(Rubriques.RECENTS) },
        )
        if (recentes.isEmpty()) {
            TexteDiscret(stringResource(R.string.bibliotheque_recents_vide_message))
        }
        for (r in recentes.take(3)) {
            LigneRecente(r, maintenant, navigateur)
        }
        if (recues.isNotEmpty()) {
            EnTeteSection(stringResource(R.string.bibliotheque_rubrique_recues))
            LigneSimple(
                titre = pluralStringResource(R.plurals.bibliotheque_recues_attente, recues.size, recues.size),
                detail = stringResource(R.string.bibliotheque_recues_explication),
                surClic = { surRubrique(Rubriques.RECUES) },
                modifier = Modifier.testTag("rappel-recues"),
            )
        }
    }
}

@Composable
private fun TexteDiscret(texte: String) {
    Text(
        texte,
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

/** La setlist du jour, en grand : quand, où, son état hors ligne, et « Jouer la setlist ». */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CarteDuJour(setlist: SetlistResume, etat: EtatSetlistHorsLigne?, aujourdHui: LocalDate, formation: String?, navigateur: Navigateur) {
    val n = LocalNuancier.current
    Surface(
        shape = MaterialTheme.shapes.medium,
        color = if (estEink) MaterialTheme.colorScheme.surface else n.accentFond,
        border = androidx.compose.foundation.BorderStroke(n.bordure, if (estEink) MaterialTheme.colorScheme.onSurface else n.accentFond),
        modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp).testTag("carte-du-jour"),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                stringResource(R.string.bibliotheque_aujourdhui).uppercase(),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (ecranEtroit) {
                Text(setlist.titre, style = MaterialTheme.typography.headlineSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                EtiquetteEtat(etat)
            } else {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        setlist.titre,
                        style = MaterialTheme.typography.headlineSmall,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    EtiquetteEtat(etat)
                }
            }
            Text(
                listOfNotNull(Formats.quandEtOu(setlist.date, setlist.heure, setlist.lieu, aujourdHui), formation).joinToString(" · "),
                style = MaterialTheme.typography.bodyLarge,
            )
            Spacer(Modifier.height(4.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                val premier = etat?.premier
                BoutonPrincipal(
                    stringResource(R.string.bibliotheque_jouer_setlist),
                    { navigateur.aller(RouteLecture(setlist = setlist.uuid, element = premier?.cle)) },
                    actif = premier != null,
                )
                BoutonSecondaire(stringResource(R.string.bibliotheque_voir_setlist), { navigateur.aller(RouteSetlist(setlist.uuid)) })
            }
        }
    }
}
