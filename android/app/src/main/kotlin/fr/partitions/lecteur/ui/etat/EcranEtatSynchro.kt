package fr.partitions.lecteur.ui.etat

import android.annotation.SuppressLint
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.EtatsFichier
import fr.partitions.lecteur.donnees.FichierLocal
import fr.partitions.lecteur.donnees.LigneJournal
import fr.partitions.lecteur.donnees.LigneRejet
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.lecteur.premierlancement.Autorisations
import fr.partitions.lecteur.synchro.Avancement
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.OrchestrateurSynchro
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.lecteur.synchro.Progression
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.composants.TitreGroupe
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.noyau.synchro.BilanSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.OutilsJson
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Les PDF de la tablette, résumés pour l'écran d'état. */
data class ResumeFichiers(
    /** PDF présents et vérifiés. */
    val presents: Int = 0,
    val octets: Long = 0,
    /** PDF du périmètre pas encore sur la tablette (null : pas calculé, l'écran n'en dit rien). */
    val manquants: Int? = 0,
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
    val compte: String? = null,
)

/** Les gestes de la page. */
class ActionsEtat(
    val surAction: (MessageEtat) -> Unit = {},
    val surSynchroniser: () -> Unit = {},
    /** « Télécharger maintenant », en données mobiles (§12.4). */
    val surTelecharger: () -> Unit = {},
    val surRejetVu: (LigneRejet) -> Unit = {},
    val surRelier: () -> Unit = {},
    /** « Retirer de la tablette » du garde-fou (§6.3 étape 5) ; dans l'appli, par l'orchestrateur. */
    val confirmerRetrait: suspend () -> BilanSynchro = { BilanSynchro(IssueSynchro.TERMINEE) },
)

/**
 * La rubrique « Synchronisation » (cahier S5, §12.3) : dernière synchro réussie, ce qui attend d'être envoyé, les modifications
 * refusées par le NAS (visibles tant que la personne ne les a pas lues, et jamais effacées), les partitions sur la tablette, les
 * setlists à venir, le journal, et ses réglages (4G, arrière-plan, relier).
 *
 * Le garde-fou des 50 % demande sa confirmation dans la page ([BandeauGardeFou], confirmé par
 * [OrchestrateurSynchro.confirmerRetrait] sous le verrou des synchros). « Libérer de la place » et « Effacer la tablette » sont
 * dans la rubrique « Tablette ».
 *
 * La page attend que tout soit lu et calculé, puis s'affiche d'un coup (§12.9) : elle ne dit jamais d'abord « Tout est envoyé
 * au NAS » alors que des annotations attendent, et ses boutons ne descendent pas sous le doigt.
 */
@Composable
fun ContenuSynchronisation(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val declencheurs = conteneur.declencheursSynchro
    val orchestrateur = declencheurs.orchestrateur
    val portee = rememberCoroutineScope()
    val situationLue = situationSynchro(conteneur)
    val progression by orchestrateur.progression.collectAsStateWithLifecycle()
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    // null : la base n'a pas encore répondu.
    val rejetsLus by remember { conteneur.bibliotheque.rejets() }.collectAsStateWithLifecycle(null)
    val journalLu by remember { conteneur.base.journal().fluxDerniers(8) }.collectAsStateWithLifecycle(null)
    val profilsLus by remember { conteneur.bibliotheque.profils() }.collectAsStateWithLifecycle(null)
    val setlistsLues by remember { conteneur.bibliotheque.setlists() }.collectAsStateWithLifecycle(null)
    val fichiersLus by remember { conteneur.base.fichiers().flux() }.collectAsStateWithLifecycle(null)
    var rafraichir by remember { mutableIntStateOf(0) }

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
        Chargement(modifier)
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
        fichiers = resumer(fichiers, calcule?.manquants),
        setlists = calcule?.setlists.orEmpty().mapNotNull { (uuid, manquants) ->
            setlists.firstOrNull { it.uuid == uuid }?.let { SetlistAVenir(uuid, it.titre, it.date, manquants) }
        },
        journal = journal,
        compte = situation.etat.utilisateur?.let { noms[it] },
    )

    ContenuEtatSynchro(
        donnees = donnees,
        modifier = modifier,
        actions = ActionsEtat(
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
            surRelier = { navigateur.aller(RouteAppairage()) },
            confirmerRetrait = { orchestrateur.confirmerRetrait().also { rafraichir++ } },
        ),
        reglages = { RangeesReseau() },
    )
}

