package fr.partitions.lecteur.tournepage

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.launch

/** Les rubriques de l'écran « Pédale et tourne-page ». */
enum class RubriqueTournePage { PEDALE, TOUCHER, TETE, MINUTE }

/**
 * Réglages du tourne-page (T1 à T5) : pédale (apprentissage, délai, volume), zones tactiles, geste de
 * la tête, tourne-page minuté. Une rubrique à la fois (pas de long défilement, lisible sur liseuse).
 *
 * Chaque rubrique est aussi un composable public, que l'écran « Réglages » peut placer ailleurs :
 * [SectionPedale], [SectionVolume], [SectionZonesTactiles], [SectionGesteTete],
 * [SectionTourneMinute], et l'assistant [AssistantPedale].
 */
@Composable
fun EcranPedale(navigateur: Navigateur, rubriqueDepart: RubriqueTournePage = RubriqueTournePage.PEDALE) {
    val titre = stringResource(R.string.tournepage_titre)
    var rubrique by rememberSaveable { mutableStateOf(rubriqueDepart) }
    var assistant by rememberSaveable { mutableStateOf(false) }
    EcranAvecBarre(titre = titre, retour = navigateur::retour, modifier = Modifier.testTag("ecran:$titre")) {
        Column(Modifier.fillMaxSize()) {
            Onglets(rubrique) {
                rubrique = it
                assistant = false
            }
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 16.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Column(Modifier.widthIn(max = 760.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    when (rubrique) {
                        RubriqueTournePage.PEDALE -> if (assistant) {
                            AssistantPedale(surTermine = { assistant = false }, surPasser = { assistant = false })
                        } else {
                            SectionPedale(surPasAPas = { assistant = true })
                            SectionVolume()
                        }
                        RubriqueTournePage.TOUCHER -> SectionZonesTactiles()
                        RubriqueTournePage.TETE -> SectionGesteTete()
                        RubriqueTournePage.MINUTE -> SectionTourneMinute()
                    }
                }
            }
        }
    }
}

/** Les onglets des rubriques : fixes (pas d'indicateur animé), soulignés quand ils sont choisis. */
@Composable
private fun Onglets(choisie: RubriqueTournePage, surChoix: (RubriqueTournePage) -> Unit) {
    val nuancier = LocalNuancier.current
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface)) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
            for (r in RubriqueTournePage.entries) {
                val libelle = when (r) {
                    RubriqueTournePage.PEDALE -> stringResource(R.string.tournepage_onglet_pedale)
                    RubriqueTournePage.TOUCHER -> stringResource(R.string.tournepage_onglet_toucher)
                    RubriqueTournePage.TETE -> stringResource(R.string.tournepage_onglet_tete)
                    RubriqueTournePage.MINUTE -> stringResource(R.string.tournepage_onglet_minute)
                }
                val actif = r == choisie
                Column(
                    Modifier
                        .weight(1f)
                        .heightIn(min = 52.dp)
                        .selectable(selected = actif, role = Role.Tab, onClick = { surChoix(r) })
                        .testTag("onglet:${r.name}"),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Bottom,
                ) {
                    Text(
                        libelle,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = if (actif) FontWeight.Bold else FontWeight.Normal,
                        color = if (actif) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                    Box(Modifier.fillMaxWidth().height(if (actif) 4.dp else 0.dp).background(MaterialTheme.colorScheme.primary))
                }
            }
        }
        HorizontalDivider(thickness = nuancier.bordure, color = nuancier.ligne)
    }
}

/** Écrit un réglage de l'appareil (DataStore), sans bloquer l'écran. */
@Composable
private fun rememberEcriture(): ((ReglagesAppareil) -> ReglagesAppareil) -> Unit {
    val conteneur = LocalConteneur.current
    // Portée de l'appli : un réglage touché juste avant de quitter l'écran est quand même écrit.
    return remember(conteneur) { { transformation -> conteneur.portee.launch { conteneur.reglages.modifier(transformation) } } }
}

/**
 * Rubrique « Pédale » : état de la pédale, touches apprises par action (apprendre, oublier), délai
 * anti-rebond et zone d'essai. `surPasAPas` : ouvre l'assistant [AssistantPedale].
 * `complete = false` : les touches seulement ; le délai ([SectionAntiRebond]) et l'essai ([EssaiPedale])
 * sont alors placés à part (écran « Réglages » sur liseuse : une carte par page, sans défilement).
 */
