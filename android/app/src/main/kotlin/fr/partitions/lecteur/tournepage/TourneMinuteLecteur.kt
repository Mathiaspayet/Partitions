package fr.partitions.lecteur.tournepage

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.modeles.Minutage
import fr.partitions.noyau.navigation.ContextePartie
import fr.partitions.noyau.navigation.EtatLecture
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.navigation.Navigation
import fr.partitions.noyau.regles.Identifiants
import fr.partitions.noyau.tournepage.TourneMinute
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlin.math.ceil
import kotlin.math.max

/*
 * Tourne-page minuté (T5, §12.7). Deux temps :
 * 1. le FILAGE, lancé explicitement en répétition depuis la première page et joué sans arrêt jusqu'au
 *    bout : chaque écran affiché est noté avec son heure ; à la fin, le noyau
 *    ([TourneMinute.apprendre]) en tire une durée par position, enregistrée dans `Lecture.minutage`
 *    par `conteneur.ecritures` (la synchro l'enverra au NAS) ;
 * 2. la LECTURE MINUTÉE : l'appli tourne seule au même rythme (vitesse réglable), avec une barre
 *    discrète ; la pédale et le toucher restent prioritaires et relancent le délai.
 */

/** Les deux positions extrêmes d'un écran (la première et la dernière affichées). */
data class EcranAffiche(val premiere: Int, val derniere: Int)

/** L'écran que la navigation du noyau montre pour cet état. */
fun ecranAffiche(contexte: ContextePartie, etat: EtatLecture): EcranAffiche {
    val positions = Navigation.ecran(contexte, etat).map { it.position }
    return EcranAffiche(positions.min(), positions.max())
}

/**
 * Un filage en cours. On le nourrit avec l'heure (ms, horloge monotone) de chaque écran affiché ; à la
 * fin, [terminer] rend le minutage ou lève `TourneMinute.ErreurMinutage` (message prêt à afficher).
 */
class Filage(val positions: List<Int>) {
    private val evenements = ArrayList<TourneMinute.Evenement>()
    private var dernier: EcranAffiche? = null

    val commence: Boolean get() = evenements.isNotEmpty()

    fun commencer(t: Long, ecran: EcranAffiche) {
        evenements.add(TourneMinute.Evenement(t, "debut", ecran.premiere, ecran.derniere))
        dernier = ecran
    }

    /** Un nouvel écran (rien si c'est le même qu'avant : une pression au bout, par exemple). */
    fun ecran(t: Long, ecran: EcranAffiche) {
        if (!commence || ecran == dernier) return
        evenements.add(TourneMinute.Evenement(t, "ecran", ecran.premiere, ecran.derniere))
        dernier = ecran
    }

    /** Fin du filage : le minutage appris, ou une erreur expliquée. */
    fun terminer(t: Long): Minutage = TourneMinute.apprendre(positions, evenements + TourneMinute.Evenement(t, "fin"))

    /** Filage interrompu (sortie du lecteur, mise en veille…) : toujours refusé. */
    fun interrompre(t: Long): TourneMinute.ErreurMinutage = try {
        TourneMinute.apprendre(positions, evenements + TourneMinute.Evenement(t, "interruption"))
        TourneMinute.ErreurMinutage("interrompu", "Le filage a été interrompu : recommencez-le sans arrêt.")
    } catch (e: TourneMinute.ErreurMinutage) {
        e
    }
}

/** Où en est la lecture minutée. */
enum class EtatMinute {
    /** Prête : elle démarre au premier tourne-page à la main (pédale, toucher) ou avec « Démarrer ». */
    ARMEE,
    EN_MARCHE,
    EN_PAUSE,
}

/**
 * La lecture minutée, sans coroutine ni écran (testée avec une horloge simulée). `debutEcran` :
 * l'arrivée sur l'écran ou la dernière pression à la main (qui relance toujours le délai) ; `delai` :
 * celui du noyau ([TourneMinute.delai]) pour l'écran affiché, null s'il n'y en a pas.
 */
