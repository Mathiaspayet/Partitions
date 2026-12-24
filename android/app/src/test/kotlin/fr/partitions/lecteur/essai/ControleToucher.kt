package fr.partitions.lecteur.essai

import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.text.TextLayoutResult
import org.robolectric.RuntimeEnvironment

/**
 * Ce qu'un doigt ne pourrait pas toucher sur l'écran affiché : un bouton hors de l'écran ou rogné (sans
 * liste qui défile pour l'atteindre), ou une cible de moins de 48 dp (§12.1). Une ligne par défaut ; vide
 * si tout va bien. C'est ce qui arrive quand un écran dessiné pour une tablette s'ouvre sur un téléphone.
 */
fun ComposeContentTestRule.defautsDeToucher(): List<String> {
    waitForIdle()
    val dp = RuntimeEnvironment.getApplication().resources.displayMetrics.density
    val defauts = mutableListOf<String>()

    fun visiter(n: SemanticsNode, cadre: Rect, defileX: Boolean, defileY: Boolean) {
        // Une ligne qu'une liste prépare d'avance, pas encore posée : jamais dessinée ni touchée, ses mesures ne disent rien.
        if (!n.layoutInfo.isPlaced) return
        if (SemanticsActions.OnClick in n.config && !n.estLien) {
            val place = Rect(n.positionInRoot, Size(n.size.width.toFloat(), n.size.height.toFloat()))
            val horsX = place.left < cadre.left - 1 || place.right > cadre.right + 1
            val horsY = place.top < cadre.top - 1 || place.bottom > cadre.bottom + 1
            val vu = n.boundsInRoot
            // Plus loin dans une liste qui défile : rien à mesurer. Ailleurs, un bouton invisible est un défaut.
            val visible = !vu.isEmpty || !(defileX || defileY)
            if ((horsX && !defileX) || (horsY && !defileY)) {
                defauts += "« ${nom(n)} » hors de l'écran : $place dans $cadre"
            } else if (visible && ((!defileX && vu.width < place.width - 1) || (!defileY && vu.height < place.height - 1))) {
                defauts += "« ${nom(n)} » rogné : $vu au lieu de $place"
            }
            val cible = n.touchBoundsInRoot
            if (visible && !defileX && cible.width < 47.5f * dp) defauts += "« ${nom(n)} » large de ${(cible.width / dp).toInt()} dp"
            if (visible && !defileY && cible.height < 47.5f * dp) defauts += "« ${nom(n)} » haut de ${(cible.height / dp).toInt()} dp"
        }
        val x = defileX || SemanticsProperties.HorizontalScrollAxisRange in n.config
        val y = defileY || SemanticsProperties.VerticalScrollAxisRange in n.config
        for (enfant in n.children) visiter(enfant, cadre, x, y)
    }

    for (racine in onAllNodes(isRoot()).fetchSemanticsNodes()) visiter(racine, racine.boundsInRoot, defileX = false, defileY = false)
    return defauts
}

/**
 * Les textes coupés au milieu d'un mot faute de largeur (« Toujour|s celle-ci ») : le signe d'une colonne
 * trop étroite, ce que la taille de texte agrandie d'Android provoque en premier. Vide si tout va bien.
 */
fun ComposeContentTestRule.motsCoupes(): List<String> {
    waitForIdle()
    val coupes = mutableListOf<String>()

    fun visiter(n: SemanticsNode) {
        val mesures = mutableListOf<TextLayoutResult>()
        n.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(mesures)
        for (m in mesures) {
            val texte = m.layoutInput.text.text
            for (ligne in 0 until m.lineCount - 1) {
                val fin = m.getLineEnd(ligne)
                if (fin in 1 until texte.length && texte[fin - 1].isLetterOrDigit() && texte[fin].isLetterOrDigit()) {
                    coupes += "« ${texte.substring(m.getLineStart(ligne), fin)}|${texte.substring(fin)} »"
                }
            }
        }
        n.children.forEach(::visiter)
    }

    for (racine in onAllNodes(isRoot()).fetchSemanticsNodes()) visiter(racine)
    return coupes
}

/** Ce qu'on peut toucher sans que TalkBack sache le nommer : un bouton sans texte ni description. Vide si tout va bien. */
fun ComposeContentTestRule.boutonsMuets(): List<String> {
    waitForIdle()
    val muets = mutableListOf<String>()

    fun visiter(n: SemanticsNode) {
        if (!n.layoutInfo.isPlaced) return
        val dit = n.config.getOrNull(SemanticsProperties.Text)?.any { it.text.isNotBlank() } == true ||
            n.config.getOrNull(SemanticsProperties.ContentDescription)?.any { it.isNotBlank() } == true ||
            SemanticsProperties.EditableText in n.config
        if (SemanticsActions.OnClick in n.config && !n.estLien && !dit) muets += "${nom(n)} ${n.boundsInRoot}"
        n.children.forEach(::visiter)
    }

    for (racine in onAllNodes(isRoot()).fetchSemanticsNodes()) visiter(racine)
    return muets
}

/** Un lien dans une phrase (l'aide) : haut comme sa ligne, et TalkBack le lit avec elle. */
private val SemanticsNode.estLien get() = config.any { it.key.name == "LinkTestMarker" }

private fun nom(n: SemanticsNode): String =
    n.config.getOrNull(SemanticsProperties.Text)?.joinToString { it.text }
        ?: n.config.getOrNull(SemanticsProperties.ContentDescription)?.joinToString()
        ?: n.config.getOrNull(SemanticsProperties.TestTag)
        ?: n.children.joinToString { nom(it) }
