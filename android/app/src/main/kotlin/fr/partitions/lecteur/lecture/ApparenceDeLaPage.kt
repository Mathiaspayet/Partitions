package fr.partitions.lecteur.lecture

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.lecteur.ui.theme.LocalProfilEcran
import fr.partitions.lecteur.ui.theme.ThemePartitions
import fr.partitions.lecteur.ui.theme.estEink

/**
 * Ce qui est posé à même la page (heure et batterie, « Quitter la scène », pastilles) prend l'apparence de la page, pas
 * celle de l'appli : sur scène, pas de carré blanc sur une page noire. Les barres et les panneaux suivent l'appli.
 */
@Composable
fun ApparenceDeLaPage(theme: ThemeLecture, contenu: @Composable () -> Unit) =
    ThemePartitions(LocalProfilEcran.current, sombre = ThemesLecture.estInverse(theme), contenu = contenu)

/** Un texte de second plan écrit sur la page. Sur liseuse un vrai gris de l'écran, jamais une transparence. */
@Composable
fun encreAttenuee(theme: ThemeLecture, alpha: Float): Color {
    val encre = Color(ThemesLecture.encre(theme))
    return when {
        !estEink -> encre.copy(alpha = alpha)
        ThemesLecture.estInverse(theme) -> encre
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
}
