package fr.partitions.lecteur.synchro

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.ColonnePage
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.LocalMargePage
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.etat.MessagesEtat
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteBibliotheque
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Première synchronisation, au premier plan, avec sa progression (§12.3, §12.11). L'écran reste
 * allumé (`FLAG_KEEP_SCREEN_ON`) le temps du premier remplissage. À la fin : `premierLancementTermine`
 * passe à vrai et la bibliothèque s'ouvre. Si le NAS ne répond pas, on peut réessayer ou continuer
 * sans attendre (la synchro reprendra seule).
 */
@Composable
fun EcranPremiereSynchro(navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val orchestrateur = conteneur.declencheursSynchro.orchestrateur
    val portee = rememberCoroutineScope()
    var essai by rememberSaveable { mutableIntStateOf(0) }
    // « Télécharger maintenant » : la personne a lu combien de Mo, on ne le redemande plus sur cet écran.
    var memeFacture by rememberSaveable { mutableStateOf(false) }
    var resultat by remember { mutableStateOf<ResultatSynchro?>(null) }
    val progression by orchestrateur.progression.collectAsStateWithLifecycle()

    GarderEcranAllume()
    LaunchedEffect(essai) {
        resultat = null
        var r = orchestrateur.synchroniser(memeFacture = memeFacture)
        // Une synchro tournait déjà (celle des fiches, lancée après l'appairage) : on attend sa fin.
        while (r.issue == IssueSynchro.DEJA_EN_COURS) {
            delay(500)
            r = orchestrateur.synchroniser(memeFacture = memeFacture)
        }
        resultat = r
    }
    ContenuPremiereSynchro(
        resultat = resultat,
        progression = progression,
        surReessayer = { essai++ },
        surTerminer = {
            portee.launch {
                conteneur.reglages.modifier { it.copy(premierLancementTermine = true) }
                navigateur.remplacerTout(RouteBibliotheque)
            }
        },
        surRelier = { navigateur.aller(RouteAppairage()) },
        surMettreAJour = { navigateur.aller(RouteMiseAJour) },
        surTelecharger = {
            memeFacture = true
            essai++
        },
    )
}

