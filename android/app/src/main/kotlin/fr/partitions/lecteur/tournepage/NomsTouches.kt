package fr.partitions.lecteur.tournepage

import android.view.KeyEvent

/**
 * Le nom d'une touche, en français, pour l'écran « Pédale » (« Flèche droite », « Page suivante »…).
 * Les pédales Bluetooth envoient le plus souvent les flèches, Page précédente / Page suivante, Espace
 * ou Entrée ; les liseuses ont des boutons Page précédente / Page suivante.
 */
object NomsTouches {
    private val NOMS = mapOf(
        KeyEvent.KEYCODE_DPAD_RIGHT to "Flèche droite",
        KeyEvent.KEYCODE_DPAD_LEFT to "Flèche gauche",
        KeyEvent.KEYCODE_DPAD_UP to "Flèche haut",
        KeyEvent.KEYCODE_DPAD_DOWN to "Flèche bas",
        KeyEvent.KEYCODE_DPAD_CENTER to "Bouton central",
        KeyEvent.KEYCODE_PAGE_DOWN to "Page suivante",
        KeyEvent.KEYCODE_PAGE_UP to "Page précédente",
        KeyEvent.KEYCODE_SPACE to "Espace",
        KeyEvent.KEYCODE_ENTER to "Entrée",
        KeyEvent.KEYCODE_NUMPAD_ENTER to "Entrée (pavé numérique)",
        KeyEvent.KEYCODE_TAB to "Tabulation",
        KeyEvent.KEYCODE_ESCAPE to "Échap",
        KeyEvent.KEYCODE_DEL to "Effacement arrière",
        KeyEvent.KEYCODE_FORWARD_DEL to "Suppr",
        KeyEvent.KEYCODE_MOVE_HOME to "Début",
        KeyEvent.KEYCODE_MOVE_END to "Fin",
        KeyEvent.KEYCODE_MEDIA_NEXT to "Piste suivante",
        KeyEvent.KEYCODE_MEDIA_PREVIOUS to "Piste précédente",
        KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE to "Lecture / pause",
        KeyEvent.KEYCODE_MEDIA_PLAY to "Lecture",
        KeyEvent.KEYCODE_MEDIA_PAUSE to "Pause",
        KeyEvent.KEYCODE_MEDIA_FAST_FORWARD to "Avance rapide",
        KeyEvent.KEYCODE_MEDIA_REWIND to "Retour rapide",
        KeyEvent.KEYCODE_HEADSETHOOK to "Bouton du casque",
        KeyEvent.KEYCODE_VOLUME_UP to "Volume +",
        KeyEvent.KEYCODE_VOLUME_DOWN to "Volume −",
        KeyEvent.KEYCODE_CAMERA to "Bouton photo",
        KeyEvent.KEYCODE_BUTTON_A to "Bouton A",
        KeyEvent.KEYCODE_BUTTON_B to "Bouton B",
    )

    fun nom(code: Int): String {
        NOMS[code]?.let { return it }
        // Lettres et chiffres : « Touche A », « Touche 5 ».
        if (code in KeyEvent.KEYCODE_A..KeyEvent.KEYCODE_Z) return "Touche ${'A' + (code - KeyEvent.KEYCODE_A)}"
        if (code in KeyEvent.KEYCODE_0..KeyEvent.KEYCODE_9) return "Touche ${code - KeyEvent.KEYCODE_0}"
        if (code in KeyEvent.KEYCODE_F1..KeyEvent.KEYCODE_F12) return "Touche F${code - KeyEvent.KEYCODE_F1 + 1}"
        return "Touche n° $code"
    }
}