data class DeroulementMinute(
    val etat: EtatMinute = EtatMinute.ARMEE,
    val debutEcran: Long = 0,
    val delai: Double? = null,
) {
    fun ecran(t: Long, delai: Double?) = copy(debutEcran = t, delai = delai)

    /** Pédale ou toucher : passe avant le minutage et le relance d'ici (démarre une lecture armée). */
    fun pression(t: Long) = copy(debutEcran = t, etat = if (etat == EtatMinute.ARMEE) EtatMinute.EN_MARCHE else etat)

    fun demarrer(t: Long) = copy(etat = EtatMinute.EN_MARCHE, debutEcran = t)

    fun pause() = copy(etat = EtatMinute.EN_PAUSE)

    /** Heure de la prochaine page automatique, ou null. */
    fun echeance(): Long? = if (etat == EtatMinute.EN_MARCHE && delai != null) debutEcran + ceil(delai).toLong() else null

    /** Remplissage de la barre à l'heure t (0 à 1 ; 10 crans en e-ink), ou null. */
    fun barre(t: Long, eink: Boolean): Double? =
        if (etat == EtatMinute.ARMEE) null else TourneMinute.barre((t - debutEcran).toDouble(), delai, if (eink) "eink" else "classique")
}

/** Le minutage enregistré pour la personne de la tablette et cette partie (null : aucun). */
@OptIn(ExperimentalCoroutinesApi::class)
fun fluxMinutage(conteneur: Conteneur, partie: String): Flow<Minutage?> = conteneur.bibliotheque.moi().flatMapLatest { moi ->
    if (moi == null) {
        flowOf(null)
    } else {
        conteneur.base.lectures().fluxParUuid(Identifiants.lecture(moi, partie)).map { ligne ->
            ligne?.takeIf { !it.sync.supprime }?.let {
                runCatching { TourneMinute.lire(Json.parseToJsonElement(it.sync.donnees).jsonObject["minutage"]) }.getOrNull()
            }
        }
    }
}.distinctUntilChanged()

/**
 * Le tourne-page minuté dans le lecteur : le lecteur le place par-dessus la page (en bas) et lui
 * donne la partie affichée, son contexte de navigation et l'état de lecture ACTUEL.
 *
 * - option T5 coupée : rien ;
 * - en répétition : bouton « Filage » (depuis la première page), puis bandeau du filage en cours ;
 *   le filage se termine en quittant la dernière page (« page suivante », fin du morceau dans une
 *   setlist, ou « Terminer le filage ») ; partout ailleurs il est refusé ;
 * - avec un minutage valable (même ordre de lecture) et hors défilement : « Démarrer le minuté »,
 *   puis la barre discrète ; les pages tournent seules (source MINUTAGE sur le bus).
 *
 * `fractionCoupure` : en demi-page, la part de la page au-dessus de sa coupure
 * ([TourneMinute.fractionCoupure]) ; `horloge` : ms monotones (simulée dans les tests).
 */
