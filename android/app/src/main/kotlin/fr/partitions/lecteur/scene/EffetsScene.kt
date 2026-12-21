package fr.partitions.lecteur.scene

import androidx.compose.runtime.Composable

/**
 * Les effets du mode scène sur l'écran de lecture (§12.10) : écran allumé, barres système cachées,
 * retour intercepté, « Ne pas déranger ». Le lecteur l'appelle dans son écran.
 *
 * PROVISOIRE (socle) : aucun effet. Le module « scene » remplace ce corps (en lisant
 * conteneur.etatScene.modeScene).
 */
@Composable
fun EffetsScene() = Unit
