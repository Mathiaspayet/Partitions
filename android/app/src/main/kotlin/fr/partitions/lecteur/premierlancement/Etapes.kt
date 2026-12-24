package fr.partitions.lecteur.premierlancement

import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.Rond
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.reglages.nombreAutresComptes
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.modeles.Perimetres
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/*
 * Les étapes du premier lancement, chacune réutilisable telle quelle par les réglages (§12.11 : chaque
 * étape, sauf l'appairage, se retrouve dans les réglages). Elles lisent et écrivent les réglages de
 * l'appareil elles-mêmes : il suffit de les poser dans un écran.
 */

/** Accès « Ne pas déranger » et exemption d'optimisation de batterie : état et écrans d'Android. */
object Autorisations {
    fun nePasDerangerAccorde(contexte: Context): Boolean =
        contexte.getSystemService(NotificationManager::class.java)?.isNotificationPolicyAccessGranted == true

    fun intentNePasDeranger(): Intent = Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    fun batterieExemptee(contexte: Context): Boolean =
        contexte.getSystemService(PowerManager::class.java)?.isIgnoringBatteryOptimizations(contexte.packageName) == true

    fun intentBatterie(contexte: Context): Intent =
        Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${contexte.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    /** Ouvre un écran d'Android ; s'il n'existe pas sur cet appareil, rend faux (on explique alors autrement). */
    fun ouvrir(contexte: Context, intent: Intent): Boolean = try {
        contexte.startActivity(intent)
        true
    } catch (e: Exception) {
        false
    }
}

/** Une option à choisir, sur toute la largeur, avec un titre et une explication (cible de 56 dp en e-ink). */
@Composable
fun OptionChoix(
    titre: String,
    explication: String,
    choisie: Boolean,
    surChoix: () -> Unit,
    modifier: Modifier = Modifier,
    detail: String? = null,
) {
    val n = LocalNuancier.current
    val schema = MaterialTheme.colorScheme
    Row(
        modifier
            .fillMaxWidth()
            .clip(LocalFormes.current.carte)
            .background(if (choisie) schema.primaryContainer else schema.surface)
            // Choisie, le cadre prend l'accent, comme pour une puce ; deux fois plus épais sur liseuse, où il est déjà noir.
            .border(if (choisie && estEink) n.bordure * 2 else n.bordure, if (choisie) schema.primary else n.cadre, LocalFormes.current.carte)
            .selectable(selected = choisie, onClick = surChoix, role = Role.RadioButton)
            .padding(horizontal = 16.dp, vertical = 12.dp)
            .heightIn(min = if (estEink) 56.dp else 44.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Rond(choisie)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
            Text(titre, style = MaterialTheme.typography.titleSmall)
            Text(explication, style = MaterialTheme.typography.bodyMedium, color = schema.onSurfaceVariant)
            if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium.chiffres, fontWeight = Graisses.BOUTON)
        }
    }
}

/** « Est-ce une liseuse ? » : le choix change aussitôt le thème (§12.9), et la présélection ne revient plus. */
@Composable
fun ChoixProfilEcran(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val portee = rememberCoroutineScope()
    fun choisir(p: ProfilEcran) = portee.launch { conteneur.reglages.modifier { it.copy(profilEcran = p, profilEcranChoisi = true) } }
    Column(modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(R.string.premierlancement_liseuse_question), style = MaterialTheme.typography.titleLarge)
        Text(stringResource(R.string.premierlancement_liseuse_explication), style = MaterialTheme.typography.bodyLarge)
        OptionChoix(
            titre = stringResource(R.string.premierlancement_liseuse_oui),
            explication = stringResource(R.string.premierlancement_liseuse_oui_detail),
            choisie = reglages.profilEcran == ProfilEcran.EINK,
            surChoix = { choisir(ProfilEcran.EINK) },
            modifier = Modifier.testTag("profil:eink"),
        )
        OptionChoix(
            titre = stringResource(R.string.premierlancement_liseuse_non),
            explication = stringResource(R.string.premierlancement_liseuse_non_detail),
            choisie = reglages.profilEcran == ProfilEcran.CLASSIQUE,
            surChoix = { choisir(ProfilEcran.CLASSIQUE) },
            modifier = Modifier.testTag("profil:classique"),
        )
    }
}

/**
 * Le choix du périmètre (§7.3), avec l'estimation de la taille de chaque choix et la place libre.
 * L'estimation se fait sur les données déjà reçues du NAS (fiches, setlists) : avant la première
 * synchro, la taille n'est pas encore connue et on le dit.
 */