@Composable
fun SectionPedale(modifier: Modifier = Modifier, surPasAPas: (() -> Unit)? = null, complete: Boolean = true) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val recepteur = recepteurPedale()
    val apprentissage by (recepteur?.apprentissageEnCours ?: remember { kotlinx.coroutines.flow.MutableStateFlow(null) }).collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    val pedale = reglages.pedale
    val deconnectee = pedaleDeconnectee()

    // L'apprentissage d'une seule action s'arrête dès que la touche est retenue, ou en quittant l'écran.
    androidx.compose.runtime.LaunchedEffect(apprentissage?.apprise) {
        if (apprentissage?.apprise != null) recepteur?.arreterApprentissage()
    }
    androidx.compose.runtime.DisposableEffect(recepteur) { onDispose { recepteur?.arreterApprentissage() } }

    Column(modifier, verticalArrangement = Arrangement.spacedBy(16.dp)) {
        CarteReglages(stringResource(R.string.tournepage_pedale_titre), explication = stringResource(R.string.tournepage_pedale_explication)) {
            NoteReglage(
                when {
                    pedale.appareil == null -> stringResource(R.string.tournepage_pedale_etat_aucune)
                    deconnectee -> stringResource(R.string.tournepage_pedale_etat_deconnectee)
                    else -> stringResource(R.string.tournepage_pedale_etat_connectee)
                },
                important = deconnectee,
                modifier = Modifier.testTag("etat-pedale"),
            )
            for (action in ActionPedale.entries) {
                val codes = pedale.affectations.filterValues { it == action }.keys.sorted()
                val attendue = apprentissage?.takeIf { it.apprise == null && it.action == action } != null
                HorizontalDivider(thickness = LocalNuancier.current.bordure, color = LocalNuancier.current.ligne)
                val touche: @Composable (Modifier) -> Unit = { m ->
                    Column(m) {
                        Text(action.libelle, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold)
                        Text(
                            if (attendue) {
                                stringResource(R.string.tournepage_pedale_attente_action, action.libelle)
                            } else if (codes.isEmpty()) {
                                stringResource(R.string.tournepage_pedale_aucune_touche)
                            } else {
                                codes.joinToString(", ") { NomsTouches.nom(it) }
                            },
                            style = MaterialTheme.typography.bodyMedium,
                            color = if (attendue) LocalNuancier.current.attention else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                val boutons: @Composable () -> Unit = {
                    if (attendue) {
                        BoutonTexte(stringResource(R.string.tournepage_assistant_annuler), { recepteur?.arreterApprentissage() })
                    } else {
                        BoutonSecondaire(stringResource(R.string.tournepage_pedale_apprendre), { recepteur?.commencerApprentissage(action) }, actif = recepteur != null)
                        if (codes.isNotEmpty()) {
                            BoutonTexte(stringResource(R.string.tournepage_pedale_oublier), {
                                ecrire { r -> r.copy(pedale = codes.fold(r.pedale) { p, code -> p.oublier(code) }) }
                            })
                        }
                    }
                }
                if (ecranEtroit) {
                    // Téléphone : le nom de la touche sur toute la largeur, les boutons dessous.
                    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp).testTag("action:${action.name}"), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        touche(Modifier.fillMaxWidth())
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) { boutons() }
                    }
                } else {
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = 56.dp).testTag("action:${action.name}"),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        touche(Modifier.weight(1f))
                        boutons()
                    }
                }
            }
            if (surPasAPas != null) {
                BoutonSecondaire(stringResource(R.string.tournepage_pedale_pas_a_pas), surPasAPas, Modifier.padding(top = 8.dp))
            }
        }
        if (complete) {
            SectionAntiRebond()
            EssaiPedale()
        }
    }
}

