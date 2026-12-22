package fr.partitions.lecteur.ui.reglages

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil
import fr.partitions.lecteur.reglages.ThemeLecture
import fr.partitions.noyau.navigation.ModePage
import kotlinx.coroutines.launch

/** Les textes de la rubrique Affichage (aussi utilisés pour les résumés). */
object TextesAffichage {
    fun profil(p: ProfilEcran) = if (p == ProfilEcran.EINK) "Liseuse e-ink" else "Tablette classique"

    fun mode(type: String) = when (type) {
        ModePage.DEUX_PAGES -> "Deux pages côte à côte"
        ModePage.DEMI_PAGE -> "Demi-page"
        ModePage.DEFILEMENT -> "Défilement continu"
        else -> "Une page à la fois"
    }

    fun nettoyage(n: Int) = when (n) {
        0 -> "Jamais"
        1 -> "Chaque page"
        else -> "Toutes les $n"
    }

    fun resume(r: ReglagesAppareil) = "${profil(r.profilEcran)} · thème ${r.themeLecture.libelle.lowercase()} · ${mode(r.modePage.type).lowercase()}"
}

/**
 * La rubrique Affichage (§12.9, L3, L6) : type d'écran, thème de lecture par défaut, mode de page et
 * avance, nettoyage e-ink. Montrée dans Réglages et sur l'écran « Affichage » (RouteReglagesAffichage).
 */
@Composable
fun ContenuAffichage(modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val r by conteneur.reglagesActuels.collectAsState()
    val portee = rememberCoroutineScope()
    fun modifier(t: (ReglagesAppareil) -> ReglagesAppareil) {
        portee.launch { conteneur.reglages.modifier(t) }
    }

    val blocs = buildList {
        add(
            Bloc("profil") {
                Column {
                    EnTeteBloc(
                        "Type d'écran",
                        "Sur une liseuse, l'appli passe en noir et blanc, sans animation, et les listes se tournent par pages.",
                    )
                    ChoixUnique(
                        listOf(
                            Option(ProfilEcran.CLASSIQUE, "Tablette classique", "Couleurs et animations douces."),
                            Option(ProfilEcran.EINK, "Liseuse à encre électronique (e-ink)", "Noir et blanc, sans animation, pages au lieu du défilement."),
                        ),
                        r.profilEcran,
                    ) { p -> modifier { it.copy(profilEcran = p, profilEcranChoisi = true) } }
                }
            },
        )
        add(
            Bloc("theme") {
                Column {
                    EnTeteBloc("Thème de lecture", "Les couleurs des partitions à l'ouverture. Vous pouvez en changer à tout moment dans le lecteur.")
                    ChoixUnique(ThemeLecture.entries.map { Option(it, it.libelle) }, r.themeLecture) { t -> modifier { it.copy(themeLecture = t) } }
                }
            },
        )
        add(
            Bloc("mode") {
                Column {
                    EnTeteBloc("Mode de page", "Comment les pages s'affichent dans le lecteur.")
                    ChoixUnique(
                        listOf(
                            Option(ModePage.UNE_PAGE, TextesAffichage.mode(ModePage.UNE_PAGE)),
                            Option(ModePage.DEUX_PAGES, TextesAffichage.mode(ModePage.DEUX_PAGES), "Idéal quand la tablette est à l'horizontale."),
                            Option(ModePage.DEMI_PAGE, TextesAffichage.mode(ModePage.DEMI_PAGE), "Vous voyez le haut de la page suivante pendant que vous lisez le bas de la page en cours."),
                            Option(ModePage.DEFILEMENT, TextesAffichage.mode(ModePage.DEFILEMENT), "Les pages se suivent de haut en bas."),
                        ),
                        r.modePage.type,
                    ) { m -> modifier { it.copy(modePage = it.modePage.copy(type = m)) } }
                    if (r.modePage.type == ModePage.DEUX_PAGES) {
                        EnTeteBloc("En mode deux pages, tourner…")
                        ChoixUnique(
                            listOf(
                                Option(1, "D'une page", "La page de droite passe à gauche."),
                                Option(2, "De deux pages", "Les deux pages changent d'un coup."),
                            ),
                            r.modePage.avance,
                        ) { a -> modifier { it.copy(modePage = it.modePage.copy(avance = a)) } }
                    }
                }
            },
        )
        if (r.profilEcran == ProfilEcran.EINK) {
            add(
                Bloc("nettoyage") {
                    Column {
                        EnTeteBloc("Nettoyage de l'écran", "Un écran e-ink garde une trace des pages précédentes : il est nettoyé complètement (un bref clignotement) toutes les N pages.")
                        Compteur(
                            titre = "Nettoyer l'écran",
                            detail = null,
                            valeur = r.nettoyageEinkPages,
                            texte = { "${TextesAffichage.nettoyage(it)}${if (it > 1) " pages" else ""}" },
                            min = 0,
                            max = 20,
                            pas = 1,
                        ) { n -> modifier { it.copy(nettoyageEinkPages = n) } }
                    }
                },
            )
        }
    }
    Blocs(blocs, modifier, parPageEink = 2)
}
