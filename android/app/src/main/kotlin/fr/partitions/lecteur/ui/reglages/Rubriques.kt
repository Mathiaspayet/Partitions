package fr.partitions.lecteur.ui.reglages

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.imports.TextesRecues
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteAide
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.lecteur.ui.navigation.RoutePremierLancement
import fr.partitions.lecteur.ui.navigation.RouteReglagesPerimetre
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

// ---------------------------------------------------------------------------------------------
// Annotations
// ---------------------------------------------------------------------------------------------

fun resumeAnnotations(r: ReglagesAppareil, autres: Int? = null) =
    (if (r.styletSeulement) "Stylet seulement" else "Doigt ou stylet") + if (r.annotationsAutreCompte) TextesAutresComptes.resumeAnnotations(autres) else ""

@Composable
fun ContenuAnnotations(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val portee = rememberCoroutineScope()
    val autres = nombreAutresComptes()
    val blocs = listOf(
        Bloc("stylet") {
            Column {
                EnTeteBloc("Écrire sur les partitions")
                LigneInterrupteur(
                    "Stylet seulement",
                    "Le stylet écrit, le doigt tourne les pages et la paume posée sur l'écran est ignorée.",
                    r.styletSeulement,
                ) { v -> portee.launch { conteneur.reglages.modifier { it.copy(styletSeulement = v) } } }
                if (autres != 0) {
                    LigneInterrupteur(
                        TextesAutresComptes.voir(autres),
                        "En lecture seule, dans leur couleur. Vous pouvez les masquer à tout moment dans le lecteur.",
                        r.annotationsAutreCompte,
                    ) { v -> portee.launch { conteneur.reglages.modifier { it.copy(annotationsAutreCompte = v) } } }
                }
            }
        },
    )
    Blocs(blocs, modifier, parPageEink = 1)
}

// ---------------------------------------------------------------------------------------------
// Synchronisation
// ---------------------------------------------------------------------------------------------

private val FORMAT_MOIS = DateTimeFormatter.ofPattern("MMMM", Locale.FRANCE)

/** « Dernière synchronisation le 21 décembre à 17 h 30 » (ou « aujourd'hui à… »). */
fun texteDerniereSynchro(quand: String?, aujourdHui: LocalDate, zone: ZoneId = ZoneId.systemDefault()): String {
    val instant = OutilsJson.lireDate(quand) ?: return "Pas encore de synchronisation réussie."
    val local = instant.atZone(zone)
    val heure = DateTimeFormatter.ofPattern("H 'h' mm", Locale.FRANCE).format(local)
    return when (local.toLocalDate()) {
        aujourdHui -> "Dernière synchronisation aujourd'hui à $heure."
        aujourdHui.minusDays(1) -> "Dernière synchronisation hier à $heure."
        else -> {
            val jour = if (local.dayOfMonth == 1) "1er" else local.dayOfMonth.toString()
            val annee = if (local.year != aujourdHui.year) " ${local.year}" else ""
            "Dernière synchronisation le $jour ${FORMAT_MOIS.format(local)}$annee à $heure."
        }
    }
}

fun texteExemptionBatterie(contexte: Context): Boolean {
    val pm = contexte.getSystemService(Context.POWER_SERVICE) as? PowerManager ?: return false
    return pm.isIgnoringBatteryOptimizations(contexte.packageName)
}