/** Les réglages de la synchronisation : les données mobiles, et l'accord d'Android pour se synchroniser appli fermée. */
@SuppressLint("BatteryLife")
@Composable
private fun RangeesReseau() {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val r by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val portee = rememberCoroutineScope()
    var exemptee by remember { mutableStateOf(Autorisations.batterieExemptee(contexte)) }
    // Relu au retour des réglages d'Android.
    LifecycleResumeEffect(contexte) {
        exemptee = Autorisations.batterieExemptee(contexte)
        onPauseOrDispose { }
    }
    RangeeInterrupteur(stringResource(R.string.etat_mobile), r.telechargerEnMobile, Modifier.testTag("etat:mobile"), icone = R.drawable.ic_reseau) { v ->
        portee.launch {
            conteneur.reglages.modifier { it.copy(telechargerEnMobile = v) }
            // Ce qui attendait le Wi-Fi vient tout de suite.
            if (v) conteneur.declencheursSynchro.demander()
        }
    }
    val autoriser = { if (conteneur.gardien.peutInterrompre()) Autorisations.ouvrir(contexte, Autorisations.intentBatterie(contexte)) }
    Rangee(
        stringResource(R.string.etat_arriere_plan), Modifier.testTag("etat:arriere-plan"), icone = R.drawable.ic_horloge,
        valeur = stringResource(if (exemptee) R.string.etat_arriere_plan_oui else R.string.etat_arriere_plan_non),
        surClic = if (exemptee) null else ({ autoriser() }),
    )
}

/** Résultats calculés hors du fil principal. */
private sealed interface Calcul {
    data class Fait(
        val attente: OrchestrateurSynchro.EnAttente,
        val manquants: Int,
        val setlists: Map<String, Int>,
    ) : Calcul

    /** Le calcul a échoué (noté au journal) : l'écran s'affiche, et dit qu'il ne sait pas. */
    data object Rate : Calcul
}

/** Résume les lignes `fichier_local` pour l'écran. */
fun resumer(fichiers: List<FichierLocal>, manquants: Int?): ResumeFichiers {
    val presents = fichiers.filter { it.etat == EtatsFichier.PRESENT }
    val difficultes = fichiers
        .filter { it.etat != EtatsFichier.PRESENT && it.etat != EtatsFichier.RETIRE && !it.erreur.isNullOrBlank() }
        .groupingBy { it.erreur!! }
        .eachCount()
        .toList()
    return ResumeFichiers(presents.size, presents.sumOf { it.taille }, manquants, difficultes)
}

private val DATE_SETLIST = DateTimeFormatter.ofPattern("EEEE d MMMM", Locale.FRANCE)