/** Le contenu de l'écran pour un état donné (sans rien lancer : pour les captures). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContenuPremiereSynchro(
    resultat: ResultatSynchro?,
    progression: Progression,
    surReessayer: () -> Unit,
    surTerminer: () -> Unit,
    surRelier: () -> Unit,
    surMettreAJour: () -> Unit,
    surTelecharger: () -> Unit = {},
) {
    val titre = stringResource(R.string.synchro_titre_premiere)
    EcranAvecBarre(titre = titre, modifier = Modifier.testTag("ecran:$titre")) {
        // Pas de bouton retour : le titre, et le texte dessous, commencent au bord.
        CompositionLocalProvider(LocalMargePage provides 16.dp) {
            ColonnePage {
                if (resultat == null) {
                    Text(stringResource(R.string.synchro_en_cours_titre), style = MaterialTheme.typography.titleLarge)
                    Text(stringResource(R.string.synchro_en_cours_explication), style = MaterialTheme.typography.bodyLarge)
                    Avancement(progression)
                    return@ColonnePage
                }
                val continuer = stringResource(R.string.synchro_continuer_sans_attendre)
                when {
                    !resultat.appairee -> {
                        BandeauInfo(stringResource(R.string.synchro_pas_appairee), ton = TonBandeau.ATTENTION)
                        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            BoutonPrincipal(stringResource(R.string.synchro_relier), surRelier)
                            BoutonTexte(continuer, surTerminer)
                        }
                    }
                    resultat.issue == IssueSynchro.TERMINEE && resultat.attenteWifi != null -> {
                        // Données mobiles (§12.4) : jamais « Vos partitions sont sur la tablette », c'est faux.
                        val attente = resultat.attenteWifi
                        Text(stringResource(R.string.synchro_attente_wifi_titre), style = MaterialTheme.typography.titleLarge)
                        BandeauInfo(MessagesEtat.attenteWifi(attente), ton = TonBandeau.ATTENTION)
                        Text(stringResource(R.string.synchro_attente_wifi_explication), style = MaterialTheme.typography.bodyLarge)
                        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            BoutonPrincipal(stringResource(R.string.synchro_ouvrir_bibliotheque), surTerminer)
                            BoutonSecondaire(stringResource(R.string.synchro_telecharger_maintenant, Formats.taille(attente.octets)), surTelecharger)
                        }
                    }
                    resultat.issue == IssueSynchro.TERMINEE -> {
                        Text(stringResource(R.string.synchro_terminee_titre), style = MaterialTheme.typography.titleLarge)
                        BandeauInfo(stringResource(R.string.synchro_terminee), ton = TonBandeau.SUCCES)
                        if (resultat.placeManquante != null) {
                            BandeauInfo(resultat.message ?: "", ton = TonBandeau.ATTENTION)
                        } else if (resultat.fichiersManquants > 0) {
                            BandeauInfo(
                                pluralStringResource(R.plurals.synchro_manquants_plus_tard, resultat.fichiersManquants, resultat.fichiersManquants),
                                ton = TonBandeau.INFO,
                            )
                        }
                        BoutonPrincipal(stringResource(R.string.synchro_ouvrir_bibliotheque), surTerminer)
                    }
                    resultat.issue == IssueSynchro.JETON_REFUSE -> {
                        BandeauInfo(resultat.message ?: OrchestrateurSynchro.TEXTE_JETON_REFUSE, ton = TonBandeau.ATTENTION)
                        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            BoutonPrincipal(stringResource(R.string.synchro_relier_de_nouveau), surRelier)
                            BoutonTexte(continuer, surTerminer)
                        }
                    }
                    resultat.issue == IssueSynchro.MAJ_REQUISE -> {
                        BandeauInfo(resultat.message ?: OrchestrateurSynchro.TEXTE_MAJ_REQUISE, ton = TonBandeau.ATTENTION)
                        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            BoutonPrincipal(stringResource(R.string.synchro_mettre_a_jour), surMettreAJour)
                            BoutonTexte(continuer, surTerminer)
                        }
                    }
                    else -> {
                        // NAS éteint ou hors de portée (jamais présenté comme une faute), ou autre souci.
                        val texte = if (resultat.issue == IssueSynchro.NAS_INJOIGNABLE) stringResource(R.string.synchro_nas_injoignable)
                        else resultat.message ?: OrchestrateurSynchro.TEXTE_ERREUR
                        BandeauInfo(texte, ton = TonBandeau.INFO)
                        Text(stringResource(R.string.synchro_reprise_seule), style = MaterialTheme.typography.bodyLarge)
                        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            BoutonPrincipal(stringResource(R.string.synchro_reessayer), surReessayer)
                            BoutonSecondaire(continuer, surTerminer)
                        }
                    }
                }
            }
        }
    }
}

/** L'étape en cours et son avancement ; en e-ink, du texte seulement (pas d'animation). */
@Composable
fun Avancement(progression: Progression, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().testTag("synchro:avancement"), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        val etape = progression.etape ?: EtapeSynchro.CONNEXION
        val detail = if (progression.total > 0 && etape in setOf(EtapeSynchro.FICHIERS, EtapeSynchro.RECUES, EtapeSynchro.MINIATURES)) {
            " " + stringResource(R.string.synchro_sur, progression.faits.coerceAtMost(progression.total), progression.total)
        } else {
            ""
        }
        Text(etape.texte + detail, style = MaterialTheme.typography.titleSmall.chiffres)
        val fraction = progression.fraction
        when {
            fraction != null -> LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth().height(6.dp), gapSize = 0.dp, drawStopIndicator = {})
            !estEink -> LinearProgressIndicator(modifier = Modifier.fillMaxWidth().height(6.dp), gapSize = 0.dp)
        }
    }
}

/** Garde l'écran allumé tant que le composable est affiché (FLAG_KEEP_SCREEN_ON). */
@Composable
fun GarderEcranAllume() {
    val contexte = LocalContext.current
    DisposableEffect(contexte) {
        val fenetre = contexte.activite()?.window
        fenetre?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        onDispose { fenetre?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
    }
}

private tailrec fun Context.activite(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activite()
    else -> null
}
