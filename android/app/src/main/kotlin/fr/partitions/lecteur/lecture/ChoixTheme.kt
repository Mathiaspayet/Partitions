package fr.partitions.lecteur.lecture

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.ui.composants.ChoixMenu
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Le papier des partitions, dans le lecteur et dans les réglages : un carré par thème, dans ses couleurs, avec une note. Le nom
 * du thème choisi est dit dessous par l'appelant. Un menu sur liseuse, qui ne montrerait que des gris.
 */
@Composable
fun ChoixTheme(choisi: ThemeLecture, modifier: Modifier = Modifier, surChoix: (ThemeLecture) -> Unit) {
    if (estEink) {
        ChoixMenu(ThemeLecture.entries.map { Option(it, it.libelle) }, choisi, modifier, description = "Papier", surChoix = surChoix)
        return
    }
    Row(modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (t in ThemeLecture.entries) Papier(t, t == choisi, Modifier.weight(1f).widthIn(max = 76.dp)) { surChoix(t) }
    }
}

@Composable
private fun Papier(theme: ThemeLecture, choisi: Boolean, modifier: Modifier, surClic: () -> Unit) {
    val forme = LocalFormes.current.segment
    val encre = Color(ThemesLecture.encre(theme))
    val fort = theme == ThemeLecture.CONTRASTE
    Canvas(
        modifier.height(52.dp).clip(forme).selectable(choisi, role = Role.RadioButton, onClick = surClic).semantics { contentDescription = theme.libelle }
            .background(Color(ThemesLecture.fond(theme)), forme)
            .border(if (choisi) 2.5.dp else LocalNuancier.current.bordure, if (choisi) MaterialTheme.colorScheme.primary else LocalNuancier.current.cadre, forme),
    ) { croche(encre, fort) }
}

/** Une croche, au milieu. Bien plus épaisse en contraste élevé, qui noircit les gris d'un scan. */
private fun DrawScope.croche(encre: Color, fort: Boolean) {
    val u = 1.dp.toPx() * if (fort) 1.2f else 1f
    val trait = u * if (fort) 2.4f else 1.4f
    val tete = Offset(center.x - 2.5f * u, center.y + 6 * u)
    rotate(-22f, tete) { drawOval(encre, Offset(tete.x - 4 * u, tete.y - 3 * u), Size(8 * u, 6 * u)) }
    val x = tete.x + 3.5f * u
    val haut = center.y - 9 * u
    drawLine(encre, Offset(x, tete.y - u), Offset(x, haut), trait, StrokeCap.Round)
    val crochet = Path().apply {
        moveTo(x, haut)
        cubicTo(x + 1 * u, haut + 5 * u, x + 6.5f * u, haut + 5 * u, x + 4.5f * u, haut + 11 * u)
    }
    drawPath(crochet, encre, style = Stroke(trait * 1.25f, cap = StrokeCap.Round))
}
