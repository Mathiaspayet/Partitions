package fr.partitions.lecteur.ui.etat

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.donnees.LigneJournal
import fr.partitions.lecteur.donnees.LigneRejet
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.lecteur.synchro.Avancement
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.OrchestrateurSynchro
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.lecteur.synchro.Progression
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.synchro.RetraitFichiers
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Les PDF de la tablette, résumés pour l'écran d'état. */
data class ResumeFichiers(
    /** PDF présents et vérifiés. */
    val presents: Int = 0,
    val octets: Long = 0,
    /** PDF du périmètre pas encore sur la tablette (null : pas calculé, l'écran n'en dit rien). */
    val manquants: Int? = 0,
    /** Place libre sur la tablette, en octets (null : inconnue). */
    val placeLibre: Long? = null,
    /** Fichiers en difficulté : message → nombre. */
    val difficultes: List<Pair<String, Int>> = emptyList(),
)

/** Une setlist à venir et ce qui lui manque encore sur la tablette. */
data class SetlistAVenir(val uuid: String, val titre: String, val date: LocalDate?, val manquants: Int)

/** Tout ce que montre l'écran d'état (calculé par [EcranEtatSynchro], fixé à la main dans les captures). */
data class DonneesEtatSynchro(
    val message: MessageEtat? = null,
    val maintenant: Instant,
    val zone: ZoneId = ZoneId.systemDefault(),
    val derniereReussie: Instant? = null,
    val progression: Progression = Progression(),
    val dernier: ResultatSynchro? = null,
    val appairee: Boolean = true,
    val enScene: Boolean = false,
    /** Le garde-fou des 50 % est levé (§6.3 étape 5) : le bandeau et sa question s'affichent en tête. */
    val gardeFou: Boolean = false,
    /** Changements pas encore envoyés ; null : ils n'ont pas pu être comptés (l'écran le dit). */
    val enAttente: Int? = 0,
    /** Changements d'autres comptes : nom affiché → nombre. */
    val enAttenteAutres: List<Pair<String, Int>> = emptyList(),
    val recuesAEnvoyer: Int = 0,
    val rejets: List<LigneRejet> = emptyList(),
    val fichiers: ResumeFichiers = ResumeFichiers(),
    val setlists: List<SetlistAVenir> = emptyList(),
    val journal: List<LigneJournal> = emptyList(),
    val versionNom: String = "",
    val versionCode: Long = 0,
    val nomTablette: String = "",
    val compte: String? = null,
)

/** Une confirmation affichée dans l'écran (jamais une fenêtre surgissante). */
sealed interface ConfirmationEtat {
    /** « Libérer de la place » : ce qui partirait. */
    data class Liberation(val bilan: RetraitFichiers.Bilan) : ConfirmationEtat

    /** « Effacer les données de la tablette » : combien de changements seraient perdus. */
    data class Effacement(val nonEnvoyes: Int) : ConfirmationEtat
}

/** Les gestes de l'écran d'état. */
class ActionsEtat(
    val surRetour: () -> Unit = {},
    val surAction: (MessageEtat) -> Unit = {},
    val surSynchroniser: () -> Unit = {},
    /** « Télécharger maintenant », en données mobiles (§12.4). */
    val surTelecharger: () -> Unit = {},
    val surRejetVu: (LigneRejet) -> Unit = {},
    val surLiberer: () -> Unit = {},
    val surRelier: () -> Unit = {},
    val surMiseAJour: () -> Unit = {},
    val surEffacer: () -> Unit = {},
    val surConfirmer: (ConfirmationEtat) -> Unit = {},
    val surAnnuler: () -> Unit = {},
    /** « Retirer de la tablette » du garde-fou (§6.3 étape 5) ; dans l'appli, par l'orchestrateur. */
    val confirmerRetrait: suspend () -> BilanSynchro = { BilanSynchro(IssueSynchro.TERMINEE) },
)