/** La page pour des données fixées (sans rien lancer : pour les captures). `reglages` : les rangées qui règlent la synchronisation. */
@Composable
fun ContenuEtatSynchro(donnees: DonneesEtatSynchro, modifier: Modifier = Modifier, actions: ActionsEtat = ActionsEtat(), reglages: @Composable () -> Unit = {}) {
    val d = donnees
    val marge = Modifier.padding(horizontal = margeCartes)
    PageCartes(modifier) {
        // En tête : le garde-fou des 50 % et sa question (§6.3 étape 5). Son texte n'est pas répété par le message principal.
        BandeauGardeFou(leve = d.gardeFou, enScene = d.enScene, confirmer = actions.confirmerRetrait, modifier = marge.padding(bottom = if (d.gardeFou && !d.enScene) ENTRE_CARTES else 0.dp).testTag("etat:garde-fou"))
        d.message?.takeUnless { it.texte == MessagesEtat.TEXTE_GARDE_FOU }?.let { m ->
            // Ici, inutile de proposer « Voir » : on est déjà sur la page.
            val action = m.action?.takeIf { m.route != null && m.route != RouteEtatSynchro }
            BandeauInfo(m.texte, ton = m.ton, action = action, surAction = { actions.surAction(m) }, modifier = marge.padding(bottom = ENTRE_CARTES).testTag("etat:message"))
        }
        CartePage {
            Rangee(
                stringResource(R.string.etat_derniere), icone = R.drawable.accueil_synchro,
                valeur = d.derniereReussie?.let { Formats.moment(it, d.maintenant, d.zone).replaceFirstChar { c -> c.uppercase() } } ?: stringResource(R.string.etat_jamais),
            )
            Rangee(
                stringResource(R.string.etat_a_envoyer), icone = R.drawable.ic_envoi, attention = d.enAttente == null,
                valeur = when {
                    d.enAttente == null -> stringResource(R.string.etat_attente_inconnue)
                    d.recuesAEnvoyer == 0 -> MessagesEtat.enAttente(d.enAttente)
                    else -> listOfNotNull(MessagesEtat.enAttente(d.enAttente).takeIf { d.enAttente > 0 }, Formats.nombre(d.recuesAEnvoyer, "partition reçue", "partitions reçues")).joinToString(" · ")
                },
            )
            // Ce qu'un autre compte a laissé sur la tablette : cela ne partira pas avec le mien.
            for ((nom, n) in d.enAttenteAutres) {
                Rangee(MessagesEtat.enAttenteDe(n, nom), icone = R.drawable.accueil_formations, valeur = stringResource(R.string.etat_attente_autre, nom), attention = true)
            }
            // Données mobiles : ce qui n'a pas été téléchargé, et le bouton pour le faire quand même.
            d.dernier?.attenteWifi?.takeIf { !d.progression.enCours && !d.enScene }?.let { attente ->
                BlocCarte(stringResource(R.string.etat_attend_wifi), Modifier.testTag("etat:attente-wifi")) {
                    BoutonSecondaire(stringResource(R.string.synchro_telecharger_maintenant, Formats.taille(attente.octets)), actions.surTelecharger, Modifier.fillMaxWidth().testTag("etat:telecharger"))
                }
            }
            BlocCarte {
                if (d.progression.enCours) {
                    Avancement(d.progression, Modifier.padding(bottom = 14.dp))
                } else {
                    d.dernier?.takeIf { it.issue != IssueSynchro.TERMINEE && it.message != null && it.message != d.message?.texte }?.let {
                        Text(it.message!!, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(bottom = 12.dp))
                    }
                }
                BoutonPrincipal(
                    stringResource(R.string.etat_synchroniser), actions.surSynchroniser,
                    modifier = Modifier.fillMaxWidth().testTag("etat:synchroniser"), actif = d.appairee && !d.enScene && !d.progression.enCours,
                )
                // En scène, le bouton est grisé : dire pourquoi.
                if (d.enScene) Text(stringResource(R.string.etat_scene_pas_de_synchro), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 10.dp).testTag("etat:scene"))
            }
        }

        // Les modifications refusées : gardées sur la tablette, jamais effacées.
        if (d.rejets.isNotEmpty()) {
            TitreGroupe(stringResource(R.string.etat_section_rejets))
            var voirAnciens by rememberSaveable { mutableStateOf(false) }
            CartePage {
                for (r in d.rejets.filter { it.ecarteLe == null }) Rejet(r, d) { actions.surRejetVu(r) }
                val anciens = d.rejets.filter { it.ecarteLe != null }
                if (anciens.isNotEmpty()) RangeeDepliante(stringResource(R.string.etat_rejets_anciens, anciens.size), voirAnciens) { voirAnciens = !voirAnciens }
                if (voirAnciens) for (r in anciens) Rejet(r, d, null)
            }
        }

        TitreGroupe(stringResource(R.string.etat_section_fichiers))
        CartePage {
            val f = d.fichiers
            val manquent = (f.manquants ?: 0) > 0
            Rangee(
                stringResource(R.string.etat_partitions), icone = R.drawable.ic_tablette, attention = manquent,
                valeur = listOfNotNull(
                    Formats.nombre(f.presents, "partition"), Formats.taille(f.octets).takeIf { f.presents > 0 },
                    if (manquent) pluralStringResource(R.plurals.etat_fichiers_manquants, f.manquants!!, f.manquants) else null,
                ).joinToString(" · "),
            )
            for ((texte, n) in f.difficultes) Rangee(pluralStringResource(R.plurals.etat_fichiers_difficulte, n, n), icone = R.drawable.ic_info, valeur = texte, attention = true)
            for (s in d.setlists) {
                val quand = s.date?.let { DATE_SETLIST.format(it).replaceFirstChar { c -> c.uppercase() } }
                val etat = if (s.manquants == 0) stringResource(R.string.etat_setlist_complete) else pluralStringResource(R.plurals.etat_fichiers_manquants, s.manquants, s.manquants)
                Rangee(s.titre, icone = R.drawable.accueil_setlists, valeur = listOfNotNull(quand, etat).joinToString(" · "), attention = s.manquants > 0)
            }
        }

        TitreGroupe(stringResource(R.string.etat_section_reglages))
        CartePage {
            reglages()
            Rangee(stringResource(if (d.compte == null && !d.appairee) R.string.etat_relier_premiere else R.string.etat_relier), Modifier.testTag("etat:relier"), icone = R.drawable.ic_lien, valeur = d.compte?.let { stringResource(R.string.etat_compte, it) }, surClic = actions.surRelier)
            if (d.journal.isNotEmpty()) {
                var voirJournal by rememberSaveable { mutableStateOf(false) }
                RangeeDepliante(stringResource(R.string.etat_section_journal), voirJournal, Modifier.testTag("etat:journal"), icone = R.drawable.bibliotheque_liste) { voirJournal = !voirJournal }
                if (voirJournal) BlocCarte { Column(verticalArrangement = Arrangement.spacedBy(10.dp)) { for (l in d.journal) LigneDuJournal(l, d) } }
            }
        }
    }
}

