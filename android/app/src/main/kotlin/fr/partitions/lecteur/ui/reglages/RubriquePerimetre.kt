package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.imports.TextesRecues
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ChoixMenu
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.noyau.modeles.Perimetres
import kotlinx.coroutines.launch

/** Les textes du périmètre (§7.3). */
object TextesPerimetre {
    fun libelle(p: String) = when (p) {
        Perimetres.TOUT -> "Toute la bibliothèque"
        Perimetres.MES_ENSEMBLES -> "Mes formations"
        Perimetres.AUCUN -> "Aucune partition"
        else -> "Mes parties"
    }

    /** Ce que le nom ne dit pas. */
    private fun precision(p: String) = when (p) {
        Perimetres.TOUT -> null
        Perimetres.MES_ENSEMBLES -> "Tous les instruments"
        Perimetres.AUCUN -> "Pour scanner seulement"
        else -> "Ma famille d'instruments, grilles et paroles"
    }

    /** « 128 partitions · 245 Mo ». */
    private fun contenu(e: Estimation) = if (e.fichiers == 0) "Aucune partition" else (if (e.fichiers == 1) "1 partition" else "${e.fichiers} partitions") + " · ${TextesRecues.taille(e.octets)}"

    /** Dans le menu ouvert : ce que le choix garde, et la place qu'il prend. */
    fun detail(p: String, e: Estimation?) = listOfNotNull(precision(p), e?.takeIf { it.fichiers > 0 }?.let { TextesRecues.taille(it.octets) }).joinToString(" · ").ifEmpty { null }

    /** Sous le choix fait : « 128 partitions · 245 Mo, dont 12 Mo à télécharger ». */
    fun estimation(e: Estimation) = contenu(e) + if (e.aTelecharger > 0) ", dont ${TextesRecues.taille(e.aTelecharger)} à télécharger" else ""

    /** La place manque-t-elle ? (il faut garder 500 Mo de marge, §12.4) */
    fun placeInsuffisante(e: Estimation, libre: Long) = e.aTelecharger + MARGE > libre

    const val MARGE = 500L * 1_000_000L
}

/**
 * Le choix des partitions gardées hors ligne sur la tablette (§7.3), avec la place que prend chaque choix. Il part au NAS à la
 * prochaine synchronisation (PATCH /moi), tentée tout de suite ; une partition qui en sort n'est retirée qu'après 7 jours,
 * jamais si elle sert bientôt.
 */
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
    fun ecrire(t: (ReglagesAppareil) -> ReglagesAppareil) {
        portee.launch {
            conteneur.reglages.modifier(t)
            conteneur.declencheursSynchro.demander()
        }
    }
    PageCartes(modifier) {
        if (choisie != null && TextesPerimetre.placeInsuffisante(choisie, libre)) {
            BandeauInfo("La place risque de manquer : gardez moins de partitions.", Modifier.padding(horizontal = margeCartes).padding(bottom = ENTRE_CARTES), ton = TonBandeau.ATTENTION)
        }
        CartePage {
            // Une ligne vide tant que rien n'est compté : la page ne bouge pas quand le nombre arrive.
            BlocCarte("Lisibles sans réseau", aide = choisie?.let(TextesPerimetre::estimation) ?: " ") {
                ChoixMenu(
                    calcul.perimetres.map { p -> Option(p, TextesPerimetre.libelle(p), TextesPerimetre.detail(p, estimations?.get(p)), tag = "perimetre:$p") },
                    r.perimetre, icone = R.drawable.ic_tablette, description = "Partitions gardées",
                ) { p -> ecrire { it.copy(perimetre = p) } }
            }
            if (autres != 0) {
                RangeeInterrupteur(TextesAutresComptes.garder(autres), r.inclureAutreCompte, icone = R.drawable.accueil_formations, actif = r.perimetre == Perimetres.MES_PARTIES) { v -> ecrire { it.copy(inclureAutreCompte = v) } }
            }
            Rangee("Place libre", icone = R.drawable.ic_stockage, valeur = TextesRecues.taille(libre))
        }
    }
}
