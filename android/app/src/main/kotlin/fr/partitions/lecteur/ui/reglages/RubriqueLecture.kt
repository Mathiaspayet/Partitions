package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.lecture.ChoixTheme
import fr.partitions.lecteur.reglages.Apparence
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.CartePage
import fr.partitions.lecteur.ui.composants.ChoixMenu
import fr.partitions.lecteur.ui.composants.ChoixSegments
import fr.partitions.lecteur.ui.composants.Compteur
import fr.partitions.lecteur.ui.composants.Option
import fr.partitions.lecteur.ui.composants.PageCartes
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.noyau.navigation.ModePage
import kotlinx.coroutines.launch

/** Les mots de la lecture, les mêmes dans « Plus », dans la rubrique et dans le lecteur. */
object TextesLecture {
    fun mode(type: String) = when (type) {
        ModePage.DEUX_PAGES -> "Deux pages côte à côte"
        ModePage.DEMI_PAGE -> "Demi-page"
        ModePage.DEFILEMENT -> "Défilement continu"
        else -> "Une page à la fois"
    }

    /** Sous un dessin, dans le lecteur. */
    fun court(type: String) = when (type) {
        ModePage.DEUX_PAGES -> "Deux pages"
        ModePage.DEMI_PAGE -> "Demi-page"
        ModePage.DEFILEMENT -> "Défilement"
        else -> "Une page"
    }

    /** Les façons de montrer les pages, avec leur dessin. */
    val ICONES = listOf(ModePage.UNE_PAGE to R.drawable.ic_page, ModePage.DEUX_PAGES to R.drawable.ic_deux_pages, ModePage.DEMI_PAGE to R.drawable.ic_demi_page, ModePage.DEFILEMENT to R.drawable.ic_defiler)
    val MODES = ICONES.map { (type, icone) -> Option(type, mode(type), if (type == ModePage.DEMI_PAGE) "Le bas de la page, puis le haut de la suivante" else null, tag = "mode:$type", icone = icone) }

    val AVANCES = listOf(Option(1, "Une page"), Option(2, "Deux pages"))

    fun nettoyage(n: Int) = when (n) {
        0 -> "Jamais"
        1 -> "Chaque page"
        else -> "$n pages"
    }
}

/** Écrit un réglage de l'appareil ; l'écran suit [fr.partitions.lecteur.Conteneur.reglagesActuels]. */
@Composable
internal fun ecrireReglages(): ((ReglagesAppareil) -> ReglagesAppareil) -> Unit {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    return { t -> portee.launch { conteneur.reglages.modifier(t) } }
}

/** Comment les pages s'affichent (§12.9, L3, L6), à l'ouverture : tout se change aussi dans le lecteur. */
@Composable
fun ContenuLecture(modifier: Modifier = Modifier) {
    val r by LocalConteneur.current.reglagesActuels.collectAsState()
    val ecrire = ecrireReglages()
    PageCartes(modifier) {
        CartePage {
            BlocCarte("Pages") {
                ChoixMenu(TextesLecture.MODES, r.modePage.type, description = "Pages") { m -> ecrire { it.copy(modePage = it.modePage.copy(type = m)) } }
            }
            if (r.modePage.type == ModePage.DEUX_PAGES) {
                BlocCarte("Tourner") {
                    ChoixSegments(TextesLecture.AVANCES, r.modePage.avance) { a -> ecrire { it.copy(modePage = it.modePage.copy(avance = a)) } }
                }
            }
            BlocCarte("Papier", aide = if (estEink) null else r.themeLecture.libelle) {
                ChoixTheme(r.themeLecture) { t -> ecrire { it.copy(themeLecture = t) } }
            }
            // Un écran e-ink garde une trace des pages précédentes : un nettoyage complet l'efface.
            if (r.profilEcran == ProfilEcran.EINK) {
                Compteur("Nettoyer l'écran", null, r.nettoyageEinkPages, TextesLecture::nettoyage, min = 0, max = 20, pas = 1) { n -> ecrire { it.copy(nettoyageEinkPages = n) } }
            }
        }
    }
}

/** Clair ou sombre, tablette ou liseuse. Le papier des partitions est dans « Lecture ». */
@Composable
fun ContenuApparence(modifier: Modifier = Modifier) {
    val r by LocalConteneur.current.reglagesActuels.collectAsState()
    val ecrire = ecrireReglages()
    val eink = r.profilEcran == ProfilEcran.EINK
    PageCartes(modifier) {
        CartePage {
            // Une liseuse n'a que quatre gris : elle reste claire, et le choix n'y est pas.
            if (!eink) {
                BlocCarte("Couleurs") {
                    ChoixMenu(Apparence.entries.map { Option(it, it.libelle) }, r.apparence, icone = R.drawable.ic_soleil, description = "Couleurs") { a -> ecrire { it.copy(apparence = a) } }
                }
            }
            BlocCarte("Écran", aide = if (eink) "Noir et blanc, sans animation" else null) {
                ChoixSegments(
                    listOf(Option(ProfilEcran.CLASSIQUE, "Tablette", tag = "profil:classique"), Option(ProfilEcran.EINK, "Liseuse", tag = "profil:eink")), r.profilEcran,
                ) { p -> ecrire { it.copy(profilEcran = p, profilEcranChoisi = true) } }
            }
        }
    }
}
