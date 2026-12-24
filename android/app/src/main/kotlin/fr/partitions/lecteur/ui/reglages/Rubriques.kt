package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.imports.TextesRecues
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.BoutonDanger
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.valeurRangee
import kotlinx.coroutines.launch

// ---------------------------------------------------------------------------------------------
// Annotations
// ---------------------------------------------------------------------------------------------

@Composable
fun ContenuAnnotations(modifier: Modifier = Modifier) {
    val r by LocalConteneur.current.reglagesActuels.collectAsState()
    val ecrire = ecrireReglages()
    val autres = nombreAutresComptes()
    PageCartes(modifier) {
        CartePage {
            RangeeInterrupteur("Stylet seulement", r.styletSeulement, icone = R.drawable.setlists_modifier, valeur = "Le doigt tourne les pages") { v -> ecrire { it.copy(styletSeulement = v) } }
            // Personne ne partage avec ce compte : la question ne se pose pas.
            if (autres != 0) {
                RangeeInterrupteur(TextesAutresComptes.voir(autres), r.annotationsAutreCompte, icone = R.drawable.accueil_formations, valeur = "En lecture seule") { v -> ecrire { it.copy(annotationsAutreCompte = v) } }
            }
        }
    }
}

// ---------------------------------------------------------------------------------------------
// Tablette
// ---------------------------------------------------------------------------------------------

/** Les textes de la rubrique Tablette (fonctions pures, testées). */
object TextesTablette {
    /** Ce qui occupe la tablette, et sa taille ; rien de ce qui est vide. */
    fun place(p: PlaceTablette): List<Pair<String, String>> = listOf(
        "Partitions" to p.partitions,
        "Partitions reçues" to p.recues,
        "Vignettes" to p.miniatures,
        "Mise à jour de l'appli" to p.miseAJour,
        "Annotations, setlists et fiches" to p.donnees,
    ).filter { it.second > 0 }.map { (quoi, octets) -> quoi to TextesRecues.taille(octets) }

    fun liberation(l: Liberation): String {
        if (l.vide) {
            return if (l.gardeFou) {
                "Rien n'a été retiré : il faudrait retirer plus de la moitié des partitions de la tablette. Vérifiez d'abord « Partitions gardées »."
            } else {
                "Rien à retirer : tout ce qui est sur la tablette sert encore."
            }
        }
        val parties = buildList {
            if (l.partitions > 0) add(if (l.partitions == 1) "1 partition qui n'est plus gardée" else "${l.partitions} partitions qui ne sont plus gardées")
            if (l.recues > 0) add(if (l.recues == 1) "la copie d'1 partition reçue déjà rangée ou supprimée" else "les copies de ${l.recues} partitions reçues déjà rangées ou supprimées")
            if (l.miseAJour > 0) add("l'ancienne mise à jour de l'appli")
        }
        return "${parties.joinToString(", ").replaceFirstChar { it.uppercase() }}. Vos annotations restent."
    }

    fun pertes(p: Pertes): String {
        val lignes = ArrayList<String>()
        lignes += "Partitions, annotations et setlists seront effacées de la tablette ; il faudra la relier à nouveau. Ce qui est sur le NAS n'est pas touché."
        if (p.modifications > 0) lignes += if (p.modifications == 1) "1 modification n'a pas encore été envoyée au NAS : elle sera perdue." else "${p.modifications} modifications n'ont pas encore été envoyées au NAS : elles seront perdues."
        if (p.recuesNonEnvoyees > 0) lignes += if (p.recuesNonEnvoyees == 1) "1 partition reçue n'a pas encore été envoyée au NAS : elle sera perdue." else "${p.recuesNonEnvoyees} partitions reçues n'ont pas encore été envoyées au NAS : elles seront perdues."
        if (p.rejets > 0) lignes += "Des modifications refusées par le NAS attendent encore d'être regardées : elles seront perdues."
        if (!p.aucune) lignes += "Synchronisez d'abord la tablette si vous le pouvez."
        return lignes.joinToString("\n")
    }
}

