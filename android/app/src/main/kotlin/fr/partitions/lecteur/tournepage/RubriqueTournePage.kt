package fr.partitions.lecteur.tournepage

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ChoixSegments
import fr.partitions.lecteur.ui.composants.ENTRE_CARTES
import fr.partitions.lecteur.ui.composants.ListePaginee
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.composants.ReglageNombre
import fr.partitions.lecteur.ui.composants.TitreGroupe
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.launch

/**
 * La rubrique « Tourne-page » (T1 à T5) : la pédale et ses touches, le toucher, puis les autres gestes. Une page chacun sur
 * liseuse. Ouverte depuis « Plus », et par RoutePedale au premier appui sur une pédale ou au premier lancement.
 */
@Composable
fun ContenuTournePage(modifier: Modifier = Modifier) {
    // L'assistant pas à pas prend la place de la rubrique, sans changer d'écran.
    var assistant by rememberSaveable { mutableStateOf(false) }
    if (assistant) {
        PageCartes(modifier) { CartePage { BlocCarte { AssistantPedale(surTermine = { assistant = false }) } } }
        return
    }
    val parties = listOf<@Composable () -> Unit>({ CartesPedale(surPasAPas = { assistant = true }) }, { CarteToucher() }, { CarteAutresGestes() })
    if (estEink) {
        ListePaginee(parties, modifier, parPage = 1, separateurs = false, remplissage = PaddingValues(top = 4.dp)) { partie -> Column(defilementVertical()) { partie() } }
    } else {
        PageCartes(modifier) { for (partie in parties) partie() }
    }
}

/** Écrit un réglage de l'appareil (DataStore), sans bloquer l'écran. */
@Composable
private fun rememberEcriture(): ((ReglagesAppareil) -> ReglagesAppareil) -> Unit {
    val conteneur = LocalConteneur.current
    // Portée de l'appli : un réglage touché juste avant de quitter l'écran est quand même écrit.
    return remember(conteneur) { { transformation -> conteneur.portee.launch { conteneur.reglages.modifier(transformation) } } }
}

/** La pédale : son état, l'assistant [AssistantPedale], la touche de chaque action, le délai anti-rebond et l'essai. */
@Composable
private fun CartesPedale(surPasAPas: () -> Unit) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val recepteur = recepteurPedale()
    val apprentissage by (recepteur?.apprentissageEnCours ?: AUCUN_APPRENTISSAGE).collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    val pedale = reglages.pedale
    val deconnectee = pedaleDeconnectee()

    // L'apprentissage d'une seule action s'arrête dès que la touche est retenue, ou en quittant l'écran.
    LaunchedEffect(apprentissage?.apprise) {
        if (apprentissage?.apprise != null) recepteur?.arreterApprentissage()
    }
    DisposableEffect(recepteur) { onDispose { recepteur?.arreterApprentissage() } }

    CartePage {
        Rangee(
            stringResource(R.string.tournepage_pedale_titre), Modifier.testTag("etat-pedale"), icone = R.drawable.ic_pedale, attention = deconnectee,
            valeur = stringResource(
                when {
                    pedale.appareil == null -> R.string.tournepage_pedale_etat_aucune
                    deconnectee -> R.string.tournepage_pedale_etat_deconnectee
                    else -> R.string.tournepage_pedale_etat_connectee
                },
            ),
        )
        Rangee(stringResource(R.string.tournepage_pedale_pas_a_pas), icone = R.drawable.ic_livre, surClic = surPasAPas)
    }
    TitreGroupe(stringResource(R.string.tournepage_pedale_touches))
    CartePage {
        for (action in ActionPedale.entries) {
            val codes = pedale.affectations.filterValues { it == action }.keys.sorted()
            val attendue = apprentissage?.takeIf { it.apprise == null && it.action == action } != null
            RangeeTouche(action, codes, attendue, recepteur) { ecrire { r -> r.copy(pedale = codes.fold(r.pedale) { p, code -> p.oublier(code) }) } }
        }
    }
    CartePage(Modifier.padding(top = ENTRE_CARTES)) {
        ReglageNombre(
            titre = stringResource(R.string.tournepage_anti_rebond),
            valeur = pedale.antiRebondMs.toInt(),
            min = 100,
            max = 800,
            pas = 50,
            format = { conteneur.contexte.getString(R.string.tournepage_millisecondes, it) },
            surChange = { v -> ecrire { r -> r.copy(pedale = r.pedale.copy(antiRebondMs = v.toLong())) } },
            detail = stringResource(R.string.tournepage_anti_rebond_explication),
            tag = "anti-rebond",
        )
        Rangee(stringResource(R.string.tournepage_essai_titre), Modifier.testTag("essai-pedale"), valeur = texteEssai())
    }
}

