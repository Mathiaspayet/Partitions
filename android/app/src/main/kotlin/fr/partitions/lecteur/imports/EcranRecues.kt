package fr.partitions.lecteur.imports

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.aide.BoutonAide
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.synchro.MoteurSynchro
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Un message en haut de l'écran (après une réception, une suppression…). */
data class MessageRecues(val texte: String, val ton: TonBandeau)

/**
 * Les partitions reçues sur la tablette, pas encore rangées (§12.11) : importer des fichiers, scanner,
 * lire, ajouter à une setlist, supprimer. Les fichiers partagés depuis une autre appli
 * (conteneur.partages) sont pris et copiés dès que l'écran s'ouvre.
 */
@Composable
fun EcranRecues(navigateur: Navigateur) {
    val contexte = LocalContext.current
    val scanner = remember(contexte) { Scanner.disponible(contexte) }
    EcranRecues(navigateur, scannerDisponible = scanner)
}

/** Panneau affiché à la place de la liste (pas de fenêtre surgissante : rien ne surprend, e-ink compris). */
private sealed interface Panneau {
    data class Supprimer(val envoi: EnvoiImport, val annotations: Int, val setlists: Int) : Panneau
    data class Setlist(val envoi: EnvoiImport) : Panneau
}

@Composable
internal fun EcranRecues(navigateur: Navigateur, scannerDisponible: Boolean) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val titre = stringResource(R.string.imports_titre)
    val recues by remember(conteneur) { conteneur.bibliotheque.recues() }.collectAsState(initial = null)
    var message by remember { mutableStateOf<MessageRecues?>(null) }
    var enCours by remember { mutableStateOf(false) }
    var panneau by remember { mutableStateOf<Panneau?>(null) }
    val gestion = remember(conteneur) { Recues(conteneur) }
    val portee = rememberCoroutineScope()

    // Reçoit des fichiers : la copie se fait dans la portée de l'appli (elle finit même si l'on quitte l'écran).
    val recevoir: (() -> List<SourceRecue>) -> Unit = { fabriquer ->
        enCours = true
        conteneur.portee.launch {
            val bilan = runCatching { withContext(conteneur.io) { Reception(conteneur).recevoir(fabriquer()) } }
            enCours = false
            message = bilan.fold(
                onSuccess = { b ->
                    if (b.vide) null else MessageRecues(TextesRecues.bilan(b), if (b.refus.isEmpty()) TonBandeau.SUCCES else TonBandeau.ATTENTION)
                },
                onFailure = { MessageRecues("Les fichiers n'ont pas pu être copiés sur la tablette. Vous pouvez réessayer.", TonBandeau.ERREUR) },
            )
        }
    }

    // Les partages reçus d'une autre appli : pris une seule fois, copiés tout de suite.
    LaunchedEffect(conteneur) {
        conteneur.partages.enAttente.collect { attente ->
            if (attente.isNotEmpty()) {
                val pris = conteneur.partages.prendre()
                if (pris.isNotEmpty()) recevoir { pris.flatMap { p -> p.fichiers.map { SourceRecue.depuisUri(contexte, it) } } }
            }
        }
    }

    // Sans réseau : une reçue dont la partie rangée est arrivée quitte la liste.
    LaunchedEffect(conteneur) { rangerSansReseau(conteneur) }

    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) recevoir { uris.map { SourceRecue.depuisUri(contexte, it) } }
    }
    val scanner = rememberScanner(
        surPdf = { uri -> recevoir { listOf(SourceRecue.depuisUri(contexte, uri, Scanner.nomDuScan())) } },
        surEchec = { message = MessageRecues(it, TonBandeau.ATTENTION) },
    )

    BackHandler(enabled = panneau != null) { panneau = null }

    EcranAvecBarre(
        titre = titre,
        retour = { if (panneau != null) panneau = null else navigateur.retour() },
        modifier = Modifier.testTag("ecran:$titre"),
        actions = { BoutonAide(navigateur, "importer") },
    ) {
        Column(Modifier.fillMaxSize()) {
            message?.let { m -> BandeauInfo(m.texte, Modifier.padding(horizontal = 16.dp), ton = m.ton, action = "Fermer", surAction = { message = null }) }
            if (enCours) BandeauInfo("Copie des fichiers sur la tablette…", Modifier.padding(horizontal = 16.dp))
            when (val p = panneau) {
                is Panneau.Supprimer -> ConfirmationSuppression(
                    p,
                    surConfirmer = {
                        panneau = null
                        portee.launch {
                            val n = gestion.supprimer(p.envoi.uuid)
                            message = MessageRecues(
                                if (rangeeSurNas(p.envoi)) {
                                    "« ${p.envoi.titre} » a quitté cette liste : elle reste rangée dans la bibliothèque, avec vos annotations."
                                } else {
                                    "« ${p.envoi.titre} » a été supprimée" + (if (n > 0) " avec ses annotations." else ".")
                                },
                                TonBandeau.INFO,
                            )
                        }
                    },
                    surAnnuler = { panneau = null },
                )
                is Panneau.Setlist -> ChoixSetlist(
                    p.envoi,
                    surChoisir = { s ->
                        panneau = null
                        portee.launch {
                            val ajoutee = gestion.ajouterASetlist(p.envoi, s.uuid)
                            message = if (ajoutee) {
                                MessageRecues("« ${p.envoi.titre} » a été ajoutée à la setlist « ${s.titre} ».", TonBandeau.SUCCES)
                            } else {
                                MessageRecues("« ${p.envoi.titre} » est déjà dans la setlist « ${s.titre} ».", TonBandeau.INFO)
                            }
                        }
                    },
                    surAnnuler = { panneau = null },
                )
                null -> {
                    EnTete(
                        scannerDisponible = scannerDisponible,
                        surImporter = { importer.launch(TypeRecu.MIMES_ACCEPTES) },
                        surScanner = scanner,
                    )
                    val liste = recues
                    when {
                        liste == null -> Chargement()
                        liste.isEmpty() -> AucuneRecue(scannerDisponible)
                        else -> ListeAdaptee(
                            elements = liste,
                            cle = { it.uuid },
                            parPage = if (estEink) 3 else 8,
                            modifier = Modifier.weight(1f),
                        ) { envoi ->
                            LigneRecue(
                                envoi = envoi,
                                navigateur = navigateur,
                                surSetlist = { panneau = Panneau.Setlist(envoi) },
                                surSupprimer = {
                                    portee.launch {
                                        panneau = Panneau.Supprimer(envoi, gestion.nombreAnnotations(envoi), gestion.setlistsAvec(envoi).size)
                                    }
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}

/** Range, sans réseau, les reçues dont la partie est arrivée (sauf si une synchro tourne : elle s'en charge). */
private suspend fun rangerSansReseau(conteneur: Conteneur) = withContext(conteneur.io) {
    if (MoteurSynchro.VERROU_GLOBAL.tryLock()) {
        try {
            runCatching { SuiviRecues(conteneur).verifierRangees() }
        } finally {
            MoteurSynchro.VERROU_GLOBAL.unlock()
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EnTete(scannerDisponible: Boolean, surImporter: () -> Unit, surScanner: () -> Unit) {
    if (ecranBas) {
        // Téléphone couché : les boutons seulement, la liste garde la hauteur.
        FlowRow(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            BoutonPrincipal("Importer des fichiers", surImporter)
            if (scannerDisponible) BoutonSecondaire("Scanner", surScanner)
        }
        return
    }
    Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(
            "Les partitions partagées depuis une autre appli, importées ou scannées arrivent ici. Elles se lisent " +
                "tout de suite, même sans réseau, puis partent au NAS à la prochaine synchronisation pour y être rangées.",
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.widthIn(max = 900.dp),
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            BoutonPrincipal("Importer des fichiers", surImporter)
            if (scannerDisponible) BoutonSecondaire("Scanner", surScanner)
        }
    }
}

@Composable
private fun AucuneRecue(scannerDisponible: Boolean) {
    val defile = if (ecranEtroit || ecranBas) defilementVertical() else Modifier
    Column(Modifier.fillMaxSize().then(defile).padding(if (ecranBas) 16.dp else 32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically)) {
        Text("Aucune partition reçue pour l'instant", style = MaterialTheme.typography.titleLarge)
        Text(
            "Depuis une autre appli (courriel, fichiers, navigateur), touchez « Partager » puis « Partitions »" +
                (if (scannerDisponible) ", ou scannez une partition papier." else "."),
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.widthIn(max = 560.dp),
        )
    }
}

private val FORMAT_JOUR = DateTimeFormatter.ofPattern("d MMMM 'à' H 'h' mm", Locale.FRANCE)
private val FORMAT_JOUR_ANNEE = DateTimeFormatter.ofPattern("d MMMM yyyy 'à' H 'h' mm", Locale.FRANCE)

/** « Reçue le 20 décembre à 22 h 12 » (l'année seulement si ce n'est pas celle d'aujourd'hui). */
internal fun texteRecueLe(creeLe: String, aujourdHui: LocalDate, zone: ZoneId = ZoneId.systemDefault()): String? {
    val quand = OutilsJson.lireDate(creeLe)?.atZone(zone) ?: return null
    val format = if (quand.year == aujourdHui.year) FORMAT_JOUR else FORMAT_JOUR_ANNEE
    return "Reçue le " + format.format(quand)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LigneRecue(envoi: EnvoiImport, navigateur: Navigateur, surSetlist: () -> Unit, surSupprimer: () -> Unit) {
    val conteneur = LocalConteneur.current
    val etat = TextesRecues.etat(envoi)
    val aujourdHui = remember(conteneur) { conteneur.horloges.maintenant().atZone(ZoneId.systemDefault()).toLocalDate() }
    val oeuvreDoublon by produceState<String?>(null, envoi) { value = Recues(conteneur).oeuvreDuDoublon(envoi) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(envoi.titre, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Text(
            listOfNotNull(TextesRecues.details(envoi), texteRecueLe(envoi.creeLe, aujourdHui)).joinToString(" · "),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            etat.texte,
            style = MaterialTheme.typography.bodyMedium,
            color = if (etat.aRegarder) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurface,
            fontWeight = if (etat.aRegarder) FontWeight.SemiBold else FontWeight.Normal,
        )
        if (!envoi.lisibleSurTablette) {
            Text(
                if (envoi.typeMime == TypeRecu.PDF.mime) "Ce PDF ne s'ouvre pas sur la tablette (protégé ou abîmé) ; il partira quand même au NAS."
                else "Cette photo ne peut pas s'afficher sur la tablette ; elle partira quand même au NAS.",
                style = MaterialTheme.typography.bodyMedium,
                color = LocalNuancier.current.attention,
            )
        }
        FlowRow(
            modifier = Modifier.padding(top = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            BoutonPrincipal("Lire", { navigateur.aller(RouteLecture(recue = envoi.uuid)) }, actif = envoi.lisibleSurTablette)
            BoutonSecondaire("Ajouter à une setlist", surSetlist)
            oeuvreDoublon?.let { o -> BoutonSecondaire("Voir dans la bibliothèque", { navigateur.aller(RouteOeuvre(o)) }) }
            BoutonTexte("Supprimer", surSupprimer)
        }
    }
}

@Composable
private fun Panneau(titre: String, defilement: Modifier = Modifier, contenu: @Composable () -> Unit) {
    val marge = if (ecranEtroit || ecranBas) 16.dp else 24.dp
    Surface(
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(LocalNuancier.current.bordure, if (estEink) MaterialTheme.colorScheme.outline else LocalNuancier.current.ligne),
        shape = MaterialTheme.shapes.medium,
        modifier = Modifier.padding(if (ecranBas) 8.dp else 20.dp).widthIn(max = 760.dp).fillMaxWidth(),
    ) {
        Column(defilement.padding(marge), verticalArrangement = Arrangement.spacedBy(if (ecranBas) 8.dp else 16.dp)) {
            Text(titre, style = MaterialTheme.typography.titleLarge)
            contenu()
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ConfirmationSuppression(p: Panneau.Supprimer, surConfirmer: () -> Unit, surAnnuler: () -> Unit) {
    // Défile si l'écran est trop petit : « Annuler » reste toujours atteignable.
    Panneau("Supprimer « ${p.envoi.titre} » ?", defilementVertical()) {
        Text(TextesRecues.confirmation(p.envoi, p.annotations, p.setlists), style = MaterialTheme.typography.bodyLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            BoutonPrincipal(if (p.annotations > 0) "Supprimer avec les annotations" else "Supprimer", surConfirmer)
            BoutonSecondaire("Annuler", surAnnuler)
        }
    }
}

private val FORMAT_DATE_SETLIST = DateTimeFormatter.ofPattern("EEEE d MMMM yyyy", Locale.FRANCE)

@Composable
private fun ChoixSetlist(envoi: EnvoiImport, surChoisir: (SetlistResume) -> Unit, surAnnuler: () -> Unit) {
    val conteneur = LocalConteneur.current
    val setlists by remember(conteneur) { conteneur.bibliotheque.setlists() }.collectAsState(initial = null)
    val aujourdHui = remember(conteneur) { conteneur.horloges.maintenant().atZone(ZoneId.systemDefault()).toLocalDate() }
    Column(Modifier.fillMaxSize()) {
        Panneau("Ajouter « ${envoi.titre} » à une setlist") {
            // Téléphone couché : la hauteur va à la liste, le titre dit déjà quoi choisir.
            if (!ecranBas) Text(
                "Choisissez la setlist : la partition y sera ajoutée à la fin. Vous pourrez la déplacer en modifiant la setlist.",
                style = MaterialTheme.typography.bodyLarge,
            )
            BoutonSecondaire("Annuler", surAnnuler)
        }
        val liste = setlists
        when {
            liste == null -> Chargement()
            liste.isEmpty() -> Text(
                "Aucune setlist sur la tablette. Créez-en une depuis l'écran Setlists, puis revenez ici.",
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.padding(horizontal = 24.dp),
            )
            else -> {
                // Les setlists à venir (et sans date) d'abord, les passées ensuite.
                val triees = liste.sortedBy { it.date != null && it.date < aujourdHui }
                ListeAdaptee(triees, cle = { it.uuid }, parPage = if (estEink) 6 else 10, modifier = Modifier.weight(1f)) { s ->
                    Column(
                        Modifier.fillMaxWidth().heightIn(min = 56.dp).clickable { surChoisir(s) }.padding(horizontal = 24.dp, vertical = 10.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(s.titre, style = MaterialTheme.typography.titleMedium)
                        val date = s.date?.let { d -> FORMAT_DATE_SETLIST.format(d).replaceFirstChar { it.uppercase() } } ?: "Sans date"
                        val morceaux = if (s.nbMorceaux == 1) "1 morceau" else "${s.nbMorceaux} morceaux"
                        Text(
                            listOf(date, s.lieu.takeIf { it.isNotBlank() }, morceaux).filterNotNull().joinToString(" · "),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}
