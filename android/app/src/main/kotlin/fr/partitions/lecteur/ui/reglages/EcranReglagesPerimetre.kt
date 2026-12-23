package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.aide.BoutonAide
import fr.partitions.lecteur.imports.TextesRecues
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.noyau.modeles.Perimetres
import kotlinx.coroutines.launch

/** Les textes du périmètre (§7.3). */
object TextesPerimetre {
    fun libelle(p: String) = when (p) {
        Perimetres.TOUT -> "Toute la bibliothèque"
        Perimetres.MES_ENSEMBLES -> "Toutes les parties de mes formations"
        Perimetres.AUCUN -> "Aucune partition"
        else -> "Mes parties"
    }

    fun explication(p: String) = when (p) {
        Perimetres.TOUT -> "Toutes les partitions que mon compte peut voir, de toutes les formations."
        Perimetres.MES_ENSEMBLES -> "Toutes les parties (tous les instruments) des morceaux de mes formations, de mes setlists et de mes favoris."
        Perimetres.AUCUN -> "Rien n'est copié : pour une tablette ou un téléphone qui sert seulement à scanner."
        else -> "Pour les morceaux de mes formations, de mes setlists et de mes favoris : mes parties, toutes celles de ma famille d'instruments (tous les saxophones, par exemple), les grilles et les paroles. Le choix conseillé."
    }

    /** « 128 partitions · 245 Mo (dont 12 Mo à télécharger) ». */
    fun estimation(e: Estimation): String {
        val nombre = if (e.fichiers == 1) "1 partition" else "${e.fichiers} partitions"
        val reste = if (e.aTelecharger > 0) " (dont ${TextesRecues.taille(e.aTelecharger)} à télécharger)" else ", déjà sur la tablette"
        return if (e.fichiers == 0) "Aucune partition" else "$nombre · ${TextesRecues.taille(e.octets)}$reste"
    }

    /** La place manque-t-elle ? (il faut garder 500 Mo de marge, §12.4) */
    fun placeInsuffisante(e: Estimation, libre: Long) = e.aTelecharger + MARGE > libre

    const val MARGE = 500L * 1_000_000L
}

/**
 * Le choix des partitions gardées hors ligne sur la tablette (§7.3), avec l'estimation de taille de
 * chaque choix et la place libre. Le choix part au NAS à la prochaine synchronisation (PATCH /moi) ;
 * une partition qui sort du choix n'est retirée qu'après 7 jours, jamais si elle sert bientôt.
 */
@Composable
fun EcranReglagesPerimetre(navigateur: Navigateur) {
    val titre = stringResource(R.string.reglages_titre_perimetre)
    EcranAvecBarre(
        titre = titre,
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:$titre"),
        actions = { BoutonAide(navigateur, "tablettes") },
    ) { ContenuPerimetre() }
}

@Composable
fun ContenuPerimetre(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val portee = rememberCoroutineScope()
    val calcul = remember(conteneur) { EstimationPerimetre(conteneur) }
    val estimations by produceState<Map<String, Estimation>?>(null, r.inclureAutreCompte) { value = calcul.calculer(r.inclureAutreCompte) }
    val autres = nombreAutresComptes()
    val placeLibre = LocalPlaceLibre.current
    val libre = remember(conteneur) { placeLibre(conteneur.dossiers.racine) }
    val choisie = estimations?.get(r.perimetre)

    val blocs = listOf(
        Bloc("choix") {
            Column {
                EnTeteBloc(
                    "Partitions copiées sur la tablette",
                    "Elles se lisent sans réseau. S'y ajoutent toujours les partitions reçues sur la tablette et celles ouvertes ces 30 derniers jours.",
                )
                ChoixUnique(
                    calcul.perimetres.map { p ->
                        val e = estimations?.get(p)
                        Option(p, TextesPerimetre.libelle(p), TextesPerimetre.explication(p) + (e?.let { "\n" + TextesPerimetre.estimation(it) } ?: ""))
                    },
                    r.perimetre,
                ) { p ->
                    // Le NAS l'apprend à la prochaine synchro (PATCH /moi), tentée tout de suite.
                    portee.launch {
                        conteneur.reglages.modifier { it.copy(perimetre = p) }
                        conteneur.declencheursSynchro.demander()
                    }
                }
            }
        },
        Bloc("autre") {
            Column {
                if (autres != 0) {
                    LigneInterrupteur(
                        TextesAutresComptes.garder(autres),
                        TextesAutresComptes.garderDetail(autres),
                        r.inclureAutreCompte,
                        actif = r.perimetre == Perimetres.MES_PARTIES,
                    ) { v ->
                        portee.launch {
                            conteneur.reglages.modifier { it.copy(inclureAutreCompte = v) }
                            conteneur.declencheursSynchro.demander()
                        }
                    }
                }
                TexteBloc("Il reste ${TextesRecues.taille(libre)} de libre sur la tablette.")
                if (choisie != null && TextesPerimetre.placeInsuffisante(choisie, libre)) {
                    TexteBloc(
                        "La place risque de manquer : la tablette garde toujours 500 Mo de libre. Choisissez moins de partitions, ou libérez de la place (Réglages, Tablette).",
                        important = true,
                    )
                }
                TexteBloc("Une partition qui n'est plus gardée reste encore 7 jours sur la tablette, et n'est jamais retirée si elle sert dans une setlist à venir.")
            }
        },
    )
    Blocs(blocs, modifier, parPageEink = 2)
}
