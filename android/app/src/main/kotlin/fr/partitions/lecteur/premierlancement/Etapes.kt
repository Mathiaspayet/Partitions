package fr.partitions.lecteur.premierlancement

import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.PerimetreLocal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.CarteMessage
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeChoix
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.reglages.TextesAutresComptes
import fr.partitions.lecteur.ui.reglages.TextesPerimetre
import fr.partitions.lecteur.ui.reglages.nombreAutresComptes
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

/** Tablette ou liseuse : le choix change aussitôt le thème (§12.9), et la présélection ne revient plus. */
@Composable
fun ChoixProfilEcran(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val portee = rememberCoroutineScope()
    fun choisir(p: ProfilEcran) = portee.launch { conteneur.reglages.modifier { it.copy(profilEcran = p, profilEcranChoisi = true) } }
    CartePage(modifier.selectableGroup()) {
        RangeeChoix(
            stringResource(R.string.premierlancement_liseuse_non), reglages.profilEcran == ProfilEcran.CLASSIQUE, Modifier.testTag("profil:classique"),
            icone = R.drawable.ic_tablette, valeur = stringResource(R.string.premierlancement_liseuse_non_detail),
        ) { choisir(ProfilEcran.CLASSIQUE) }
        RangeeChoix(
            stringResource(R.string.premierlancement_liseuse_oui), reglages.profilEcran == ProfilEcran.EINK, Modifier.testTag("profil:eink"),
            icone = R.drawable.ic_livre, valeur = stringResource(R.string.premierlancement_liseuse_oui_detail),
        ) { choisir(ProfilEcran.EINK) }
    }
}

/**
 * Le choix du périmètre (§7.3), avec la place que prend chaque choix et la place libre. L'estimation se fait sur les données
 * déjà reçues du NAS (fiches, setlists) : tant qu'elles n'y sont pas, aucune taille n'est dite.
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
    CartePage(modifier.selectableGroup()) {
        for (valeur in listOf(Perimetres.MES_PARTIES, Perimetres.MES_ENSEMBLES, Perimetres.TOUT, Perimetres.AUCUN)) {
            RangeeChoix(
                TextesPerimetre.libelle(valeur), reglages.perimetre == valeur, Modifier.testTag("perimetre:$valeur"),
                valeur = valeurPerimetre(valeur, estimations?.firstOrNull { it.perimetre == valeur }),
            ) { portee.launch { conteneur.reglages.modifier { it.copy(perimetre = valeur) } } }
        }
    }
    CartePage(Modifier.padding(top = ENTRE_CARTES)) {
        if (autres != 0) {
            RangeeInterrupteur(TextesAutresComptes.garder(autres), reglages.inclureAutreCompte, icone = R.drawable.accueil_formations) { v ->
                portee.launch { conteneur.reglages.modifier { it.copy(inclureAutreCompte = v) } }
            }
        }
        Rangee(stringResource(R.string.premierlancement_place_libre), icone = R.drawable.ic_stockage, valeur = placeLibre?.takeIf { it > 0 }?.let(Formats::taille) ?: " ")
    }
}

/** Une ligne : ce que le nom ne dit pas, et la place prise si elle est connue. */
@Composable
private fun valeurPerimetre(valeur: String, estimation: PerimetreLocal.Estimation?): String? {
    val precision = when (valeur) {
        Perimetres.MES_PARTIES -> stringResource(R.string.premierlancement_perimetre_mes_parties_detail)
        Perimetres.MES_ENSEMBLES -> stringResource(R.string.premierlancement_perimetre_mes_ensembles_detail)
        // « Aucune » garde quand même les reçues et les parties ouvertes ce mois-ci (§7.3).
        Perimetres.AUCUN -> stringResource(R.string.premierlancement_perimetre_aucun_detail)
        else -> null
    }
    val taille = estimation?.takeIf { it.nombre > 0 }?.let { e ->
        val nombre = if (valeur == Perimetres.MES_PARTIES || valeur == Perimetres.TOUT) Formats.nombre(e.nombre, "partition") else null
        listOfNotNull(nombre, Formats.taille(e.octets)).joinToString(" · ")
    }
    return listOfNotNull(precision, taille).joinToString(" · ").ifEmpty { null }
}

/** Une autorisation d'Android : à quoi elle sert, son état, et le bouton qui ouvre l'écran d'Android. */
@Composable
private fun EtapeAutorisation(
    @DrawableRes icone: Int,
    question: String,
    explication: String,
    accordee: (Context) -> Boolean,
    intent: (Context) -> Intent,
    texteBouton: String,
    texteAccordee: String,
    modifier: Modifier = Modifier,
) {
    val contexte = LocalContext.current
    var tour by remember { mutableIntStateOf(0) }
    // On revient de l'écran d'Android : on relit l'état.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { tour++ }
    val ok = remember(tour) { accordee(contexte) }
    var introuvable by remember { mutableIntStateOf(0) }
    CarteMessage(question, modifier, icone = if (ok) R.drawable.accueil_coche else icone, texte = if (ok) texteAccordee else explication) {
        if (!ok) {
            BoutonSecondaire(texteBouton, { if (!Autorisations.ouvrir(contexte, intent(contexte))) introuvable++ }, Modifier.padding(top = 6.dp))
            if (introuvable > 0) Text(stringResource(R.string.premierlancement_ecran_introuvable), style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** L'accès « Ne pas déranger » : demandé ici, jamais à l'entrée en scène (règle d'or 6). */
@Composable
fun EtapeNePasDeranger(modifier: Modifier = Modifier) = EtapeAutorisation(
    icone = R.drawable.ic_lune,
    question = stringResource(R.string.premierlancement_npd_question),
    explication = stringResource(R.string.premierlancement_npd_explication),
    accordee = Autorisations::nePasDerangerAccorde,
    intent = { Autorisations.intentNePasDeranger() },
    texteBouton = stringResource(R.string.premierlancement_npd_bouton),
    texteAccordee = stringResource(R.string.premierlancement_npd_accorde),
    modifier = modifier,
)

/** L'exemption d'optimisation de batterie : la synchro en arrière-plan passe mieux. */
@Composable
fun EtapeBatterie(modifier: Modifier = Modifier) = EtapeAutorisation(
    icone = R.drawable.accueil_synchro,
    question = stringResource(R.string.premierlancement_batterie_question),
    explication = stringResource(R.string.premierlancement_batterie_explication),
    accordee = Autorisations::batterieExemptee,
    intent = Autorisations::intentBatterie,
    texteBouton = stringResource(R.string.premierlancement_batterie_bouton),
    texteAccordee = stringResource(R.string.premierlancement_batterie_accorde),
    modifier = modifier,
)