@Composable
fun TourneMinuteLecteur(
    partie: String,
    contexte: ContextePartie,
    etat: EtatLecture,
    modifier: Modifier = Modifier,
    fractionCoupure: Double = 0.5,
    horloge: () -> Long = { SystemClock.uptimeMillis() },
) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    if (!reglages.tourneMinute) return
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    val eink = estEink
    val minutage by remember(conteneur, partie) { fluxMinutage(conteneur, partie) }.collectAsStateWithLifecycle(null)
    val vitesse = reglages.vitesseMinutePourcent.toDouble()

    var filage by remember(partie) { mutableStateOf<Filage?>(null) }
    var message by remember(partie) { mutableStateOf<String?>(null) }
    var deroule by remember(partie) { mutableStateOf(DeroulementMinute()) }
    val etatActuel by rememberUpdatedState(etat)
    val contexteActuel by rememberUpdatedState(contexte)
    val horlogeActuelle by rememberUpdatedState(horloge)

    val valable = TourneMinute.valide(minutage, contexte.positions) && contexte.mode.type != ModePage.DEFILEMENT
    val delai = if (valable && filage == null) TourneMinute.delai(minutage, contexte, etat, vitesse, fractionCoupure) else null

    // Fin d'un filage : enregistré s'il est complet, refusé sinon (le message dit quoi faire).
    fun finirFilage(f: Filage, t: Long, auBout: Boolean, position: Int, dansLEcran: Boolean) {
        filage = null
        val resultat: Result<Minutage> = if (auBout) runCatching { f.terminer(t) } else Result.failure(f.interrompre(t))
        resultat.onSuccess { m ->
            conteneur.portee.launch {
                try {
                    conteneur.ecritures.enregistrerLecture(partie, position, m)
                    val texte = "Filage enregistré : la partition tournera seule à ce rythme."
                    if (dansLEcran) message = texte else conteneur.gardien.signaler(Signalement(texte))
                } catch (e: Exception) {
                    conteneur.journal("erreur", "Filage non enregistré : ${e.message}")
                    conteneur.gardien.signaler(Signalement("Le filage n'a pas pu être enregistré sur la tablette. Recommencez-le.", grave = true))
                }
            }
        }.onFailure { e ->
            val texte = e.message ?: "Le filage n'a pas pu être appris : recommencez-le."
            conteneur.journal("info", "Filage refusé : $texte")
            if (dansLEcran) message = texte else conteneur.gardien.signaler(Signalement(texte))
        }
    }

    // Chaque nouvel écran : le filage le note, la lecture minutée relance son délai.
    LaunchedEffect(partie, etat, contexte, delai) {
        val t = horlogeActuelle()
        filage?.ecran(t, ecranAffiche(contexte, etat))
        deroule = deroule.ecran(t, delai)
    }

    // Les commandes venues d'ailleurs (pédale, toucher, geste) passent avant le minutage.
    LaunchedEffect(conteneur, partie) {
        conteneur.bus.commandes.collect { commande ->
            if (commande.source == SourceCommande.MINUTAGE) return@collect
            val t = horlogeActuelle()
            val f = filage
            if (f != null && commande.action == ActionLecture.SUIVANTE && Navigation.auBout(contexteActuel, etatActuel)) {
                finirFilage(f, t, auBout = true, position = etatActuel.position, dansLEcran = true)
            }
            deroule = deroule.pression(t)
        }
    }

    // La page suivante, à l'heure.
    LaunchedEffect(deroule) {
        val echeance = deroule.echeance() ?: return@LaunchedEffect
        delay(max(0L, echeance - horlogeActuelle()))
        if (!conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.MINUTAGE))) {
            deroule = deroule.pause()
        }
    }

    // Un filage ne survit ni à la scène, ni à la mise en veille, ni à la sortie du lecteur. En scène,
    // aucun message sur la partition (L7) : la raison passe par le gardien, qui la note au journal.
    LaunchedEffect(enScene) {
        if (!enScene) return@LaunchedEffect
        message = null
        val f = filage
        if (f != null) finirFilage(f, horlogeActuelle(), auBout = false, position = etatActuel.position, dansLEcran = false)
    }
    val cycle = LocalLifecycleOwner.current
    DisposableEffect(cycle, partie) {
        val observateur = LifecycleEventObserver { _, evenement ->
            val f = filage
            if (evenement == Lifecycle.Event.ON_STOP && f != null) {
                finirFilage(f, horlogeActuelle(), auBout = false, position = etatActuel.position, dansLEcran = true)
            }
        }
        cycle.lifecycle.addObserver(observateur)
        onDispose {
            cycle.lifecycle.removeObserver(observateur)
            val f = filage
            if (f != null) {
                val auBout = Navigation.auBout(contexteActuel, etatActuel)
                finirFilage(f, horlogeActuelle(), auBout = auBout, position = etatActuel.position, dansLEcran = false)
            }
        }
    }

    // Un message reste quelques secondes, puis s'efface.
    LaunchedEffect(message) {
        if (message != null) {
            delay(8_000)
            message = null
        }
    }

    Column(modifier.fillMaxWidth().testTag("tourne-minute"), horizontalAlignment = Alignment.End) {
        val f = filage
        val auBout = Navigation.auBout(contexte, etat)
        if (!enScene) message?.let { MessageMinute(it) }
        when {
            f != null -> BandeauFilage(
                auBout = auBout,
                surTerminer = { finirFilage(f, horloge(), auBout = Navigation.auBout(contexte, etat), position = etat.position, dansLEcran = true) },
                surAnnuler = {
                    filage = null
                    message = "Filage annulé : rien n'a été enregistré."
                },
            )
            else -> Row(
                Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (delai != null || deroule.etat != EtatMinute.ARMEE) {
                    BoutonDiscret(
                        texte = when (deroule.etat) {
                            EtatMinute.EN_MARCHE -> stringResource(R.string.tournepage_minute_pause)
                            else -> stringResource(R.string.tournepage_minute_demarrer)
                        },
                        tag = "minute-marche",
                    ) {
                        deroule = if (deroule.etat == EtatMinute.EN_MARCHE) deroule.pause() else deroule.demarrer(horloge())
                    }
                }
                // Le filage se lance en répétition, depuis le premier écran seulement (§12.7).
                if (!enScene && ecranAffiche(contexte, etat).premiere == 0) {
                    BoutonDiscret(texte = stringResource(R.string.tournepage_filage_lancer), tag = "filage-lancer") {
                        val nouveau = Filage(contexte.positions)
                        nouveau.commencer(horloge(), ecranAffiche(contexte, etat))
                        message = null
                        deroule = deroule.pause()
                        filage = nouveau
                    }
                }
            }
        }
        if (f == null && delai != null) BarreMinute(deroule, horloge)
    }
}

