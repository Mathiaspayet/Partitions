package fr.partitions.lecteur.scene

import android.content.Context
import android.widget.Toast
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.commun.GardienScene
import fr.partitions.lecteur.commun.Signalement

/*
 * Les gardes du mode scène (§12.10, règle d'or 6) : en scène, aucun Toast, aucune Snackbar, aucun
 * dialogue, aucune demande d'autorisation ; les erreurs partent au journal. Le `GardienScene` du
 * socle dit si l'on peut interrompre ; ces fonctions l'appliquent pour les autres modules.
 */

/**
 * Montre un Toast, sauf en scène (le message part alors au journal). Renvoie vrai s'il a été montré.
 * Préférer `gardien.signaler(...)` (bandeau discret) quand c'est possible.
 */
fun GardienScene.toast(contexte: Context, texte: String): Boolean {
    if (!peutInterrompre()) {
        signaler(Signalement(texte))
        return false
    }
    Toast.makeText(contexte, texte, Toast.LENGTH_LONG).show()
    return true
}

/** Lance `action` (demande d'autorisation, fenêtre d'Android…) seulement hors scène ; renvoie vrai si elle a été lancée. */
inline fun GardienScene.siPeutInterrompre(action: () -> Unit): Boolean {
    if (!peutInterrompre()) return false
    action()
    return true
}

/**
 * Note une erreur : au journal toujours, et, hors scène seulement, dans le bandeau de l'appli.
 * Ne lève jamais d'exception.
 */
fun GardienScene.erreur(texte: String, cause: Throwable? = null, journal: (String, String) -> Unit) {
    try {
        journal("erreur", if (cause != null) "$texte (${cause.message})" else texte)
        if (peutInterrompre()) signaler(Signalement(texte, grave = true))
    } catch (e: Exception) {
        // Le journal ne doit jamais faire planter l'appli, encore moins sur scène.
    }
}

/**
 * Un dialogue qui ne s'affiche jamais en scène : s'il est ouvert quand la scène commence, il
 * disparaît (sans rien valider) et revient en sortant de scène si `visible` est toujours vrai.
 */
@Composable
fun DialogueHorsScene(
    visible: Boolean,
    surFermer: () -> Unit,
    proprietes: DialogProperties = DialogProperties(),
    contenu: @Composable () -> Unit,
) {
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsStateWithLifecycle()
    if (!visible || enScene) return
    Dialog(onDismissRequest = surFermer, properties = proprietes, content = contenu)
}