/** Le délai anti-rebond de la pédale (partie de [SectionPedale], aussi utilisable seule). */
@Composable
fun SectionAntiRebond(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    CarteReglages(stringResource(R.string.tournepage_anti_rebond_titre), modifier) {
        ReglageNombre(
            titre = stringResource(R.string.tournepage_anti_rebond),
            valeur = reglages.pedale.antiRebondMs.toInt(),
            min = 100,
            max = 800,
            pas = 50,
            format = { conteneur.contexte.getString(R.string.tournepage_millisecondes, it) },
            surChange = { v -> ecrire { r -> r.copy(pedale = r.pedale.copy(antiRebondMs = v.toLong())) } },
            explication = stringResource(R.string.tournepage_anti_rebond_explication),
            tag = "anti-rebond",
        )
    }
}

/** Rubrique « Boutons de volume » (T3) : désactivée par défaut. */
@Composable
fun SectionVolume(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    CarteReglages(stringResource(R.string.tournepage_volume_titre), modifier) {
        LigneInterrupteur(
            titre = stringResource(R.string.tournepage_volume_reglage),
            coche = reglages.pedale.volume,
            surChange = { v -> ecrire { r -> r.copy(pedale = r.pedale.copy(volume = v)) } },
            explication = stringResource(R.string.tournepage_volume_explication),
            tag = "reglage-volume",
        )
    }
}

/** Rubrique « Zones tactiles » (T1) : activation, sens, taille, balayage, « en scène, pédale seulement ». */
@Composable
fun SectionZonesTactiles(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val sens = sensZones(conteneur)
    val ecrire = rememberEcriture()
    val zones = reglages.zones
    Column(modifier, verticalArrangement = Arrangement.spacedBy(16.dp)) {
        CarteReglages(stringResource(R.string.tournepage_zones_titre), explication = stringResource(R.string.tournepage_zones_explication)) {
            LigneInterrupteur(
                titre = stringResource(R.string.tournepage_zones_actives),
                coche = zones.actives,
                surChange = { v -> ecrire { r -> r.copy(zones = r.zones.copy(actives = v)) } },
                tag = "zones-actives",
            )
            val etroit = ecranEtroit
            // Écran étroit : l'aperçu passe au-dessus des choix, assez large pour que ses mots se lisent.
            if (etroit) {
                ApercuZones(zones.largeurPourcent, sens, zones.actives, Modifier.align(Alignment.CenterHorizontally).fillMaxWidth(if (sens == SensZones.HORIZONTAL) 0.8f else 0.5f))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(24.dp), verticalAlignment = Alignment.Top) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(stringResource(R.string.tournepage_zones_sens), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold)
                    ChoixUnique(
                        options = SensZones.entries,
                        selection = sens,
                        libelle = { it.libelle },
                        explication = { it.explication },
                        tag = { "sens:${it.name}" },
                        surChoix = { s -> conteneur.portee.launch { conteneur.reglages.ecrireModule(ZonesTourneePage.CLE_SENS, s.name) } },
                    )
                    ReglageNombre(
                        titre = stringResource(R.string.tournepage_zones_taille),
                        valeur = zones.largeurPourcent,
                        min = 10,
                        max = 50,
                        pas = 5,
                        format = { conteneur.contexte.getString(R.string.tournepage_pourcent, it) },
                        surChange = { v -> ecrire { r -> r.copy(zones = r.zones.copy(largeurPourcent = v)) } },
                        explication = stringResource(R.string.tournepage_zones_taille_explication),
                        actif = zones.actives,
                        tag = "zones-taille",
                    )
                }
                if (!etroit) ApercuZones(zones.largeurPourcent, sens, zones.actives, Modifier.weight(0.6f))
            }
            LigneInterrupteur(
                titre = stringResource(R.string.tournepage_zones_balayage),
                coche = zones.balayage,
                surChange = { v -> ecrire { r -> r.copy(zones = r.zones.copy(balayage = v)) } },
                explication = stringResource(R.string.tournepage_zones_balayage_explication),
                actif = zones.actives,
                tag = "zones-balayage",
            )
        }
        CarteReglages(stringResource(R.string.tournepage_zones_scene_titre)) {
            LigneInterrupteur(
                titre = stringResource(R.string.tournepage_zones_scene),
                coche = reglages.pedaleSeulementEnScene,
                surChange = { v -> ecrire { r -> r.copy(pedaleSeulementEnScene = v) } },
                explication = stringResource(R.string.tournepage_zones_scene_explication),
                tag = "pedale-seulement",
            )
        }
    }
}

