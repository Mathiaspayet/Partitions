package fr.partitions.lecteur.premierlancement

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.appairage.ContenuAppairage
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.BoutonsCartes
import fr.partitions.lecteur.ui.composants.CarteMessage
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ENTRE_GROUPES
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RoutePedale
import fr.partitions.lecteur.ui.navigation.RoutePremiereSynchro
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Les étapes du premier lancement, dans l'ordre du §12.11 (la première synchronisation a son écran). */
enum class EtapePremierLancement { BIENVENUE, APPAIRAGE, LISEUSE, PERIMETRE, NE_PAS_DERANGER, BATTERIE, PEDALE }

/**
 * Premier lancement (§12.11) : bienvenue, appairage, « Est-ce une liseuse ? », périmètre, « Ne pas
 * déranger », batterie, pédale, puis l'écran « Première synchronisation », qui termine le premier
 * lancement (`premierLancementTermine = true`) et ouvre la bibliothèque.
 *
 * Les autorisations d'Android se demandent ici, jamais à l'entrée en scène (règle d'or 6).
 */
@Composable
fun EcranPremierLancement(navigateur: Navigateur) {
    var etape by rememberSaveable { mutableStateOf(EtapePremierLancement.BIENVENUE) }
    EcranPremierLancement(etape = etape, surEtape = { etape = it }, navigateur = navigateur)
}

/** Le même écran, à une étape donnée (pour les captures et les tests). */
@Composable
fun EcranPremierLancement(etape: EtapePremierLancement, surEtape: (EtapePremierLancement) -> Unit, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val ecran = stringResource(R.string.premierlancement_titre)
    val etapes = EtapePremierLancement.entries
    val numero = etape.ordinal + 1
    val titre = when (etape) {
        EtapePremierLancement.BIENVENUE -> ecran
        EtapePremierLancement.APPAIRAGE -> stringResource(R.string.premierlancement_etape_appairage)
        EtapePremierLancement.LISEUSE -> stringResource(R.string.premierlancement_etape_ecran)
        EtapePremierLancement.PERIMETRE -> stringResource(R.string.premierlancement_etape_perimetre)
        EtapePremierLancement.NE_PAS_DERANGER -> stringResource(R.string.premierlancement_etape_npd)
        EtapePremierLancement.BATTERIE -> stringResource(R.string.premierlancement_etape_batterie)
        EtapePremierLancement.PEDALE -> stringResource(R.string.premierlancement_etape_pedale)
    }
    fun suivante() {
        if (etape == EtapePremierLancement.PEDALE) navigateur.aller(RoutePremiereSynchro)
        else surEtape(etapes[etape.ordinal + 1])
    }
    val precedente = if (etape.ordinal > 0) ({ surEtape(etapes[etape.ordinal - 1]) }) else null

    EcranAvecBarre(
        titre = titre,
        sousTitre = stringResource(R.string.premierlancement_numero, numero, etapes.size + 1),
        retour = precedente,
        // L'écran garde son identité (« Bienvenue ») d'une étape à l'autre.
        modifier = Modifier.testTag("ecran:$ecran"),
    ) {
        PageCartes(Modifier.testTag("etape:${etape.name.lowercase()}")) {
            when (etape) {
                EtapePremierLancement.BIENVENUE -> Bienvenue(::suivante)
                EtapePremierLancement.APPAIRAGE -> EtapeAppairage(conteneur, ::suivante)
                EtapePremierLancement.LISEUSE -> {
                    ChoixProfilEcran()
                    Boutons(::suivante)
                }
                EtapePremierLancement.PERIMETRE -> {
                    ChoixPerimetre()
                    Boutons(::suivante)
                }
                EtapePremierLancement.NE_PAS_DERANGER -> {
                    EtapeNePasDeranger()
                    Boutons(::suivante, passer = stringResource(R.string.premierlancement_plus_tard))
                }
                EtapePremierLancement.BATTERIE -> {
                    EtapeBatterie()
                    Boutons(::suivante, passer = stringResource(R.string.premierlancement_plus_tard))
                }
                EtapePremierLancement.PEDALE -> {
                    CarteMessage(stringResource(R.string.premierlancement_pedale_question), icone = R.drawable.ic_pedale, texte = stringResource(R.string.premierlancement_pedale_explication)) {
                        BoutonSecondaire(stringResource(R.string.premierlancement_pedale_apprendre), { navigateur.aller(RoutePedale) }, Modifier.padding(top = 6.dp))
                    }
                    Boutons(::suivante, continuer = R.string.premierlancement_vers_synchro)
                }
            }
        }
    }
}

/** Ce que fait l'appli, et ce qui vient : trois lignes. */
@Composable
private fun Bienvenue(suivante: () -> Unit) {
    CartePage {
        Rangee(stringResource(R.string.premierlancement_bienvenue_lire), icone = R.drawable.ic_page, valeur = stringResource(R.string.premierlancement_bienvenue_lire_detail))
        Rangee(stringResource(R.string.premierlancement_bienvenue_relier), icone = R.drawable.ic_lien, valeur = stringResource(R.string.premierlancement_bienvenue_relier_detail))
        Rangee(stringResource(R.string.premierlancement_bienvenue_pedale), icone = R.drawable.ic_pedale, valeur = stringResource(R.string.premierlancement_bienvenue_pedale_detail))
    }
    Boutons(suivante, continuer = R.string.premierlancement_commencer)
}

@Composable
private fun EtapeAppairage(conteneur: Conteneur, suivante: () -> Unit) {
    val orchestrateur = conteneur.declencheursSynchro.orchestrateur
    var forcer by rememberSaveable { mutableStateOf(false) }
    val relie by produceState<Boolean?>(null, forcer) { value = withContext(conteneur.io) { orchestrateur.estAppairee() } }
    when {
        relie == null -> Unit
        relie == true && !forcer -> {
            CarteMessage(stringResource(R.string.premierlancement_deja_relie), icone = R.drawable.accueil_coche)
            BoutonsCartes(Modifier.padding(horizontal = margeCartes).padding(top = ENTRE_GROUPES)) {
                BoutonPrincipal(stringResource(R.string.premierlancement_continuer), suivante)
                BoutonTexte(stringResource(R.string.premierlancement_relier_autrement), { forcer = true })
            }
        }
        else -> ContenuAppairage(
            lien = null,
            surReussite = {
                // Les fiches arrivent tout de suite (sans les PDF) : l'étape « périmètre » pourra
                // estimer la taille de chaque choix.
                conteneur.portee.launch { orchestrateur.synchroniser(telecharger = false) }
                forcer = false
                suivante()
            },
        )
    }
}

@Composable
private fun Boutons(suivante: () -> Unit, passer: String? = null, @StringRes continuer: Int = R.string.premierlancement_continuer) {
    BoutonsCartes(Modifier.padding(horizontal = margeCartes).padding(top = ENTRE_GROUPES)) {
        BoutonPrincipal(stringResource(continuer), suivante)
        if (passer != null) BoutonTexte(passer, suivante)
    }
}
