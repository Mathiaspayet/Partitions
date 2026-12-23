package fr.partitions.lecteur.ui.setlists

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.noyau.modeles.DonneesSetlist
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json

/** Le JSON des brouillons gardés pendant une rotation de l'écran. */
private val jsonBrouillon = Json { ignoreUnknownKeys = true; encodeDefaults = true }

private fun encoder(d: DonneesSetlist?): String? = d?.let { jsonBrouillon.encodeToString(DonneesSetlist.serializer(), it) }

private fun decoder(texte: String?): DonneesSetlist? = texte?.let { runCatching { jsonBrouillon.decodeFromString(DonneesSetlist.serializer(), it) }.getOrNull() }

/** Le panneau ouvert à la place des listes (jamais de fenêtre surgissante). */
private object Panneaux {
    const val MORCEAU = "morceau"
    const val RECUE = "recue"
    const val NOUVEAU_TEXTE = "texte"
    const val NOUVELLE_PAUSE = "pause"
    const val MODIFIER = "modifier:"
}

/**
 * Créer ou modifier une setlist sur la tablette, hors ligne (§12.11) : titre, formation, date,
 * heure, lieu, notes ; ajouter un morceau (recherche locale) ou une partition reçue, une pause ou un
 * texte ; retirer ; réordonner (glisser sur tablette classique, ▲ ▼ sur liseuse) ; « enchaîner ».
 *
 * Rien n'est écrit avant « Enregistrer » ; l'écriture passe par `conteneur.ecritures` (version
 * locale incrémentée, envoyée au NAS à la prochaine synchro). En mode scène, on ne modifie pas.
 */