/**
 * L'état de la synchronisation (cahier S5, §12.3) : dernière synchro réussie, ce qui attend d'être
 * envoyé, les modifications refusées par le NAS (visibles tant que la personne ne les a pas lues, et
 * jamais effacées), les partitions sur la tablette, les setlists à venir, le journal, la version.
 *
 * Trois actions demandent une confirmation dans l'écran, jamais par une fenêtre surgissante : le
 * garde-fou des 50 % (bandeau en tête, [BandeauGardeFou], confirmé par
 * [OrchestrateurSynchro.confirmerRetrait] sous le verrou des synchros), « Libérer de la place » et
 * « Effacer les données de la tablette » (la seule façon de vider la base locale, §12.3 règle 9).
 *
 * L'écran attend que tout soit lu et calculé, puis s'affiche d'un coup (§12.9) : il ne dit jamais
 * d'abord « Tout est envoyé au NAS » alors que des annotations attendent, et ses boutons ne descendent
 * pas sous le doigt.
 */
@Composable
fun EcranEtatSynchro(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val declencheurs = conteneur.declencheursSynchro
    val orchestrateur = declencheurs.orchestrateur
    val portee = rememberCoroutineScope()
    val situationLue = situationSynchro(conteneur)
    val progression by orchestrateur.progression.collectAsStateWithLifecycle()
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    // null : la base n'a pas encore répondu.
    val rejetsLus by remember { conteneur.bibliotheque.rejets() }.collectAsStateWithLifecycle(null)
    val journalLu by remember { conteneur.base.journal().fluxDerniers(8) }.collectAsStateWithLifecycle(null)
    val profilsLus by remember { conteneur.bibliotheque.profils() }.collectAsStateWithLifecycle(null)
    val setlistsLues by remember { conteneur.bibliotheque.setlists() }.collectAsStateWithLifecycle(null)
    val fichiersLus by remember { conteneur.base.fichiers().flux() }.collectAsStateWithLifecycle(null)
    var rafraichir by remember { mutableIntStateOf(0) }
    var confirmation by remember { mutableStateOf<ConfirmationEtat?>(null) }

    // Ce qui se calcule hors du fil principal : la file d'attente, le périmètre, la place libre. Un calcul
    // commencé va au bout, puis reprend si quelque chose a changé entre-temps : pendant une synchro, où
    // chaque PDF reçu change la liste, l'écran garde le dernier résultat au lieu de l'attendre sans fin.
    val declics by rememberUpdatedState(listOf(situationLue?.etat, situationLue?.dernier, fichiersLus, rafraichir))
    val calcul by produceState<Calcul?>(null, conteneur) {
        snapshotFlow { declics }.conflate().collect {
            value = try {
                val attente = orchestrateur.enAttente()
                val perimetre = orchestrateur.calculerPerimetre()
                withContext(conteneur.io) {
                    Calcul.Fait(
                        attente = attente,
                        manquants = perimetre?.manquants?.size ?: 0,
                        setlists = perimetre?.let { PerimetreLocal(conteneur.base, conteneur.depot).setlistsAVenir(it) }.orEmpty().associate { it.uuid to it.manquants },
                        placeLibre = runCatching { declencheurs.placeLibre() }.getOrNull(),
                    )
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                conteneur.journal("erreur", "Écran Synchronisation : ce qui attend n'a pas pu être compté (${e.javaClass.simpleName} ${e.message}).")
                Calcul.Rate
            }
        }
    }

    val situation = situationLue
    val rejets = rejetsLus
    val journal = journalLu
    val profils = profilsLus
    val setlists = setlistsLues
    val fichiers = fichiersLus
    if (situation == null || rejets == null || journal == null || profils == null || setlists == null || fichiers == null || calcul == null) {
        val titre = stringResource(R.string.etat_titre)
        EcranAvecBarre(titre = titre, modifier = Modifier.testTag("ecran:$titre"), retour = navigateur::retour) { Chargement() }
        return
    }
    val calcule = calcul as? Calcul.Fait
    val noms = profils.associate { it.uuid to it.nomAffiche }
    val donnees = DonneesEtatSynchro(
        message = MessagesEtat.principal(situation),
        maintenant = conteneur.horloges.maintenant(),
        derniereReussie = OutilsJson.lireDate(situation.etat.derniereSynchro),
        progression = progression,
        dernier = situation.dernier,
        appairee = situation.etat.utilisateur != null && situation.jetonPresent,
        enScene = enScene,
        gardeFou = situation.etat.gardeFou,
        enAttente = calcule?.attente?.file,
        enAttenteAutres = calcule?.attente?.autres.orEmpty().map { (uuid, n) -> (noms[uuid] ?: "un autre compte") to n },
        recuesAEnvoyer = calcule?.attente?.recues ?: 0,
        rejets = rejets,
        fichiers = resumer(fichiers, calcule?.manquants, calcule?.placeLibre),
        setlists = calcule?.setlists.orEmpty().mapNotNull { (uuid, manquants) ->
            setlists.firstOrNull { it.uuid == uuid }?.let { SetlistAVenir(uuid, it.titre, it.date, manquants) }
        },
        journal = journal,
        versionNom = conteneur.versionNom,
        versionCode = conteneur.versionCode,
        nomTablette = reglages.appareilNom,
        compte = situation.etat.utilisateur?.let { noms[it] },
    )

    ContenuEtatSynchro(
        donnees = donnees,
        confirmation = confirmation,
        actions = ActionsEtat(
            surRetour = navigateur::retour,
            surAction = { m -> m.route?.let { navigateur.aller(it) } },
            surSynchroniser = { portee.launch { declencheurs.synchroniserMaintenant(); rafraichir++ } },
            surTelecharger = { portee.launch { declencheurs.synchroniserMaintenant(memeFacture = true); rafraichir++ } },
            surRejetVu = { rejet ->
                portee.launch {
                    withContext(conteneur.io) {
                        conteneur.base.rejets().ecarter(rejet.id, OutilsJson.texteDate(conteneur.horloges.maintenant()))
                    }
                }
            },
            surLiberer = {
                portee.launch {
                    val bilan = orchestrateur.apercuLiberation() ?: RetraitFichiers.Bilan(0, 0, false)
                    confirmation = ConfirmationEtat.Liberation(bilan)
                }
            },
            surRelier = { navigateur.aller(RouteAppairage()) },
            surMiseAJour = { navigateur.aller(RouteMiseAJour) },
            surEffacer = { portee.launch { confirmation = ConfirmationEtat.Effacement(declencheurs.effacement.nonEnvoyes()) } },
            surConfirmer = { c ->
                confirmation = null
                portee.launch {
                    when (c) {
                        is ConfirmationEtat.Liberation -> {
                            orchestrateur.libererPlace()
                            rafraichir++
                        }
                        is ConfirmationEtat.Effacement -> {
                            declencheurs.effacement.effacer()
                            navigateur.remplacerTout(RoutePremierLancement)
                        }
                    }
                }
            },
            surAnnuler = { confirmation = null },
            confirmerRetrait = { orchestrateur.confirmerRetrait().also { rafraichir++ } },
        ),
    )
}

/** Résultats calculés hors du fil principal. */
private sealed interface Calcul {
    data class Fait(
        val attente: OrchestrateurSynchro.EnAttente,
        val manquants: Int,
        val setlists: Map<String, Int>,
        val placeLibre: Long?,
    ) : Calcul

    /** Le calcul a échoué (noté au journal) : l'écran s'affiche, et dit qu'il ne sait pas. */
    data object Rate : Calcul
}

/** Résume les lignes `fichier_local` pour l'écran. */
fun resumer(fichiers: List<FichierLocal>, manquants: Int?, placeLibre: Long?): ResumeFichiers {
    val presents = fichiers.filter { it.etat == EtatsFichier.PRESENT }
    val difficultes = fichiers
        .filter { it.etat != EtatsFichier.PRESENT && it.etat != EtatsFichier.RETIRE && !it.erreur.isNullOrBlank() }
        .groupingBy { it.erreur!! }
        .eachCount()
        .toList()
    return ResumeFichiers(presents.size, presents.sumOf { it.taille }, manquants, placeLibre, difficultes)
}

private val DATE_SETLIST = DateTimeFormatter.ofPattern("EEEE d MMMM", Locale.FRANCE)

/** Le contenu de l'écran pour des données fixées (sans rien lancer : pour les captures). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContenuEtatSynchro(donnees: DonneesEtatSynchro, confirmation: ConfirmationEtat? = null, actions: ActionsEtat = ActionsEtat()) {
    val titre = stringResource(R.string.etat_titre)
    val d = donnees
    var voirAnciens by rememberSaveable { mutableStateOf(false) }
    EcranAvecBarre(titre = titre, modifier = Modifier.testTag("ecran:$titre"), retour = actions.surRetour) {
        Column(Modifier.fillMaxSize()) {
            // En tête : le garde-fou des 50 % et sa question (§6.3 étape 5). Son texte n'est pas répété
            // par le bandeau du message principal.
            BandeauGardeFou(leve = d.gardeFou, enScene = d.enScene, confirmer = actions.confirmerRetrait, modifier = Modifier.testTag("etat:garde-fou"))
            d.message?.takeUnless { it.texte == MessagesEtat.TEXTE_GARDE_FOU }?.let { m ->
                // Ici, inutile de proposer « Voir » : on est déjà sur l'écran d'état.
                val action = m.action?.takeIf { m.route != null && m.route != RouteEtatSynchro }
                BandeauInfo(m.texte, ton = m.ton, action = action, surAction = { actions.surAction(m) }, modifier = Modifier.testTag("etat:message"))
            }
            Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopCenter) {
                Column(Modifier.widthIn(max = 720.dp).fillMaxWidth().padding(24.dp), verticalArrangement = Arrangement.spacedBy(24.dp)) {
                    // 1. La synchronisation
                    Section(stringResource(R.string.etat_section_synchro)) {
                        Text(
                            d.derniereReussie?.let { stringResource(R.string.etat_derniere, Formats.moment(it, d.maintenant, d.zone)) }
                                ?: stringResource(R.string.etat_jamais),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                        if (d.progression.enCours) {
                            Avancement(d.progression)
                        } else {
                            d.dernier?.takeIf { it.issue != IssueSynchro.TERMINEE && it.message != null && it.message != d.message?.texte }?.let {
                                Text(it.message!!, style = MaterialTheme.typography.bodyMedium)
                            }
                        }
                        BoutonPrincipal(
                            stringResource(R.string.etat_synchroniser),
                            actions.surSynchroniser,
                            modifier = Modifier.testTag("etat:synchroniser"),
                            actif = d.appairee && !d.enScene && !d.progression.enCours,
                        )
                        // Données mobiles : ce qui n'a pas été téléchargé, et le bouton pour le faire quand même.
                        d.dernier?.attenteWifi?.takeIf { !d.progression.enCours && !d.enScene }?.let { attente ->
                            Text(
                                stringResource(R.string.synchro_attente_wifi_explication),
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.testTag("etat:attente-wifi"),
                            )
                            BoutonSecondaire(
                                stringResource(R.string.synchro_telecharger_maintenant, Formats.taille(attente.octets)),
                                actions.surTelecharger,
                                modifier = Modifier.testTag("etat:telecharger"),
                            )
                        }
                        // En scène, le bouton est grisé : dire pourquoi, et comment en sortir.
                        if (d.enScene) {
                            Text(
                                stringResource(R.string.etat_scene_pas_de_synchro),
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.testTag("etat:scene"),
                            )
                        }
                    }

                    // 2. Ce qui attend d'être envoyé
                    Section(stringResource(R.string.etat_section_attente)) {
                        Text(
                            d.enAttente?.let { MessagesEtat.enAttente(it) } ?: stringResource(R.string.etat_attente_inconnue),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                        if (d.recuesAEnvoyer > 0) {
                            Text(
                                if (d.recuesAEnvoyer == 1) stringResource(R.string.etat_recues_une)
                                else stringResource(R.string.etat_recues, d.recuesAEnvoyer),
                                style = MaterialTheme.typography.bodyLarge,
                            )
                        }
                        d.enAttenteAutres.forEach { (nom, n) -> Text(MessagesEtat.enAttenteDe(n, nom), style = MaterialTheme.typography.bodyLarge) }
                    }

                    // 3. Les modifications refusées (gardées sur la tablette, jamais effacées)
                    val nouveaux = d.rejets.filter { it.ecarteLe == null }
                    val anciens = d.rejets.filter { it.ecarteLe != null }
                    if (d.rejets.isNotEmpty()) {
                        Section(stringResource(R.string.etat_section_rejets)) {
                            Text(stringResource(R.string.etat_rejets_explication), style = MaterialTheme.typography.bodyMedium)
                            nouveaux.forEach { r -> Rejet(r, d, nouveau = true, surVu = { actions.surRejetVu(r) }) }
                            if (anciens.isNotEmpty()) {
                                BoutonTexte(
                                    if (voirAnciens) stringResource(R.string.etat_rejets_masquer)
                                    else stringResource(R.string.etat_rejets_anciens, anciens.size),
                                    { voirAnciens = !voirAnciens },
                                )
                                if (voirAnciens) anciens.forEach { r -> Rejet(r, d, nouveau = false, surVu = {}) }
                            }
                        }
                    }

                    // 4. Les partitions sur la tablette
                    Section(stringResource(R.string.etat_section_fichiers)) {
                        val f = d.fichiers
                        Text(
                            stringResource(R.string.etat_fichiers_presents, Formats.nombre(f.presents, "partition"), Formats.taille(f.octets)),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                        if (f.manquants != null) {
                            Text(
                                if (f.manquants == 0) stringResource(R.string.etat_fichiers_complets)
                                else pluralStringResource(R.plurals.etat_fichiers_manquants, f.manquants, f.manquants),
                                style = MaterialTheme.typography.bodyLarge,
                            )
                        }
                        f.placeLibre?.let { Text(stringResource(R.string.etat_place_libre, Formats.taille(it)), style = MaterialTheme.typography.bodyLarge) }
                        f.difficultes.forEach { (texte, n) ->
                            BandeauInfo(pluralStringResource(R.plurals.etat_fichiers_difficulte, n, n, texte), ton = TonBandeau.ATTENTION)
                        }
                        when (val c = confirmation) {
                            is ConfirmationEtat.Liberation -> Confirmation(
                                texte = if (c.bilan.nombre == 0) stringResource(R.string.etat_liberer_rien)
                                else pluralStringResource(R.plurals.etat_liberer_confirmer, c.bilan.nombre, c.bilan.nombre, Formats.taille(c.bilan.octets)),
                                bouton = if (c.bilan.nombre == 0) null else stringResource(R.string.etat_liberer_bouton),
                                surConfirmer = { actions.surConfirmer(c) },
                                surAnnuler = actions.surAnnuler,
                                tag = "etat:confirmer-liberation",
                            )
                            else -> BoutonSecondaire(
                                stringResource(R.string.etat_liberer),
                                actions.surLiberer,
                                modifier = Modifier.testTag("etat:liberer"),
                                actif = !d.enScene && !d.progression.enCours,
                            )
                        }
                    }

                    // 5. Les setlists à venir
                    if (d.setlists.isNotEmpty()) {
                        Section(stringResource(R.string.etat_section_setlists)) {
                            d.setlists.forEach { s ->
                                val quand = s.date?.let { DATE_SETLIST.format(it) }
                                val etat = if (s.manquants == 0) stringResource(R.string.etat_setlist_complete)
                                else Formats.nombre(s.manquants, "partition manquante", "partitions manquantes")
                                Column {
                                    Text(s.titre, style = MaterialTheme.typography.titleSmall)
                                    Text(listOfNotNull(quand, etat).joinToString(" : "), style = MaterialTheme.typography.bodyMedium)
                                }
                            }
                        }
                    }

                    // 6. Le journal
                    if (d.journal.isNotEmpty()) {
                        Section(stringResource(R.string.etat_section_journal)) {
                            d.journal.forEach { l ->
                                val quand = OutilsJson.lireDate(l.quand)?.let { Formats.moment(it, d.maintenant, d.zone) }
                                val niveau = when (l.niveau) {
                                    NiveauxJournal.ERREUR -> stringResource(R.string.etat_journal_erreur) + " "
                                    NiveauxJournal.ATTENTION -> stringResource(R.string.etat_journal_attention) + " "
                                    else -> ""
                                }
                                Column {
                                    quand?.let { Text(it.replaceFirstChar { c -> c.uppercase() }, style = MaterialTheme.typography.labelMedium) }
                                    Text(niveau + l.message, style = MaterialTheme.typography.bodyMedium)
                                }
                            }
                        }
                    }

                    // 7. Cette tablette
                    Section(stringResource(R.string.etat_section_tablette)) {
                        Text(stringResource(R.string.etat_version, d.versionNom, d.versionCode), style = MaterialTheme.typography.bodyLarge)
                        if (d.nomTablette.isNotBlank()) Text(stringResource(R.string.etat_nom_tablette, d.nomTablette), style = MaterialTheme.typography.bodyLarge)
                        d.compte?.let { Text(stringResource(R.string.etat_compte, it), style = MaterialTheme.typography.bodyLarge) }
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            BoutonSecondaire(stringResource(R.string.etat_relier), actions.surRelier, modifier = Modifier.testTag("etat:relier"))
                            BoutonTexte(stringResource(R.string.etat_mise_a_jour), actions.surMiseAJour)
                        }
                        Text(stringResource(R.string.etat_relier_explication), style = MaterialTheme.typography.bodyMedium)
                        when (val c = confirmation) {
                            is ConfirmationEtat.Effacement -> Confirmation(
                                texte = stringResource(R.string.etat_effacer_explication) + " " + if (c.nonEnvoyes == 0) {
                                    stringResource(R.string.etat_effacer_rien_perdu)
                                } else if (c.nonEnvoyes == 1) {
                                    stringResource(R.string.etat_effacer_perdu_un)
                                } else {
                                    stringResource(R.string.etat_effacer_perdus, c.nonEnvoyes)
                                },
                                bouton = stringResource(R.string.etat_effacer_bouton),
                                surConfirmer = { actions.surConfirmer(c) },
                                surAnnuler = actions.surAnnuler,
                                tag = "etat:confirmer-effacement",
                                grave = c.nonEnvoyes > 0,
                            )
                            else -> BoutonTexte(
                                stringResource(R.string.etat_effacer),
                                actions.surEffacer,
                                modifier = Modifier.testTag("etat:effacer"),
                                actif = !d.enScene,
                            )
                        }
                    }
                }
            }
        }
    }
}

/** Une rubrique de l'écran : un titre, puis son contenu. */
@Composable
private fun Section(titre: String, contenu: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(titre, style = MaterialTheme.typography.titleLarge)
        HorizontalDivider(color = LocalNuancier.current.ligne)
        contenu()
    }
}

