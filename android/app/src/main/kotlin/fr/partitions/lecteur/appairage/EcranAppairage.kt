package fr.partitions.lecteur.appairage

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.noyau.appairage.PolitiqueAdresses
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Appairage (§6.6, §12.11) : adresse du NAS et code, ou QR code, à la maison comme ailleurs ; `route.lien` pré-remplit l'écran
 * quand on arrive par un lien `partitions://appairer?…`. Un ré-appairage ne fait rien perdre.
 *
 * Après la réussite : si le premier lancement est fini, on revient en arrière et une synchro part ;
 * sinon on revient au premier lancement, qui continue.
 */
@Composable
fun EcranAppairage(route: RouteAppairage, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val titre = stringResource(R.string.appairage_titre)
    val portee = rememberCoroutineScope()
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopCenter) {
            ContenuAppairage(
                lien = route.lien,
                surReussite = {
                    portee.launch {
                        if (conteneur.reglages.actuels().premierLancementTermine) conteneur.declencheursSynchro.demander()
                        navigateur.retour()
                    }
                },
                modifier = Modifier.padding(24.dp),
            )
        }
    }
}

/**
 * Le formulaire d'appairage, réutilisé par le premier lancement. `lien` : un lien d'appairage à lire
 * pour pré-remplir (rien n'est envoyé avant que la personne touche « Relier la tablette »).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContenuAppairage(lien: String?, surReussite: (ServiceAppairage.Resultat.Reussi) -> Unit, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val service = conteneur.declencheursSynchro.appairage
    val contexte = LocalContext.current
    val portee = rememberCoroutineScope()
    val pre = remember(lien) { service.lireLien(lien) }

    // Le lien qui a rempli les champs : celui de l'ouverture de l'écran, puis le dernier QR code scanné. Ses
    // autres adresses et son autre code servent aussi (gardé pendant une rotation, comme les champs).
    var lienLu by rememberSaveable(lien) { mutableStateOf(lien) }
    var adresse by rememberSaveable(lien) { mutableStateOf(pre?.adresse?.ifEmpty { null } ?: "http://") }
    var code by rememberSaveable(lien) { mutableStateOf(pre?.code ?: "") }
    var message by rememberSaveable(lien) { mutableStateOf(pre?.message) }
    var enCours by remember { mutableStateOf(false) }
    var reussi by remember { mutableStateOf<ServiceAppairage.Resultat.Reussi?>(null) }
    var scanner by remember { mutableStateOf(false) }
    val camera = remember { aUneCamera(contexte) }

    fun relier() {
        if (enCours) return
        enCours = true
        message = null
        portee.launch {
            when (val r = service.appairer(adresse, code, service.lireLien(lienLu)?.lien)) {
                is ServiceAppairage.Resultat.Reussi -> {
                    reussi = r
                    surReussite(r)
                }
                is ServiceAppairage.Resultat.Echec -> message = r.message
            }
            enCours = false
        }
    }

    val demandeCamera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { accordee ->
        if (accordee) scanner = true else message = contexte.getString(R.string.appairage_camera_refusee)
    }
    var lienScanne by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(lienScanne) {
        val l = lienScanne ?: return@LaunchedEffect
        scanner = false
        val lu = service.lireLien(l)
        if (lu != null) {
            if (lu.adresse.isNotEmpty()) adresse = lu.adresse
            if (lu.code.isNotEmpty()) code = lu.code
            lienLu = l
            message = lu.message
            // Le QR code a été visé exprès : on relie aussitôt s'il est complet.
            if (lu.message == null && lu.code.isNotEmpty()) relier()
        }
        lienScanne = null // le même QR code, visé de nouveau après un échec, compte aussi
    }

    Column(modifier.widthIn(max = 600.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        val dejaRelie by produceState(false) { value = withContext(conteneur.io) { conteneur.coffre.jeton() != null } }
        // Sans caméra, pas de bouton « Scanner » : l'explication n'en parle pas.
        Text(
            stringResource(if (camera) R.string.appairage_explication else R.string.appairage_explication_sans_camera),
            style = MaterialTheme.typography.bodyLarge,
        )
        if (dejaRelie && reussi == null) {
            BandeauInfo(stringResource(R.string.appairage_deja), ton = TonBandeau.INFO)
        }
        OutlinedTextField(
            value = adresse,
            onValueChange = { adresse = ServiceAppairage.adresseTapee(it) },
            label = { Text(stringResource(R.string.appairage_adresse)) },
            supportingText = { Text(stringResource(R.string.appairage_adresse_aide)) },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next, autoCorrectEnabled = false),
            modifier = Modifier.fillMaxWidth().testTag("appairage:adresse"),
        )
        OutlinedTextField(
            value = code,
            onValueChange = { code = it },
            label = { Text(stringResource(R.string.appairage_code)) },
            supportingText = {
                Text(stringResource(if (PolitiqueAdresses.estHttps(adresse.trim())) R.string.appairage_code_aide_https else R.string.appairage_code_aide))
            },
            singleLine = true,
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Characters,
                keyboardType = KeyboardType.Ascii,
                imeAction = ImeAction.Done,
                autoCorrectEnabled = false,
            ),
            modifier = Modifier.fillMaxWidth().testTag("appairage:code"),
        )
        message?.let {
            BandeauInfo(it, ton = TonBandeau.ATTENTION, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        }
        reussi?.let { r ->
            BandeauInfo(
                stringResource(R.string.appairage_reussi, r.nomAffiche.ifBlank { stringResource(R.string.appairage_votre_compte) }),
                ton = TonBandeau.SUCCES,
            )
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            BoutonPrincipal(
                texte = stringResource(if (enCours) R.string.appairage_en_cours else R.string.appairage_relier),
                onClick = ::relier,
                actif = !enCours,
            )
            if (camera) {
                BoutonSecondaire(
                    texte = stringResource(if (scanner) R.string.appairage_scanner_fermer else R.string.appairage_scanner),
                    onClick = {
                        when {
                            scanner -> scanner = false
                            ContextCompat.checkSelfPermission(contexte, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED -> scanner = true
                            else -> demandeCamera.launch(Manifest.permission.CAMERA)
                        }
                    },
                    actif = !enCours,
                )
            }
        }
        if (scanner) {
            Text(stringResource(R.string.appairage_scanner_aide), style = MaterialTheme.typography.bodyMedium)
            ScannerQr(surLien = { lienScanne = it }, modifier = Modifier.fillMaxWidth().height(320.dp))
        }
    }
}