@Composable
fun EcranEditionSetlist(route: RouteEditionSetlist, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val nouvelle = route.setlist == null
    val titreEcran = stringResource(if (nouvelle) R.string.setlists_titre_nouvelle else R.string.setlists_titre_modifier)
    val tag = if (nouvelle) "ecran:Nouvelle setlist" else "ecran:Modifier la setlist"
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    // null : pas encore lues. L'éditeur les attend (§12.9) : sinon chaque morceau se dirait d'abord
    // « Œuvre supprimée », et « Ajouter une partition reçue » pousserait les autres boutons.
    val formationsLues by remember(source) { source.formations() }.collectAsState(initial = null)
    val oeuvresLues by remember(source) { conteneur.bibliotheque.oeuvres() }.collectAsState(initial = null)
    val recuesLues by remember(source) { source.recues() }.collectAsState(initial = null)
    val formations = formationsLues.orEmpty()
    val oeuvres = oeuvresLues.orEmpty()
    val recues = recuesLues.orEmpty()
    val lu = formationsLues != null && oeuvresLues != null && recuesLues != null
    val portee = rememberCoroutineScope()

    // L'état de l'éditeur, gardé pendant une rotation (texte JSON).
    var origineTexte by rememberSaveable { mutableStateOf<String?>(null) }
    var brouillonTexte by rememberSaveable { mutableStateOf<String?>(null) }
    var introuvable by rememberSaveable { mutableStateOf(false) }
    var saisies by rememberSaveable(stateSaver = SaverSaisies) { mutableStateOf<SaisiesTexte?>(null) }
    var selection by rememberSaveable { mutableStateOf<String?>(null) }
    var panneau by rememberSaveable { mutableStateOf<String?>(null) }
    var dernierAjout by rememberSaveable { mutableStateOf<String?>(null) }
    var onglet by rememberSaveable { mutableStateOf(if (nouvelle) 0 else 1) }
    var enCours by remember { mutableStateOf(false) }
    var erreur by rememberSaveable { mutableStateOf<String?>(null) }
    var confirmerAbandon by rememberSaveable { mutableStateOf(false) }

    val origine = remember(origineTexte) { decoder(origineTexte) }
    val brouillon = remember(brouillonTexte) { decoder(brouillonTexte) }
    fun changer(d: DonneesSetlist) {
        brouillonTexte = encoder(d)
    }

    // Chargement initial : la setlist à modifier, ou une nouvelle (ma formation principale proposée).
    LaunchedEffect(route) {
        if (origineTexte != null || introuvable) return@LaunchedEffect
        val depart = if (route.setlist == null) {
            DonneesSetlist(type = "concert", ensemble = source.formations().first().firstOrNull { it.mienne }?.formation?.uuid)
        } else {
            conteneur.bibliotheque.setlist(route.setlist).first()?.donnees
        }
        if (depart == null) {
            introuvable = true
        } else {
            origineTexte = encoder(depart)
            brouillonTexte = encoder(depart)
            saisies = SaisiesTexte.depuis(depart)
        }
    }

    val aujourdHui = remember(source) { source.aujourdHui() }
    val dateLue = saisies?.let { EditionSetlist.lireDate(it.date, aujourdHui) }
    val heureLue = saisies?.let { EditionSetlist.lireHeure(it.heure) }
    val modifiee = brouillon != null && (nouvelle || brouillon != origine)
    val problemes = brouillon?.let { EditionSetlist.problemes(it) }.orEmpty()
    val valide = brouillon != null && problemes.isEmpty() && dateLue is Saisie.Valide && heureLue is Saisie.Valide

    fun enregistrer() {
        val b = brouillon ?: return
        val o = origine ?: return
        if (!valide || enCours) return
        enCours = true
        erreur = null
        portee.launch {
            try {
                val enregistrement = EnregistrementSetlist(conteneur)
                if (route.setlist == null) {
                    val uuid = enregistrement.creer(b)
                    navigateur.retour()
                    navigateur.aller(RouteSetlist(uuid))
                } else {
                    val uuid = enregistrement.modifier(route.setlist, o, b)
                    navigateur.retour()
                    if (uuid != route.setlist) navigateur.aller(RouteSetlist(uuid))
                }
            } catch (e: Exception) {
                erreur = e.message ?: e.javaClass.simpleName
            } finally {
                enCours = false
            }
        }
    }

    // Retour avec des changements pas enregistrés : on demande (jamais en scène : on n'y édite pas).
    BackHandler(enabled = modifiee && !enScene && panneau == null) {
        if (conteneur.gardien.peutInterrompre()) confirmerAbandon = true else navigateur.retour()
    }
    BackHandler(enabled = panneau != null) { panneau = null }

    EcranAvecBarre(
        titre = titreEcran,
        sousTitre = brouillon?.titre?.takeIf { it.isNotBlank() && !nouvelle },
        retour = { if (modifiee && !enScene && conteneur.gardien.peutInterrompre()) confirmerAbandon = true else navigateur.retour() },
        modifier = Modifier.testTag(tag),
        actions = {
            if (brouillon != null && lu && !enScene) {
                BoutonPrincipal(
                    stringResource(R.string.setlists_enregistrer),
                    { enregistrer() },
                    Modifier.padding(end = 8.dp).testTag("enregistrer"),
                    actif = valide && modifiee && !enCours,
                )
            }
        },
    ) {
        when {
            enScene -> EcranVide(
                titre = stringResource(R.string.setlists_scene_titre),
                message = stringResource(R.string.setlists_scene_message),
            )
            introuvable -> EcranVide(
                titre = stringResource(R.string.setlists_absente_titre),
                message = stringResource(R.string.setlists_absente_message),
                action = stringResource(R.string.setlists_retour),
                surAction = navigateur::retour,
            )
            brouillon == null || saisies == null || !lu -> Chargement()
            else -> {
                val titres = remember(oeuvres) { oeuvres.associate { it.uuid to it.titre } }
                val affiches = elementsAffiches(brouillon, titres)
                val actions = ActionsElements(
                    selectionner = { cle -> selection = if (selection == cle) null else cle },
                    deplacer = { cle, sens ->
                        val actuel = decoder(brouillonTexte)
                        val de = actuel?.elements?.indexOfFirst { it.cle == cle } ?: -1
                        if (actuel == null || de < 0 || de + sens !in actuel.elements.indices) {
                            false
                        } else {
                            changer(EditionSetlist.deplacer(actuel, de, de + sens))
                            true
                        }
                    },
                    enchainer = { cle, valeur -> decoder(brouillonTexte)?.let { changer(EditionSetlist.enchainer(it, cle, valeur)) } },
                    modifier = { cle -> panneau = Panneaux.MODIFIER + cle },
                    retirer = { cle ->
                        decoder(brouillonTexte)?.let { changer(EditionSetlist.retirer(it, cle)) }
                        if (selection == cle) selection = null
                    },
                )
                val nomFormation = formations.firstOrNull { it.formation.uuid == brouillon.ensemble }?.formation?.nom
                val p = panneau
                when {
                    p == Panneaux.MORCEAU -> PanneauAjoutMorceau(
                        oeuvres = oeuvres,
                        ensemble = brouillon.ensemble,
                        nomFormation = nomFormation,
                        dejaLa = brouillon.elements.mapNotNull { it.oeuvre }.toSet(),
                        dernierAjout = dernierAjout,
                        surAjout = { o ->
                            val actuel = decoder(brouillonTexte) ?: return@PanneauAjoutMorceau
                            val ajoute = EditionSetlist.ajouterOeuvre(actuel, o.uuid, selection)
                            changer(ajoute)
                            // Le suivant se placera après celui-ci : on garde l'ordre des ajouts.
                            selection = ajoute.elements.firstOrNull { e -> actuel.elements.none { it.cle == e.cle } }?.cle ?: selection
                            dernierAjout = o.titre
                        },
                        surFermer = { panneau = null; dernierAjout = null },
                    )
                    p == Panneaux.RECUE -> PanneauAjoutRecue(
                        recues = recues,
                        dernierAjout = dernierAjout,
                        surAjout = { r ->
                            val actuel = decoder(brouillonTexte) ?: return@PanneauAjoutRecue
                            val ajoute = EditionSetlist.ajouterRecue(actuel, r.uuid, titreRecue(r), selection)
                            changer(ajoute)
                            selection = ajoute.elements.firstOrNull { e -> actuel.elements.none { it.cle == e.cle } }?.cle ?: selection
                            dernierAjout = titreRecue(r)
                        },
                        surFermer = { panneau = null; dernierAjout = null },
                    )
                    p == Panneaux.NOUVEAU_TEXTE || p == Panneaux.NOUVELLE_PAUSE -> {
                        val pause = p == Panneaux.NOUVELLE_PAUSE
                        PanneauTexte(
                            titre = stringResource(if (pause) R.string.setlists_ajouter_pause else R.string.setlists_ajouter_texte),
                            etiquette = stringResource(if (pause) R.string.setlists_champ_pause else R.string.setlists_champ_texte),
                            initial = "",
                            maximum = if (pause) EditionSetlist.MAX_PAUSE else EditionSetlist.MAX_TEXTE,
                            obligatoire = !pause,
                            surValider = { t ->
                                decoder(brouillonTexte)?.let { actuel ->
                                    val ajoute = if (pause) EditionSetlist.ajouterPause(actuel, t, selection) else EditionSetlist.ajouterTexte(actuel, t, selection)
                                    changer(ajoute)
                                    selection = ajoute.elements.firstOrNull { e -> actuel.elements.none { it.cle == e.cle } }?.cle ?: selection
                                }
                                panneau = null
                            },
                            surAnnuler = { panneau = null },
                        )
                    }
                    p != null && p.startsWith(Panneaux.MODIFIER) -> {
                        val cle = p.removePrefix(Panneaux.MODIFIER)
                        val element = brouillon.elements.firstOrNull { it.cle == cle }
                        if (element == null) {
                            panneau = null
                        } else {
                            val titre = affiches.firstOrNull { it.element.cle == cle }?.titre.orEmpty()
                            PanneauTexte(
                                titre = when (element.type) {
                                    "oeuvre" -> stringResource(R.string.setlists_note_de, titre)
                                    "pause" -> stringResource(R.string.setlists_modifier_pause)
                                    else -> stringResource(R.string.setlists_modifier_le_texte)
                                },
                                etiquette = stringResource(
                                    when (element.type) {
                                        "oeuvre" -> R.string.setlists_champ_note
                                        "pause" -> R.string.setlists_champ_pause
                                        else -> R.string.setlists_champ_texte
                                    },
                                ),
                                initial = (if (element.type == "oeuvre") element.note else element.texte).orEmpty(),
                                maximum = when (element.type) {
                                    "oeuvre" -> EditionSetlist.MAX_NOTE
                                    "pause" -> EditionSetlist.MAX_PAUSE
                                    else -> EditionSetlist.MAX_TEXTE
                                },
                                obligatoire = element.type == "texte",
                                surValider = { t ->
                                    decoder(brouillonTexte)?.let { actuel ->
                                        changer(if (element.type == "oeuvre") EditionSetlist.modifierNote(actuel, cle, t) else EditionSetlist.modifierTexte(actuel, cle, t))
                                    }
                                    panneau = null
                                },
                                surAnnuler = { panneau = null },
                            )
                        }
                    }
                    else -> BoxWithConstraints(Modifier.fillMaxSize()) {
                        val large = maxWidth >= 900.dp
                        val formulaire: @Composable (Modifier) -> Unit = { m ->
                            FormulaireSetlist(
                                brouillon = brouillon,
                                saisies = saisies!!,
                                dateInvalide = dateLue == Saisie.Invalide,
                                heureInvalide = heureLue == Saisie.Invalide,
                                formations = formations,
                                surChangement = { changer(it) },
                                surSaisies = { s ->
                                    saisies = s
                                    val d = EditionSetlist.lireDate(s.date, aujourdHui)
                                    val h = EditionSetlist.lireHeure(s.heure)
                                    decoder(brouillonTexte)?.let { actuel ->
                                        var r = actuel
                                        if (d is Saisie.Valide) r = r.copy(date = d.valeur)
                                        if (h is Saisie.Valide) r = r.copy(heure = h.valeur)
                                        changer(r)
                                    }
                                },
                                modifier = m,
                            )
                        }
                        val morceaux: @Composable (Modifier) -> Unit = { m ->
                            Column(m) {
                                BarreAjouts(
                                    nbElements = brouillon.elements.size,
                                    selection = affiches.firstOrNull { it.element.cle == selection }?.titre,
                                    avecRecues = recues.isNotEmpty(),
                                    surPanneau = { panneau = it; dernierAjout = null },
                                )
                                HorizontalDivider(color = LocalNuancier.current.ligne)
                                ListeElementsEdition(affiches, selection, actions, Modifier.weight(1f))
                            }
                        }
                        Column(Modifier.fillMaxSize()) {
                            MessagesEdition(problemes, dateLue, heureLue, erreur)
                            if (large) {
                                Row(Modifier.weight(1f).fillMaxWidth()) {
                                    formulaire(Modifier.weight(0.4f).fillMaxHeight())
                                    VerticalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
                                    morceaux(Modifier.weight(0.6f).fillMaxHeight())
                                }
                            } else {
                                Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    val infos = stringResource(R.string.setlists_onglet_informations)
                                    val liste = pluralStringResource(R.plurals.setlists_onglet_morceaux, brouillon.elements.size, brouillon.elements.size)
                                    if (onglet == 0) BoutonPrincipal(infos, {}, Modifier.testTag("onglet-infos")) else BoutonSecondaire(infos, { onglet = 0 }, Modifier.testTag("onglet-infos"))
                                    if (onglet == 1) BoutonPrincipal(liste, {}, Modifier.testTag("onglet-morceaux")) else BoutonSecondaire(liste, { onglet = 1 }, Modifier.testTag("onglet-morceaux"))
                                }
                                HorizontalDivider(color = LocalNuancier.current.ligne)
                                if (onglet == 0) formulaire(Modifier.weight(1f)) else morceaux(Modifier.weight(1f))
                            }
                        }
                    }
                }
            }
        }
    }

    if (confirmerAbandon) {
        AlertDialog(
            onDismissRequest = { confirmerAbandon = false },
            title = { Text(stringResource(R.string.setlists_abandon_titre)) },
            text = { Text(stringResource(R.string.setlists_abandon_message)) },
            confirmButton = {
                BoutonTexte(stringResource(R.string.setlists_abandonner), {
                    confirmerAbandon = false
                    navigateur.retour()
                }, Modifier.testTag("abandonner"))
            },
            dismissButton = { BoutonTexte(stringResource(R.string.setlists_continuer), { confirmerAbandon = false }) },
        )
    }
}