/** La place prise, « Libérer » et « Effacer ». Ces deux-là disent d'abord ce qui partirait, dans la page même, et attendent un second appui. */
@Composable
fun ContenuTablette(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val placeLibre = LocalPlaceLibre.current
    val gestion = remember(conteneur) { GestionTablette(conteneur, placeLibre) }
    val portee = rememberCoroutineScope()
    var place by remember { mutableStateOf<PlaceTablette?>(null) }
    var apercu by remember { mutableStateOf<Liberation?>(null) }
    var pertes by remember { mutableStateOf<Pertes?>(null) }
    var message by remember { mutableStateOf<Pair<String, TonBandeau>?>(null) }
    var mesure by remember { mutableIntStateOf(0) }
    LaunchedEffect(mesure) { place = gestion.mesurer() }

    PageCartes(modifier) {
        message?.let { (texte, ton) ->
            BandeauInfo(texte, Modifier.padding(horizontal = margeCartes).padding(bottom = ENTRE_CARTES), ton = ton, action = "Fermer", surAction = { message = null })
        }
        CartePage {
            val p = place
            BlocCarte("Place utilisée", aide = p?.let { "${TextesRecues.taille(it.total)} · ${TextesRecues.taille(it.libre)} libres" } ?: " ") {
                // Les noms à gauche, les tailles dans leur colonne à droite.
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { for ((quoi, taille) in p?.let(TextesTablette::place).orEmpty()) LignePlace(quoi, taille) }
            }
            val a = apercu
            if (a == null) {
                Rangee("Libérer de la place", icone = R.drawable.ic_stockage, surClic = { portee.launch { apercu = gestion.apercu() } })
            } else {
                Demande("Libérer de la place", TextesTablette.liberation(a)) {
                    if (!a.vide) {
                        BoutonPrincipal("Libérer ${TextesRecues.taille(a.octets)}", {
                            portee.launch {
                                message = runCatching { gestion.liberer() }.fold(
                                    { "${TextesRecues.taille(it.octets)} libérés." to TonBandeau.SUCCES },
                                    { (it.message ?: "La place n'a pas pu être libérée.") to TonBandeau.ATTENTION },
                                )
                                apercu = null
                                mesure++
                            }
                        })
                    }
                    BoutonSecondaire(if (a.vide) "Fermer" else "Annuler", { apercu = null })
                }
            }
        }
        CartePage(Modifier.padding(top = ENTRE_CARTES)) {
            val p = pertes
            if (p == null) {
                Rangee("Effacer la tablette", icone = R.drawable.ic_corbeille, valeur = "Pour la donner ou la revendre", surClic = { portee.launch { pertes = gestion.pertes() } })
            } else {
                Demande("Effacer la tablette", TextesTablette.pertes(p), grave = !p.aucune) {
                    BoutonDanger("Tout effacer", {
                        portee.launch {
                            runCatching { gestion.effacerTout() }.onSuccess { navigateur.remplacerTout(RoutePremierLancement) }.onFailure {
                                pertes = null
                                message = (it.message ?: "Les données n'ont pas pu être effacées.") to TonBandeau.ATTENTION
                            }
                        }
                    })
                    BoutonSecondaire("Annuler", { pertes = null })
                }
            }
        }
    }
}

/** Ce qui va se passer, puis ses boutons, à la place de la rangée qui l'a demandé. `grave` : quelque chose serait perdu. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Demande(titre: String, texte: String, grave: Boolean = false, boutons: @Composable () -> Unit) {
    BlocCarte(titre) {
        Text(texte, style = MaterialTheme.typography.bodyMedium, color = if (grave) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
        FlowRow(Modifier.padding(top = 14.dp), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) { boutons() }
    }
}

@Composable
private fun LignePlace(quoi: String, taille: String) {
    Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { }, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(quoi, style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        Text(taille, style = valeurRangee.chiffres)
    }
}

// ---------------------------------------------------------------------------------------------
// À propos
// ---------------------------------------------------------------------------------------------

@Composable
fun ContenuAPropos(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    PageCartes(modifier) {
        CartePage {
            Rangee("Partitions", icone = R.drawable.accueil_morceaux, valeur = "Version ${conteneur.versionNom} (${conteneur.versionCode})")
            Rangee("Mise à jour", icone = R.drawable.accueil_recues, surClic = { navigateur.aller(RouteMiseAJour) })
            if (r.appareilNom.isNotBlank()) Rangee("Nom sur le NAS", icone = R.drawable.ic_tablette, valeur = r.appareilNom)
        }
        // Le texte entier de la licence est dans l'APK (assets/licences/).
        CartePage(Modifier.padding(top = ENTRE_CARTES)) {
            BlocCarte("Police", aide = "Instrument Sans, © 2022 The Instrument Sans Project Authors, licence SIL Open Font License 1.1.") { }
        }
    }
}