@Composable
fun ChoixPerimetre(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val progression by conteneur.declencheursSynchro.orchestrateur.progression.collectAsStateWithLifecycle()
    val dernier by conteneur.declencheursSynchro.orchestrateur.dernier.collectAsStateWithLifecycle()
    val portee = rememberCoroutineScope()
    val estimations by produceState<List<PerimetreLocal.Estimation>?>(null, reglages.inclureAutreCompte, progression.enCours, dernier) {
        value = withContext(conteneur.io) {
            val utilisateur = conteneur.depot.etat().utilisateur ?: return@withContext null
            PerimetreLocal(conteneur.base, conteneur.depot)
                .estimer(utilisateur, reglages.inclureAutreCompte, conteneur.horloges.maintenant())
                .takeIf { liste -> liste.any { it.nombre > 0 } }
        }
    }
    val autres = nombreAutresComptes()
    val placeLibre by produceState<Long?>(null) {
        value = withContext(conteneur.io) { runCatching { conteneur.declencheursSynchro.placeLibre() }.getOrNull() }
    }
    val options = listOf(
        Triple(Perimetres.MES_PARTIES, R.string.premierlancement_perimetre_mes_parties, R.string.premierlancement_perimetre_mes_parties_detail),
        Triple(Perimetres.MES_ENSEMBLES, R.string.premierlancement_perimetre_mes_ensembles, R.string.premierlancement_perimetre_mes_ensembles_detail),
        Triple(Perimetres.TOUT, R.string.premierlancement_perimetre_tout, R.string.premierlancement_perimetre_tout_detail),
        Triple(Perimetres.AUCUN, R.string.premierlancement_perimetre_aucun, R.string.premierlancement_perimetre_aucun_detail),
    )
    Column(modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(R.string.premierlancement_perimetre_question), style = MaterialTheme.typography.titleLarge)
        Text(stringResource(R.string.premierlancement_perimetre_explication), style = MaterialTheme.typography.bodyLarge)
        for ((valeur, titre, detail) in options) {
            val estimation = estimations?.firstOrNull { it.perimetre == valeur }
            OptionChoix(
                titre = stringResource(titre),
                explication = stringResource(detail),
                detail = estimation?.let { e ->
                    val taille = "${Formats.nombre(e.nombre, "partition")} · ${Formats.taille(e.octets)}"
                    when {
                        e.nombre == 0 -> stringResource(R.string.premierlancement_perimetre_rien)
                        // « Aucune » garde quand même les reçues et les parties ouvertes ce mois-ci (§7.3).
                        valeur == Perimetres.AUCUN -> stringResource(R.string.premierlancement_perimetre_aucun_quand_meme, taille)
                        else -> taille
                    }
                },
                choisie = reglages.perimetre == valeur,
                surChoix = { portee.launch { conteneur.reglages.modifier { it.copy(perimetre = valeur) } } },
                modifier = Modifier.testTag("perimetre:$valeur"),
            )
        }
        if (autres != 0) {
            Row(
                Modifier.fillMaxWidth().heightIn(min = 56.dp).toggleable(
                    value = reglages.inclureAutreCompte,
                    role = Role.Checkbox,
                    onValueChange = { v -> portee.launch { conteneur.reglages.modifier { it.copy(inclureAutreCompte = v) } } },
                ),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Checkbox(checked = reglages.inclureAutreCompte, onCheckedChange = null)
                Column(Modifier.padding(start = 12.dp)) {
                    Text(pluralStringResource(R.plurals.premierlancement_perimetre_autre_compte, autres ?: 1), style = MaterialTheme.typography.titleSmall)
                    Text(
                        pluralStringResource(R.plurals.premierlancement_perimetre_autre_compte_detail, autres ?: 1),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        val infoTaille = when {
            estimations == null && progression.enCours -> stringResource(R.string.premierlancement_perimetre_calcul)
            estimations == null -> stringResource(R.string.premierlancement_perimetre_inconnu)
            else -> null
        }
        val texte = listOfNotNull(
            infoTaille,
            placeLibre?.takeIf { it > 0 }?.let { stringResource(R.string.premierlancement_place_libre, Formats.taille(it)) },
        ).joinToString(" ")
        if (texte.isNotEmpty()) BandeauInfo(texte, ton = TonBandeau.INFO)
    }
}

/** Une autorisation d'Android : explication, état (accordée ou non) et bouton qui ouvre l'écran d'Android. */
@Composable
private fun EtapeAutorisation(
    question: String,
    explication: String,
    accordee: (Context) -> Boolean,
    intent: (Context) -> Intent,
    texteBouton: String,
    texteAccordee: String,
    texteNonAccordee: String,
    modifier: Modifier = Modifier,
) {
    val contexte = LocalContext.current
    var tour by remember { mutableIntStateOf(0) }
    // On revient de l'écran d'Android : on relit l'état.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { tour++ }
    val ok = remember(tour) { accordee(contexte) }
    var introuvable by remember { mutableIntStateOf(0) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(question, style = MaterialTheme.typography.titleLarge)
        Text(explication, style = MaterialTheme.typography.bodyLarge)
        if (ok) {
            BandeauInfo(texteAccordee, ton = TonBandeau.SUCCES)
        } else {
            BandeauInfo(texteNonAccordee, ton = TonBandeau.INFO)
            BoutonSecondaire(texteBouton, { if (!Autorisations.ouvrir(contexte, intent(contexte))) introuvable++ })
            if (introuvable > 0) {
                Text(stringResource(R.string.premierlancement_ecran_introuvable), style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

/** L'accès « Ne pas déranger » : demandé ici, jamais à l'entrée en scène (règle d'or 6). */
@Composable
fun EtapeNePasDeranger(modifier: Modifier = Modifier) = EtapeAutorisation(
    question = stringResource(R.string.premierlancement_npd_question),
    explication = stringResource(R.string.premierlancement_npd_explication),
    accordee = Autorisations::nePasDerangerAccorde,
    intent = { Autorisations.intentNePasDeranger() },
    texteBouton = stringResource(R.string.premierlancement_npd_bouton),
    texteAccordee = stringResource(R.string.premierlancement_npd_accorde),
    texteNonAccordee = stringResource(R.string.premierlancement_npd_non_accorde),
    modifier = modifier,
)

/** L'exemption d'optimisation de batterie : la synchro en arrière-plan passe mieux. */
@Composable
fun EtapeBatterie(modifier: Modifier = Modifier) = EtapeAutorisation(
    question = stringResource(R.string.premierlancement_batterie_question),
    explication = stringResource(R.string.premierlancement_batterie_explication),
    accordee = Autorisations::batterieExemptee,
    intent = Autorisations::intentBatterie,
    texteBouton = stringResource(R.string.premierlancement_batterie_bouton),
    texteAccordee = stringResource(R.string.premierlancement_batterie_accorde),
    texteNonAccordee = stringResource(R.string.premierlancement_batterie_non_accorde),
    modifier = modifier,
)