/** Ce qui empêche d'enregistrer, dit simplement (et l'erreur d'écriture s'il y en a eu une). */
@Composable
private fun MessagesEdition(problemes: List<ProblemeSetlist>, date: Saisie<String?>?, heure: Saisie<String?>?, erreur: String?) {
    val messages = buildList {
        if (ProblemeSetlist.TROP_D_ELEMENTS in problemes) add(stringResource(R.string.setlists_trop_d_elements, EditionSetlist.MAX_ELEMENTS))
        if (date == Saisie.Invalide) add(stringResource(R.string.setlists_date_invalide))
        if (heure == Saisie.Invalide) add(stringResource(R.string.setlists_heure_invalide))
        if (erreur != null) add(stringResource(R.string.setlists_erreur_enregistrement, erreur))
    }
    if (messages.isEmpty()) return
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        for (m in messages) BandeauInfo(m, ton = TonBandeau.ATTENTION, modifier = Modifier.testTag("message-edition"))
    }
}

/** Les boutons d'ajout, au-dessus de la liste des éléments, et le point d'insertion. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BarreAjouts(nbElements: Int, selection: String?, avecRecues: Boolean, surPanneau: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        // Téléphone : « Ajouter : » une fois, puis des boutons courts (la liste garde la place) ; le nom
        // complet reste donné au lecteur d'écran.
        val courts = ecranEtroit || ecranBas
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            itemVerticalAlignment = Alignment.CenterVertically,
        ) {
            if (courts) Text(stringResource(R.string.setlists_ajouter_suivi), style = MaterialTheme.typography.titleSmall)
            @Composable
            fun Ajout(texte: Int, court: Int, panneau: String, repere: String) {
                val complet = stringResource(texte)
                BoutonSecondaire(
                    if (courts) stringResource(court) else complet,
                    { surPanneau(panneau) },
                    Modifier.testTag(repere).then(if (courts) Modifier.semantics { contentDescription = complet } else Modifier),
                )
            }
            Ajout(R.string.setlists_ajouter_morceau, R.string.setlists_court_morceau, Panneaux.MORCEAU, "ajouter-morceau")
            if (avecRecues) Ajout(R.string.setlists_ajouter_recue, R.string.setlists_court_recue, Panneaux.RECUE, "ajouter-recue")
            Ajout(R.string.setlists_ajouter_pause, R.string.setlists_court_pause, Panneaux.NOUVELLE_PAUSE, "ajouter-pause")
            Ajout(R.string.setlists_ajouter_texte, R.string.setlists_court_texte, Panneaux.NOUVEAU_TEXTE, "ajouter-texte")
        }
        // Écran couché : la liste garde la hauteur de cette phrase (sauf si un point d'insertion est choisi).
        if (!ecranBas || selection != null) Text(
            if (selection != null) stringResource(R.string.setlists_insertion_apres, selection) else if (nbElements > 0) stringResource(R.string.setlists_insertion_fin) else "",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** Sauvegarde des champs date/heure tapés (pendant une rotation). */
private val SaverSaisies = androidx.compose.runtime.saveable.Saver<SaisiesTexte?, Any>(
    save = { s -> s?.let { arrayListOf(it.date, it.heure) } ?: arrayListOf<String>() },
    restore = { v -> (v as? List<*>)?.takeIf { it.size == 2 }?.let { SaisiesTexte(it[0] as String, it[1] as String) } },
)