@SuppressLint("BatteryLife")
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContenuSynchronisation(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val r by conteneur.reglagesActuels.collectAsState()
    val portee = rememberCoroutineScope()
    val etat by remember(conteneur) { conteneur.bibliotheque.etatSynchro() }.collectAsState(initial = null)
    val aujourdHui = remember(conteneur) { conteneur.horloges.maintenant().atZone(ZoneId.systemDefault()).toLocalDate() }
    val autres = nombreAutresComptes()
    var exemptee by remember { mutableStateOf(texteExemptionBatterie(contexte)) }
    // Relu au retour des réglages d'Android.
    LifecycleResumeEffect(contexte) {
        exemptee = texteExemptionBatterie(contexte)
        onPauseOrDispose { }
    }
    val e = etat
    val blocs = listOf(
        Bloc("etat") {
            Column {
                EnTeteBloc("État", "La tablette se synchronise seule avec le NAS quand il est allumé et joignable, jamais en mode scène.")
                when {
                    e == null -> Unit
                    e.utilisateur == null -> TexteBloc("La tablette n'est pas encore reliée au NAS.", important = true)
                    e.jetonRefuse -> TexteBloc("Le NAS ne reconnaît plus cette tablette : reliez-la à nouveau. Rien n'a été effacé.", important = true)
                    else -> TexteBloc(texteDerniereSynchro(e.derniereSynchro, aujourdHui))
                }
                FlowRow(Modifier.padding(horizontal = 24.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    BoutonSecondaire("État de la synchronisation", { navigateur.aller(RouteEtatSynchro) })
                    BoutonSecondaire(if (e?.utilisateur == null) "Relier au NAS" else "Relier à nouveau au NAS", { navigateur.aller(RouteAppairage()) })
                }
            }
        },
        Bloc("perimetre") {
            Column {
                EnTeteBloc("Partitions gardées sur la tablette", "Ce que la tablette copie pour être lu sans réseau.")
                TexteBloc(TextesPerimetre.libelle(r.perimetre) + if (r.inclureAutreCompte) TextesAutresComptes.resumePerimetre(autres) else "")
                BoutonSecondaire("Choisir les partitions gardées", { navigateur.aller(RouteReglagesPerimetre) }, Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
            }
        },
        Bloc("mobile") {
            LigneInterrupteur(
                "Télécharger aussi en 4G et 5G",
                "Les partitions et les mises à jour de l'appli arrivent sans attendre le Wi-Fi. " +
                    "Coupé, votre forfait est économisé : hors du Wi-Fi, seules les fiches, les setlists et les annotations arrivent.",
                r.telechargerEnMobile,
            ) { v ->
                portee.launch {
                    conteneur.reglages.modifier { it.copy(telechargerEnMobile = v) }
                    // Ce qui attendait le Wi-Fi vient tout de suite.
                    if (v) conteneur.declencheursSynchro.demander()
                }
            }
        },
        Bloc("batterie") {
            Column {
                EnTeteBloc(
                    "Synchronisation en arrière-plan",
                    "Android peut mettre l'appli en veille pour économiser la batterie ; la synchronisation attend alors que vous ouvriez l'appli.",
                )
                if (exemptee) {
                    TexteBloc("L'appli peut se synchroniser en arrière-plan.")
                } else {
                    TexteBloc("Android peut retarder la synchronisation en arrière-plan.")
                    BoutonSecondaire(
                        "Autoriser en arrière-plan",
                        {
                            if (conteneur.gardien.peutInterrompre()) {
                                runCatching {
                                    contexte.startActivity(
                                        Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${contexte.packageName}")),
                                    )
                                }
                            }
                        },
                        Modifier.padding(horizontal = 24.dp, vertical = 8.dp),
                    )
                }
            }
        },
    )
    Blocs(blocs, modifier, parPageEink = 2)
}

// ---------------------------------------------------------------------------------------------
// Tablette
// ---------------------------------------------------------------------------------------------

/** Les textes de la rubrique Tablette (fonctions pures, testées). */
object TextesTablette {
    fun place(p: PlaceTablette): List<String> = listOf(
        "Partitions de la bibliothèque : ${TextesRecues.taille(p.partitions)}",
        "Partitions reçues : ${TextesRecues.taille(p.recues)}",
        "Vignettes : ${TextesRecues.taille(p.miniatures)}",
        "Mise à jour de l'appli : ${TextesRecues.taille(p.miseAJour)}",
        "Données (annotations, setlists, fiches) : ${TextesRecues.taille(p.donnees)}",
    )

    fun liberation(l: Liberation): String {
        if (l.vide) {
            return if (l.gardeFou) {
                "Rien n'a été retiré : il faudrait retirer plus de la moitié des partitions de la tablette. Vérifiez les partitions gardées (Synchronisation)."
            } else {
                "Rien à retirer : tout ce qui est sur la tablette sert encore."
            }
        }
        val parties = buildList {
            if (l.partitions > 0) add(if (l.partitions == 1) "1 partition qui n'est plus gardée" else "${l.partitions} partitions qui ne sont plus gardées")
            if (l.recues > 0) add(if (l.recues == 1) "la copie d'1 partition reçue déjà rangée ou supprimée" else "les copies de ${l.recues} partitions reçues déjà rangées ou supprimées")
            if (l.miseAJour > 0) add("l'ancienne mise à jour de l'appli")
        }
        return "${TextesRecues.taille(l.octets)} à libérer : ${parties.joinToString(", ")}. Vos annotations restent ; une partition retirée revient à la synchronisation si vous en avez de nouveau besoin."
    }

    fun pertes(p: Pertes): String {
        val lignes = ArrayList<String>()
        lignes += "Toutes les partitions, annotations et setlists de la tablette seront effacées, et il faudra la relier à nouveau au NAS. Les réglages de cet appareil (écran, pédale, zones tactiles) sont gardés. Ce qui est déjà sur le NAS n'est pas touché."
        if (p.modifications > 0) lignes += if (p.modifications == 1) "1 modification n'a pas encore été envoyée au NAS : elle sera perdue." else "${p.modifications} modifications n'ont pas encore été envoyées au NAS : elles seront perdues."
        if (p.recuesNonEnvoyees > 0) lignes += if (p.recuesNonEnvoyees == 1) "1 partition reçue n'a pas encore été envoyée au NAS : elle sera perdue." else "${p.recuesNonEnvoyees} partitions reçues n'ont pas encore été envoyées au NAS : elles seront perdues."
        if (p.rejets > 0) lignes += "Des modifications refusées par le NAS attendent encore d'être regardées : elles seront perdues."
        if (!p.aucune) lignes += "Synchronisez d'abord la tablette si vous le pouvez."
        return lignes.joinToString("\n")
    }
}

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

    val blocs = listOf(
        Bloc("place") {
            Column {
                EnTeteBloc("Place utilisée")
                val p = place
                if (p == null) {
                    TexteBloc("Calcul en cours…")
                } else {
                    TexteBloc("L'appli occupe ${TextesRecues.taille(p.total)} ; il reste ${TextesRecues.taille(p.libre)} de libre sur la tablette.")
                    for (ligne in TextesTablette.place(p)) {
                        Text(ligne, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 36.dp, vertical = 1.dp))
                    }
                }
            }
        },
        Bloc("liberer") {
            Column {
                EnTeteBloc(
                    "Libérer de la place",
                    "Retire les partitions qui ne sont plus gardées sur la tablette (jamais celles d'une setlist à venir, d'un favori ou ouvertes ces 30 derniers jours) et les copies devenues inutiles.",
                )
                message?.let { (texte, ton) -> BandeauInfo(texte, Modifier.padding(horizontal = 24.dp, vertical = 4.dp), ton = ton, action = "Fermer", surAction = { message = null }) }
                val a = apercu
                if (a == null) {
                    BoutonSecondaire("Libérer de la place…", { portee.launch { apercu = gestion.apercu() } }, Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
                } else {
                    TexteBloc(TextesTablette.liberation(a))
                    FlowRow(Modifier.padding(horizontal = 24.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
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
        },
        Bloc("effacer") {
            Column {
                EnTeteBloc("Effacer les données de la tablette", "Pour donner ou revendre la tablette. Ce qui est sur le NAS n'est pas touché.")
                val p = pertes
                if (p == null) {
                    BoutonSecondaire("Effacer les données…", { portee.launch { pertes = gestion.pertes() } }, Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
                } else {
                    Text(
                        TextesTablette.pertes(p),
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (p.aucune) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.error,
                        modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp).widthIn(max = 720.dp),
                    )
                    FlowRow(Modifier.padding(horizontal = 24.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        BoutonPrincipal("Tout effacer", {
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
        },
    )
    Blocs(blocs, modifier, parPageEink = 2)
}

// ---------------------------------------------------------------------------------------------
// À propos
// ---------------------------------------------------------------------------------------------

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContenuAPropos(navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val blocs = listOf(
        Bloc("version") {
            Column {
                EnTeteBloc("Partitions")
                TexteBloc("Version ${conteneur.versionNom} (${conteneur.versionCode})")
                if (r.appareilNom.isNotBlank()) TexteBloc("Nom de la tablette sur le NAS : ${r.appareilNom}")
                TexteBloc("Les mises à jour arrivent du NAS, à la synchronisation ; elles ne s'installent jamais en mode scène.")
                FlowRow(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    BoutonSecondaire("Aide", { navigateur.aller(RouteAide) })
                    BoutonSecondaire("Mise à jour de l'appli", { navigateur.aller(RouteMiseAJour) })
                }
            }
        },
    )
    Blocs(blocs, modifier, parPageEink = 1)
}