/** Une modification refusée par le NAS : ce que c'était, quand, pourquoi. */
@Composable
private fun Rejet(r: LigneRejet, d: DonneesEtatSynchro, nouveau: Boolean, surVu: () -> Unit) {
    val n = LocalNuancier.current
    Column(
        Modifier.fillMaxWidth().border(n.bordure, n.ligne).padding(12.dp).testTag("etat:rejet:${r.id}"),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        val quand = OutilsJson.lireDate(r.quand)?.let { Formats.moment(it, d.maintenant, d.zone) }
        Text(
            listOfNotNull(MessagesEtat.libelleType(r.type), quand?.let { "refusée $it" }).joinToString(", "),
            style = MaterialTheme.typography.titleSmall,
        )
        Text(r.message, style = MaterialTheme.typography.bodyMedium)
        if (nouveau) BoutonTexte(stringResource(R.string.etat_rejet_vu), surVu)
    }
}

/** Une confirmation dans l'écran : ce qui va se passer, puis « Annuler » et le bouton d'action. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Confirmation(texte: String, bouton: String?, surConfirmer: () -> Unit, surAnnuler: () -> Unit, tag: String, grave: Boolean = false) {
    Column(Modifier.fillMaxWidth().testTag(tag), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        BandeauInfo(texte, ton = if (grave) TonBandeau.ERREUR else TonBandeau.ATTENTION)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (bouton != null) BoutonPrincipal(bouton, surConfirmer, modifier = Modifier.testTag("$tag:oui"))
            BoutonSecondaire(stringResource(R.string.etat_annuler), surAnnuler)
        }
    }
}
