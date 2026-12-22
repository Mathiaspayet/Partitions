package fr.partitions.lecteur.maj

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import kotlinx.coroutines.launch

/**
 * Mise à jour de l'appli (§12.11) : version installée, version prête, et le bouton « Installer » qui
 * envoie d'abord la file au NAS. Jamais en scène.
 */
@Composable
fun EcranMiseAJour(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val miseAJour = conteneur.declencheursSynchro.miseAJour
    val version by miseAJour.disponible.collectAsStateWithLifecycle()
    val enAttente by miseAJour.enAttenteDeWifi.collectAsStateWithLifecycle()
    val message by miseAJour.message.collectAsStateWithLifecycle()
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val contexte = LocalContext.current
    val portee = rememberCoroutineScope()
    var enCours by remember { mutableStateOf(false) }
    var verifie by remember { mutableStateOf(false) }
    val verifier = { memeFacture: Boolean ->
        enCours = true
        portee.launch {
            miseAJour.verifier(memeFacture)
            verifie = true
            enCours = false
        }
        Unit
    }
    ContenuMiseAJour(
        versionInstallee = conteneur.versionNom,
        codeInstalle = conteneur.versionCode,
        version = version,
        message = message,
        enScene = enScene,
        enCours = enCours,
        verifie = verifie,
        surInstaller = {
            enCours = true
            portee.launch {
                miseAJour.installer(contexte)
                enCours = false
            }
        },
        surVerifier = { verifier(false) },
        surRetour = navigateur::retour,
        enAttente = enAttente,
        surTelecharger = { verifier(true) },
    )
}

/** Le contenu de l'écran pour un état donné (captures). */
@Composable
fun ContenuMiseAJour(
    versionInstallee: String,
    codeInstalle: Long,
    version: MiseAJour.VersionPrete?,
    message: String?,
    enScene: Boolean,
    enCours: Boolean,
    verifie: Boolean,
    surInstaller: () -> Unit,
    surVerifier: () -> Unit,
    surRetour: () -> Unit,
    enAttente: MiseAJour.VersionEnAttente? = null,
    surTelecharger: () -> Unit = {},
) {
    val titre = stringResource(R.string.maj_titre)
    EcranAvecBarre(titre = titre, retour = surRetour, modifier = Modifier.testTag("ecran:$titre")) {
        Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopCenter) {
            Column(Modifier.widthIn(max = 640.dp).fillMaxWidth().padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text(stringResource(R.string.maj_installee, versionInstallee, codeInstalle), style = MaterialTheme.typography.bodyLarge)
                when {
                    enScene -> BandeauInfo(MiseAJour.TEXTE_SCENE, ton = TonBandeau.INFO)
                    version != null -> {
                        Text(stringResource(R.string.maj_prete, version.versionNom), style = MaterialTheme.typography.titleLarge)
                        Text(stringResource(R.string.maj_explication), style = MaterialTheme.typography.bodyLarge)
                        BoutonPrincipal(
                            stringResource(if (enCours) R.string.maj_envoi_en_cours else R.string.maj_installer),
                            surInstaller,
                            actif = !enCours,
                        )
                    }
                    enAttente != null -> {
                        Text(stringResource(R.string.maj_attente_wifi, enAttente.versionNom), style = MaterialTheme.typography.titleLarge)
                        Text(stringResource(R.string.maj_attente_wifi_explication, Formats.taille(enAttente.taille)), style = MaterialTheme.typography.bodyLarge)
                        BoutonSecondaire(
                            stringResource(if (enCours) R.string.maj_telechargement else R.string.maj_telecharger),
                            surTelecharger,
                            actif = !enCours,
                        )
                    }
                    else -> {
                        Text(stringResource(R.string.maj_a_jour), style = MaterialTheme.typography.titleLarge)
                        Text(stringResource(R.string.maj_a_jour_explication), style = MaterialTheme.typography.bodyLarge)
                        if (verifie) BandeauInfo(stringResource(R.string.maj_rien_de_neuf), ton = TonBandeau.INFO)
                        BoutonSecondaire(
                            stringResource(if (enCours) R.string.maj_verification else R.string.maj_verifier),
                            surVerifier,
                            actif = !enCours,
                        )
                    }
                }
                if (message != null && !enScene) BandeauInfo(message, ton = TonBandeau.ATTENTION)
            }
        }
    }
}
