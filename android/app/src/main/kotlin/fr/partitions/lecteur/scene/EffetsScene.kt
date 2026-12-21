package fr.partitions.lecteur.scene

import android.app.Activity
import android.app.ActivityManager
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.tournepage.GesteTeteLecteur
import fr.partitions.lecteur.tournepage.IndicateurPedale
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.theme.estEink
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.LocalDate

/** Durée de l'appui long qui fait sortir de scène (§12.10). */
const val APPUI_SORTIE_MS = 2_000L

/**
 * Les effets du mode scène sur l'écran de lecture (§12.10). Le lecteur l'appelle UNE fois, dans la
 * Box plein écran qui porte la page (elle se dessine par-dessus, où qu'elle soit parmi ses enfants) :
 *
 * - toujours (répétition comme scène) : écran allumé (`FLAG_KEEP_SCREEN_ON`) tant que la partition
 *   est ouverte ; indicateur « Pédale déconnectée » ; geste de tête et pastille « Caméra active » si
 *   l'option T4 est choisie ;
 * - en scène : barres système cachées (`BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE`), geste et bouton
 *   retour interceptés, « Ne pas déranger » assuré, épinglage si l'option est choisie, heure et
 *   batterie discrètes, et l'icône « Quitter la scène » (appui long de 2 s) en haut à gauche.
 *
 * Aucun Toast, Snackbar ni dialogue : un appui trop court ou un « retour » montre seulement une
 * phrase discrète à côté de l'icône.
 */
