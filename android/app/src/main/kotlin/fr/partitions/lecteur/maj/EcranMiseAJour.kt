package fr.partitions.lecteur.maj

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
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
import fr.partitions.lecteur.ui.composants.CarteMessage
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.composants.margeCartes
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
        PageCartes {
            when {
                enScene -> CarteMessage(stringResource(R.string.maj_plus_tard), icone = R.drawable.ic_projecteur, texte = MiseAJour.TEXTE_SCENE)
                version != null -> CarteMessage(stringResource(R.string.maj_prete, version.versionNom), icone = R.drawable.accueil_recues, texte = stringResource(R.string.maj_explication)) {
                    BoutonPrincipal(stringResource(if (enCours) R.string.maj_envoi_en_cours else R.string.maj_installer), surInstaller, Modifier.padding(top = 6.dp), actif = !enCours)
                }
                enAttente != null -> CarteMessage(
                    stringResource(R.string.maj_attente_wifi, enAttente.versionNom), icone = R.drawable.ic_reseau,
                    texte = stringResource(R.string.maj_attente_wifi_explication, Formats.taille(enAttente.taille)),
                ) {
                    BoutonSecondaire(stringResource(if (enCours) R.string.maj_telechargement else R.string.maj_telecharger), surTelecharger, Modifier.padding(top = 6.dp), actif = !enCours)
                }
                else -> CarteMessage(
                    stringResource(R.string.maj_a_jour), icone = R.drawable.accueil_coche, texte = if (verifie) stringResource(R.string.maj_rien_de_neuf) else null,
                ) {
                    BoutonSecondaire(stringResource(if (enCours) R.string.maj_verification else R.string.maj_verifier), surVerifier, Modifier.padding(top = 6.dp), actif = !enCours)
                }
            }
            if (message != null && !enScene) {
                BandeauInfo(message, Modifier.padding(horizontal = margeCartes).padding(top = ENTRE_CARTES), ton = TonBandeau.ATTENTION)
            }
            CartePage(Modifier.padding(top = ENTRE_CARTES)) {
                Rangee(stringResource(R.string.maj_installee), icone = R.drawable.ic_info, valeur = stringResource(R.string.maj_installee_valeur, versionInstallee, codeInstalle))
            }
        }
    }
}