/** Une action de la pédale et la touche qui la fait : on l'apprend, et la croix l'oublie. */
@Composable
private fun RangeeTouche(action: ActionPedale, codes: List<Int>, attendue: Boolean, recepteur: RecepteurPedale?, surOublier: () -> Unit) {
    Rangee(
        action.libelle, Modifier.testTag("action:${action.name}"), attention = attendue,
        valeur = when {
            attendue -> stringResource(R.string.tournepage_pedale_attente_action)
            codes.isEmpty() -> stringResource(R.string.tournepage_pedale_aucune_touche)
            else -> codes.joinToString(", ") { NomsTouches.nom(it) }
        },
        // Le texte du bouton finit à l'aplomb des interrupteurs, sa zone tactile le dépasse.
        fin = {
            Row(Modifier.offset(x = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                if (attendue) {
                    BoutonTexte(stringResource(R.string.tournepage_assistant_annuler), { recepteur?.arreterApprentissage() })
                } else {
                    if (codes.isNotEmpty()) {
                        IconButton(surOublier) {
                            Icon(painterResource(R.drawable.setlists_retirer), contentDescription = stringResource(R.string.tournepage_pedale_oublier, action.libelle), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    BoutonTexte(stringResource(R.string.tournepage_pedale_apprendre), { recepteur?.commencerApprentissage(action) }, actif = recepteur != null)
                }
            }
        },
    )
}

/** Le toucher (T1) : les bords de la page, leur sens et leur taille, le balayage. */
@Composable
private fun CarteToucher() {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val sens = sensZones(conteneur)
    val ecrire = rememberEcriture()
    val zones = reglages.zones
    TitreGroupe(stringResource(R.string.tournepage_zones_titre))
    CartePage {
        RangeeInterrupteur(stringResource(R.string.tournepage_zones_actives), zones.actives, Modifier.testTag("zones-actives"), icone = R.drawable.ic_toucher) { v ->
            ecrire { r -> r.copy(zones = r.zones.copy(actives = v)) }
        }
        BlocCarte {
            ChoixSegments(SensZones.entries.map { Option(it, it.libelle, tag = "sens:${it.name}") }, sens, actif = zones.actives) { s ->
                conteneur.portee.launch { conteneur.reglages.ecrireModule(ZonesTourneePage.CLE_SENS, s.name) }
            }
            ApercuZones(zones.largeurPourcent, sens, zones.actives, Modifier.align(Alignment.CenterHorizontally).padding(top = 16.dp).width(if (sens == SensZones.HORIZONTAL) 220.dp else 130.dp))
        }
        ReglageNombre(
            titre = stringResource(R.string.tournepage_zones_taille),
            valeur = zones.largeurPourcent,
            min = 10,
            max = 50,
            pas = 5,
            format = { conteneur.contexte.getString(R.string.tournepage_pourcent, it) },
            surChange = { v -> ecrire { r -> r.copy(zones = r.zones.copy(largeurPourcent = v)) } },
            actif = zones.actives,
            tag = "zones-taille",
        )
        RangeeInterrupteur(stringResource(R.string.tournepage_zones_balayage), zones.balayage, Modifier.testTag("zones-balayage"), icone = R.drawable.ic_defiler, actif = zones.actives) { v ->
            ecrire { r -> r.copy(zones = r.zones.copy(balayage = v)) }
        }
    }
}

/** Petit dessin d'une tablette avec ses zones (précédente, libre, suivante), à l'échelle du réglage. */
@Composable
fun ApercuZones(largeurPourcent: Int, sens: SensZones, actives: Boolean, modifier: Modifier = Modifier) {
    val nuancier = LocalNuancier.current
    val formes = LocalFormes.current
    val part = largeurPourcent.coerceIn(10, 50) / 100f
    // Une zone active a le fond de ce qui se touche.
    val fondZone = if (actives) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface
    val bordZone = if (estEink) MaterialTheme.colorScheme.outline else nuancier.ligne
    Box(
        modifier
            .aspectRatio(if (sens == SensZones.HORIZONTAL) 1.4f else 0.75f)
            .clip(formes.bouton)
            .border(nuancier.bordure, nuancier.bordFort, formes.bouton)
            .padding(nuancier.bordure)
            .testTag("apercu-zones"),
    ) {
        @Composable
        fun Zone(texte: String, fond: Color, mod: Modifier) {
            Box(mod.background(fond).border(nuancier.bordure / 2, bordZone), contentAlignment = Alignment.Center) {
                // Le mot reste entier : le texte rapetisse plutôt que d'être coupé au milieu.
                BasicText(
                    texte,
                    style = MaterialTheme.typography.bodySmall.copy(color = MaterialTheme.colorScheme.onSurface, textAlign = TextAlign.Center),
                    maxLines = 1,
                    autoSize = TextAutoSize.StepBased(minFontSize = 7.sp, maxFontSize = MaterialTheme.typography.bodySmall.fontSize),
                    modifier = Modifier.padding(horizontal = 2.dp),
                )
            }
        }
        val precedente = stringResource(R.string.tournepage_zones_apercu_precedente)
        val suivante = stringResource(R.string.tournepage_zones_apercu_suivante)
        val milieu = stringResource(R.string.tournepage_zones_apercu_milieu)
        if (sens == SensZones.HORIZONTAL) {
            Row(Modifier.fillMaxSize()) {
                Zone(precedente, fondZone, Modifier.weight(part).fillMaxHeight())
                Zone(milieu, MaterialTheme.colorScheme.surface, Modifier.weight((1 - 2 * part).coerceAtLeast(0.001f)).fillMaxHeight())
                Zone(suivante, fondZone, Modifier.weight(part).fillMaxHeight())
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                Zone(precedente, fondZone, Modifier.weight(part).fillMaxWidth())
                Zone(milieu, MaterialTheme.colorScheme.surface, Modifier.weight((1 - 2 * part).coerceAtLeast(0.001f)).fillMaxWidth())
                Zone(suivante, fondZone, Modifier.weight(part).fillMaxWidth())
            }
        }
    }
}

/**
 * Les boutons de volume (T3), le geste de la tête (T4) et le tourne-page minuté (T5). L'accès à la caméra est demandé ICI, quand
 * on active le geste : jamais en scène, jamais dans le lecteur.
 */
@Composable
private fun CarteAutresGestes() {
    val conteneur = LocalConteneur.current
    val contexte = LocalContext.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    val inverse by remember(conteneur) { conteneur.reglages.fluxModule(CLE_TETE_INVERSE, "non") }.collectAsStateWithLifecycle("non")
    var refusee by remember { mutableStateOf(false) }
    val demande = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { accordee ->
        refusee = !accordee
        if (accordee) ecrire { r -> r.copy(gesteTete = true) }
    }
    TitreGroupe(stringResource(R.string.tournepage_autres_titre))
    CartePage {
        RangeeInterrupteur(
            stringResource(R.string.tournepage_volume_reglage), reglages.pedale.volume, Modifier.testTag("reglage-volume"),
            icone = R.drawable.ic_volume, valeur = stringResource(R.string.tournepage_volume_explication), lignes = 2,
        ) { v -> ecrire { r -> r.copy(pedale = r.pedale.copy(volume = v)) } }

        val tete = stringResource(R.string.tournepage_tete_reglage)
        if (!aCameraFrontale(contexte)) {
            Rangee(tete, Modifier.testTag("tete-sans-camera"), icone = R.drawable.ic_visage, valeur = stringResource(R.string.tournepage_tete_sans_camera), actif = false)
        } else {
            val autorisee = cameraAutorisee(contexte)
            val allumee = reglages.gesteTete && autorisee
            // Avant : de quoi se décider. Une fois allumé : le geste à faire, que rien d'autre ne dit.
            val explication = stringResource(if (allumee) R.string.tournepage_tete_geste else R.string.tournepage_tete_explication)
            RangeeInterrupteur(tete, allumee, Modifier.testTag("reglage-tete"), icone = R.drawable.ic_visage, valeur = explication, lignes = 2) { v ->
                when {
                    !v -> ecrire { r -> r.copy(gesteTete = false) }
                    autorisee -> ecrire { r -> r.copy(gesteTete = true) }
                    // La demande d'autorisation ouvre une fenêtre d'Android : jamais en scène.
                    conteneur.gardien.peutInterrompre() -> demande.launch(Manifest.permission.CAMERA)
                }
            }
            if (refusee || (reglages.gesteTete && !autorisee)) {
                Rangee(stringResource(R.string.tournepage_tete_refusee), Modifier.testTag("tete-refusee"), icone = R.drawable.ic_info, attention = true, valeur = stringResource(R.string.tournepage_tete_refusee_aide))
            }
            if (allumee) {
                RangeeInterrupteur(stringResource(R.string.tournepage_tete_inverser), inverse == "oui") { v ->
                    conteneur.portee.launch { conteneur.reglages.ecrireModule(CLE_TETE_INVERSE, if (v) "oui" else "non") }
                }
            }
        }

        RangeeInterrupteur(
            stringResource(R.string.tournepage_minute_reglage), reglages.tourneMinute, Modifier.testTag("reglage-minute"),
            icone = R.drawable.ic_minuteur, valeur = stringResource(R.string.tournepage_minute_explication),
        ) { v -> ecrire { r -> r.copy(tourneMinute = v) } }
        if (reglages.tourneMinute) {
            ReglageNombre(
                titre = stringResource(R.string.tournepage_minute_vitesse),
                valeur = reglages.vitesseMinutePourcent,
                min = 50,
                max = 200,
                pas = 5,
                format = { conteneur.contexte.getString(R.string.tournepage_pourcent, it) },
                surChange = { v -> ecrire { r -> r.copy(vitesseMinutePourcent = v) } },
                tag = "vitesse-minute",
            )
        }
    }
}