/** Une rangée qui montre ou cache ce qui la suit : son chevron pointe vers le bas, puis vers le haut. */
@Composable
private fun RangeeDepliante(titre: String, ouverte: Boolean, modifier: Modifier = Modifier, icone: Int? = null, surClic: () -> Unit) = Rangee(
    titre, modifier, icone = icone, surClic = surClic,
    fin = {
        Icon(
            painterResource(R.drawable.bibliotheque_chevron_bas), contentDescription = stringResource(if (ouverte) R.string.etat_masquer else R.string.etat_montrer),
            tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(20.dp).rotate(if (ouverte) 180f else 0f),
        )
    },
)

@Composable
private fun LigneDuJournal(l: LigneJournal, d: DonneesEtatSynchro) {
    val quand = OutilsJson.lireDate(l.quand)?.let { Formats.moment(it, d.maintenant, d.zone) }
    val niveau = when (l.niveau) {
        NiveauxJournal.ERREUR -> stringResource(R.string.etat_journal_erreur) + " "
        NiveauxJournal.ATTENTION -> stringResource(R.string.etat_journal_attention) + " "
        else -> ""
    }
    Column {
        quand?.let { Text(it.replaceFirstChar { c -> c.uppercase() }, style = MaterialTheme.typography.bodySmall.chiffres, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        Text(niveau + l.message, style = MaterialTheme.typography.bodyMedium)
    }
}

/** Une modification refusée par le NAS : ce que c'était, quand, pourquoi. `surVu` null : déjà lue. */
@Composable
private fun Rejet(r: LigneRejet, d: DonneesEtatSynchro, surVu: (() -> Unit)?) {
    val quand = OutilsJson.lireDate(r.quand)?.let { Formats.moment(it, d.maintenant, d.zone) }
    BlocCarte(modifier = Modifier.testTag("etat:rejet:${r.id}")) {
        Text(listOfNotNull(MessagesEtat.libelleType(r.type), quand).joinToString(", "), style = MaterialTheme.typography.titleSmall)
        Text(r.message, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        // Son texte s'aligne sur celui du dessus.
        if (surVu != null) BoutonTexte(stringResource(R.string.etat_rejet_vu), surVu, Modifier.offset(x = (-20).dp).padding(top = 2.dp))
    }
}