@Composable
fun EffetsScene(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val activite = LocalActivity.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    var indice by remember { mutableStateOf(false) }

    // Écran toujours allumé dès qu'une partition est ouverte, en répétition comme en scène.
    DisposableEffect(activite) {
        activite?.window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        onDispose { activite?.window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
    }

    // Plein écran en scène : les barres reviennent un instant d'un glissement depuis le bord.
    DisposableEffect(activite, enScene) {
        val fenetre = activite?.window
        val barres = fenetre?.let { WindowCompat.getInsetsController(it, it.decorView) }
        if (enScene && barres != null) {
            barres.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            barres.hide(WindowInsetsCompat.Type.systemBars())
        }
        onDispose { if (enScene) barres?.show(WindowInsetsCompat.Type.systemBars()) }
    }

    // Retour intercepté en scène : rien ne se passe, sauf une phrase qui dit comment sortir.
    BackHandler(enabled = enScene) { indice = true }

    // Après une relance en pleine scène, les notifications sont coupées de nouveau.
    LaunchedEffect(enScene) { if (enScene) conteneur.scene.assurerNePasDeranger() }

    // Épinglage de l'écran (option) : demandé au moment de l'entrée en scène seulement (Android
    // affiche alors sa confirmation), jamais après une relance en pleine scène ; retiré à la sortie.
    LaunchedEffect(activite, enScene) {
        val a = activite ?: return@LaunchedEffect
        if (!enScene) {
            desepingler(a)
        } else if (conteneur.scene.prendreDemandeEpinglage() && conteneur.reglagesActuels.value.epinglageEnScene) {
            epingler(a)
        }
    }

    SurcoucheLecteur(enScene, indice, { indice = it }, modifier)
}

private fun estEpinglee(activite: Activity): Boolean =
    activite.getSystemService(ActivityManager::class.java)?.lockTaskModeState?.let { it != ActivityManager.LOCK_TASK_MODE_NONE } == true

private fun epingler(activite: Activity) {
    if (estEpinglee(activite)) return
    try {
        activite.startLockTask()
    } catch (e: Exception) {
        // Épinglage refusé par Android : la scène continue sans.
    }
}

private fun desepingler(activite: Activity) {
    if (!estEpinglee(activite)) return
    try {
        activite.stopLockTask()
    } catch (e: Exception) {
        // Rien à faire : l'épinglage se retire aussi par le geste d'Android.
    }
}

/**
 * Ce qui se dessine par-dessus la page : en scène, « Quitter la scène » en haut à gauche, l'heure et
 * la batterie en haut à droite ; toujours, les indicateurs de la pédale et de la caméra (en haut à
 * droite en scène, en bas à gauche en répétition, pour laisser la place à la barre d'outils du
 * lecteur). Le reste de la surface laisse passer les touchers vers la page.
 */
@Composable
private fun SurcoucheLecteur(enScene: Boolean, indice: Boolean, surIndice: (Boolean) -> Unit, modifier: Modifier) {
    Box(modifier.fillMaxSize().zIndex(1_000f).windowInsetsPadding(WindowInsets.safeDrawing).testTag("surcouche-lecteur")) {
        if (enScene) {
            Column(Modifier.align(Alignment.TopStart).padding(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                BoutonQuitterScene(surAppuiCourt = { surIndice(true) })
                if (indice) IndiceSortie(surFin = { surIndice(false) })
            }
            Column(
                Modifier.align(Alignment.TopEnd).padding(8.dp),
                horizontalAlignment = Alignment.End,
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                HeureBatterie()
                IndicateurPedale()
                GesteTeteLecteur()
            }
        } else {
            Column(Modifier.align(Alignment.BottomStart).padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                IndicateurPedale()
                GesteTeteLecteur()
            }
        }
    }
}

/** « Maintenez 2 secondes pour quitter la scène » : quelques secondes, à côté de l'icône. */
@Composable
private fun IndiceSortie(surFin: () -> Unit) {
    val fin by rememberUpdatedState(surFin)
    LaunchedEffect(Unit) {
        delay(4_000)
        fin()
    }
    Text(
        stringResource(R.string.scene_quitter_maintenir),
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurface,
        modifier = Modifier
            .testTag("indice-sortie")
            .background(MaterialTheme.colorScheme.surface, MaterialTheme.shapes.small)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    )
}

/**
 * L'icône discrète « Quitter la scène » : il faut la maintenir 2 secondes (un toucher par erreur ne
 * fait rien). Pendant l'appui, un anneau se remplit (un simple texte en e-ink, sans animation).
 * `surSortie` : par défaut, sort de scène (`conteneur.scene.sortir()`).
 */
@Composable
fun BoutonQuitterScene(
    modifier: Modifier = Modifier,
    surAppuiCourt: () -> Unit = {},
    surSortie: (() -> Unit)? = null,
) {
    val conteneur = LocalConteneur.current
    val eink = estEink
    var appui by remember { mutableStateOf(false) }
    var progression by remember { mutableFloatStateOf(0f) }
    // Portée de l'appli, pas de l'écran : l'icône disparaît dès la sortie de scène, mais la sortie
    // (filtre remis, DataStore) doit aller jusqu'au bout.
    val sortieParDefaut: () -> Unit = { conteneur.portee.launch { conteneur.scene.sortir() } }
    val sortie by rememberUpdatedState(surSortie ?: sortieParDefaut)
    val court by rememberUpdatedState(surAppuiCourt)
    val description = stringResource(R.string.scene_quitter)

    // Anneau de progression (tablette classique seulement).
    LaunchedEffect(appui, eink) {
        progression = 0f
        if (!appui || eink) return@LaunchedEffect
        val pas = 50L
        var ecoule = 0L
        while (ecoule < APPUI_SORTIE_MS) {
            delay(pas)
            ecoule += pas
            progression = (ecoule.toFloat() / APPUI_SORTIE_MS).coerceAtMost(1f)
        }
    }

    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(
            modifier
                .size(56.dp)
                .testTag("quitter-scene")
                .semantics { contentDescription = description }
                .pointerInput(Unit) {
                    awaitPointerEventScope {
                        while (true) {
                            val depart = awaitPointerEvent().changes.firstOrNull { it.pressed } ?: continue
                            depart.consume()
                            appui = true
                            // Relâché avant 2 s : rien (une phrase rappelle qu'il faut maintenir).
                            val relache = withTimeoutOrNull(APPUI_SORTIE_MS) {
                                while (true) {
                                    val e = awaitPointerEvent()
                                    e.changes.forEach { it.consume() }
                                    if (e.changes.none { it.pressed }) break
                                }
                                true
                            }
                            appui = false
                            if (relache == true) {
                                court()
                            } else {
                                sortie()
                                // Attendre que le doigt se lève, sans rien déclencher dessous.
                                while (true) {
                                    val e = awaitPointerEvent()
                                    e.changes.forEach { it.consume() }
                                    if (e.changes.none { it.pressed }) break
                                }
                            }
                        }
                    }
                },
            contentAlignment = Alignment.Center,
        ) {
            Box(
                Modifier
                    .size(44.dp)
                    .background(MaterialTheme.colorScheme.surface.copy(alpha = if (eink) 1f else 0.8f), MaterialTheme.shapes.small),
            )
            if (appui && !eink) CircularProgressIndicator(progress = { progression }, modifier = Modifier.size(48.dp), strokeWidth = 3.dp)
            Icon(
                painterResource(R.drawable.scene_quitter),
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.size(26.dp).alpha(if (eink) 1f else 0.75f),
            )
        }
        if (appui && eink) {
            Text(
                stringResource(R.string.scene_quitter_en_cours),
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.background(MaterialTheme.colorScheme.surface).padding(horizontal = 8.dp, vertical = 4.dp),
            )
        }
    }
}

/**
 * Le bouton « Mode scène » de la barre d'outils du lecteur (en répétition). Il n'apparaît pas en
 * scène. `surEntree` : appelé après l'entrée (le lecteur peut fermer ses menus, couper le stylet…).
 */
@Composable
fun BoutonEntrerScene(modifier: Modifier = Modifier, surEntree: () -> Unit = {}) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    if (enScene) return
    androidx.compose.material3.TextButton(
        onClick = {
            // Portée de l'appli : le bouton disparaît dès l'entrée, l'entrée va jusqu'au bout.
            conteneur.portee.launch { conteneur.scene.entrer() }
            surEntree()
        },
        modifier = modifier.testTag("entrer-scene"),
    ) {
        Icon(painterResource(R.drawable.scene_entrer), contentDescription = null, modifier = Modifier.size(22.dp))
        Text(stringResource(R.string.scene_entrer), style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(start = 6.dp))
    }
}

/**
 * Bandeau proposé à l'ouverture d'une setlist de concert datée du jour (§12.10) : « Concert
 * aujourd'hui : passez en mode scène… » avec le bouton « Mode scène ». Rien dans les autres cas, ni si
 * l'on est déjà en scène. Un bandeau, pas un dialogue : il ne bloque rien.
 */
@Composable
fun BandeauProposerScene(type: String, date: LocalDate?, modifier: Modifier = Modifier, surEntree: () -> Unit = {}) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    if (enScene || !ControleurScene.proposerPourSetlist(type, date, conteneur.scene.aujourdHui())) return
    BandeauInfo(
        texte = stringResource(R.string.scene_proposition),
        ton = TonBandeau.INFO,
        action = stringResource(R.string.scene_proposition_action),
        surAction = {
            conteneur.portee.launch { conteneur.scene.entrer() }
            surEntree()
        },
        modifier = modifier.testTag("proposer-scene"),
    )
}