/** Petit dessin d'une tablette avec ses zones (précédente, libre, suivante), à l'échelle du réglage. */
@Composable
fun ApercuZones(largeurPourcent: Int, sens: SensZones, actives: Boolean, modifier: Modifier = Modifier) {
    val nuancier = LocalNuancier.current
    val encre = MaterialTheme.colorScheme.onSurface
    val part = largeurPourcent.coerceIn(10, 50) / 100f
    val fondZone = if (actives) nuancier.accentFond else MaterialTheme.colorScheme.surface
    val bordZone = if (estEink) MaterialTheme.colorScheme.outline else nuancier.ligne
    Box(
        modifier
            .aspectRatio(if (sens == SensZones.HORIZONTAL) 1.4f else 0.75f)
            .border(nuancier.bordure * 2, encre, MaterialTheme.shapes.small)
            .padding(4.dp)
            .testTag("apercu-zones"),
    ) {
        @Composable
        fun Zone(texte: String, fond: androidx.compose.ui.graphics.Color, mod: Modifier) {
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
 * Rubrique « Geste de la tête » (T4), seulement si la tablette a une caméra frontale. L'accès à la
 * caméra est demandé ICI, quand on active l'option (jamais en scène, jamais dans le lecteur).
 */
@Composable
fun SectionGesteTete(modifier: Modifier = Modifier) {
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
    CarteReglages(stringResource(R.string.tournepage_tete_titre), modifier, explication = stringResource(R.string.tournepage_tete_explication)) {
        if (!aCameraFrontale(contexte)) {
            NoteReglage(stringResource(R.string.tournepage_tete_sans_camera), Modifier.testTag("tete-sans-camera"))
            return@CarteReglages
        }
        val autorisee = cameraAutorisee(contexte)
        LigneInterrupteur(
            titre = stringResource(R.string.tournepage_tete_reglage),
            coche = reglages.gesteTete && autorisee,
            surChange = { v ->
                when {
                    !v -> ecrire { r -> r.copy(gesteTete = false) }
                    autorisee -> ecrire { r -> r.copy(gesteTete = true) }
                    // La demande d'autorisation ouvre une fenêtre d'Android : jamais en scène.
                    conteneur.gardien.peutInterrompre() -> demande.launch(Manifest.permission.CAMERA)
                }
            },
            tag = "reglage-tete",
        )
        if (refusee || (reglages.gesteTete && !autorisee)) {
            NoteReglage(stringResource(R.string.tournepage_tete_refusee), important = true, modifier = Modifier.testTag("tete-refusee"))
        }
        LigneInterrupteur(
            titre = stringResource(R.string.tournepage_tete_inverser),
            coche = inverse == "oui",
            surChange = { v -> conteneur.portee.launch { conteneur.reglages.ecrireModule(CLE_TETE_INVERSE, if (v) "oui" else "non") } },
            explication = stringResource(R.string.tournepage_tete_inverser_explication),
            actif = reglages.gesteTete && autorisee,
        )
        NoteReglage(stringResource(R.string.tournepage_tete_conseil))
    }
}

/** Rubrique « Tourne-page minuté » (T5) : activation, vitesse, et comment faire un filage. */
@Composable
fun SectionTourneMinute(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val reglages by conteneur.reglagesActuels.collectAsStateWithLifecycle()
    val ecrire = rememberEcriture()
    CarteReglages(stringResource(R.string.tournepage_minute_titre), modifier, explication = stringResource(R.string.tournepage_minute_explication)) {
        LigneInterrupteur(
            titre = stringResource(R.string.tournepage_minute_reglage),
            coche = reglages.tourneMinute,
            surChange = { v -> ecrire { r -> r.copy(tourneMinute = v) } },
            tag = "reglage-minute",
        )
        ReglageNombre(
            titre = stringResource(R.string.tournepage_minute_vitesse),
            valeur = reglages.vitesseMinutePourcent,
            min = 50,
            max = 200,
            pas = 5,
            format = { conteneur.contexte.getString(R.string.tournepage_pourcent, it) },
            surChange = { v -> ecrire { r -> r.copy(vitesseMinutePourcent = v) } },
            explication = stringResource(R.string.tournepage_minute_vitesse_explication),
            actif = reglages.tourneMinute,
            tag = "vitesse-minute",
        )
        NoteReglage(stringResource(R.string.tournepage_minute_comment))
    }
}