/** La barre de progression discrète, en bas : continue sur tablette, 10 crans sur liseuse. */
@Composable
private fun BarreMinute(deroule: DeroulementMinute, horloge: () -> Long) {
    val eink = estEink
    var maintenant by remember { mutableLongStateOf(horloge()) }
    LaunchedEffect(deroule, eink) {
        while (true) {
            maintenant = horloge()
            val delai = deroule.delai ?: break
            if (deroule.etat != EtatMinute.EN_MARCHE) break
            val ecoule = maintenant - deroule.debutEcran
            // En e-ink, on ne redessine qu'au cran suivant (10 rafraîchissements par écran au plus).
            val attente = if (eink) {
                val cran = delai / 10
                (ceil((ecoule + 1) / cran) * cran - ecoule).toLong().coerceAtLeast(50)
            } else {
                100L
            }
            delay(attente)
        }
    }
    val remplissage = (deroule.barre(maintenant, eink) ?: 0.0).toFloat()
    val nuancier = LocalNuancier.current
    Box(
        Modifier
            .fillMaxWidth()
            .height(if (eink) 8.dp else 4.dp)
            .testTag("barre-minute")
            .background(nuancier.ligne)
            .then(if (eink) Modifier.border(nuancier.bordure / 2, MaterialTheme.colorScheme.outline) else Modifier),
    ) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(remplissage).background(if (eink) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.primary))
    }
}

@Composable
private fun BandeauFilage(auBout: Boolean, surTerminer: () -> Unit, surAnnuler: () -> Unit) {
    Surface(
        color = MaterialTheme.colorScheme.surface.copy(alpha = if (estEink) 1f else 0.95f),
        shape = MaterialTheme.shapes.medium,
        border = androidx.compose.foundation.BorderStroke(LocalNuancier.current.bordure, MaterialTheme.colorScheme.outline),
        modifier = Modifier.padding(12.dp).widthIn(max = 560.dp).testTag("bandeau-filage"),
    ) {
        Column(Modifier.padding(start = 16.dp, end = 8.dp, top = 10.dp, bottom = 4.dp)) {
            Text(stringResource(R.string.tournepage_filage_en_cours), style = MaterialTheme.typography.titleMedium)
            Text(
                stringResource(if (auBout) R.string.tournepage_filage_fin else R.string.tournepage_filage_explication),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(Modifier.align(Alignment.End), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = surAnnuler, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.tournepage_filage_annuler)) }
                if (auBout) {
                    TextButton(onClick = surTerminer, modifier = Modifier.heightIn(min = 48.dp).testTag("filage-terminer")) {
                        Text(stringResource(R.string.tournepage_filage_terminer))
                    }
                }
            }
        }
    }
}

@Composable
private fun MessageMinute(texte: String) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        shape = MaterialTheme.shapes.small,
        border = androidx.compose.foundation.BorderStroke(LocalNuancier.current.bordure, LocalNuancier.current.ligne),
        modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp).widthIn(max = 560.dp).testTag("message-minute"),
    ) {
        Text(texte, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp))
    }
}

/** Un petit bouton discret posé sur la partition (fond papier légèrement transparent). */
@Composable
internal fun BoutonDiscret(texte: String, tag: String, actif: Boolean = true, surClic: () -> Unit) {
    val nuancier = LocalNuancier.current
    TextButton(
        onClick = surClic,
        enabled = actif,
        modifier = Modifier
            .heightIn(min = 40.dp)
            .testTag(tag)
            .background(MaterialTheme.colorScheme.surface.copy(alpha = if (estEink) 1f else 0.9f), MaterialTheme.shapes.small)
            .border(nuancier.bordure, nuancier.ligne, MaterialTheme.shapes.small),
    ) { Text(texte, style = MaterialTheme.typography.labelLarge) }
}
