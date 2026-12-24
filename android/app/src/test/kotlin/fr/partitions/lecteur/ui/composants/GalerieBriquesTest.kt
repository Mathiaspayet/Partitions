package fr.partitions.lecteur.ui.composants

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.defautsDeToucher
import fr.partitions.lecteur.essai.degager
import fr.partitions.lecteur.essai.motsCoupes
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.bibliotheque.BarreBas
import fr.partitions.lecteur.ui.bibliotheque.ColonneNavigation
import fr.partitions.lecteur.ui.bibliotheque.FormationAccueil
import fr.partitions.lecteur.ui.bibliotheque.Onglet
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.estEink
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/** Les briques communes ensemble, comme dans une vraie page : « Plus » (des rangées) et « Lecture » (des commandes). */
@Composable
private fun PageDeRangees() {
    Column(Modifier.fillMaxSize().then(defilementVertical()).margeBasse()) {
        TitrePage("Plus")
        val carte = Modifier.widthIn(max = 640.dp).padding(horizontal = margeCartes)
        Carte(carte) {
            Rangee("Synchronisation", icone = R.drawable.accueil_synchro, valeur = "À relier de nouveau au NAS", attention = true) {}
            Rangee("Partitions reçues", icone = R.drawable.accueil_recues, valeur = "1 à ranger") {}
        }
        TitreGroupe("Jouer")
        Carte(carte) {
            Rangee("Lecture", icone = R.drawable.ic_page, valeur = "Une page à la fois") {}
            Rangee("Tourne-page", icone = R.drawable.ic_pedale, valeur = "Toucher et pédale") {}
            Rangee("Annotations", icone = R.drawable.setlists_modifier, valeur = "Une valeur bien trop longue pour tenir sur une seule ligne d'un téléphone") {}
            Rangee("Mode scène", icone = R.drawable.ic_projecteur, valeur = "Ne pas déranger activé") {}
        }
        TitreGroupe("Appli")
        Carte(carte) {
            Rangee("Apparence", icone = R.drawable.ic_soleil, valeur = "Comme l'appareil") {}
            Rangee("Partitions gardées", icone = R.drawable.ic_tablette, valeur = "Mes parties · 412 Mo") {}
            Rangee("Aide", icone = R.drawable.ic_livre) {}
            Rangee("À propos", Modifier, icone = R.drawable.ic_info) {}
        }
    }
}

private val PAGES = listOf(
    Option(1, "Une à la fois", icone = R.drawable.ic_page),
    Option(2, "Deux côte à côte", icone = R.drawable.ic_livre),
    Option(3, "En défilant", detail = "Tourne avec le doigt seulement", icone = R.drawable.ic_defiler),
)

@Composable
private fun PageDeCommandes() {
    var allume by remember { mutableStateOf(true) }
    var page by remember { mutableStateOf(1) }
    var ouverture by remember { mutableStateOf("entiere") }
    EcranAvecBarre("Lecture", retour = {}, aide = {}) {
        Column(Modifier.fillMaxSize().then(defilementVertical()).padding(bottom = 24.dp)) {
            val marge = Modifier.widthIn(max = 640.dp).padding(horizontal = margeCartes)
            Carte(marge) {
                BlocCarte("Pages") { ChoixMenu(PAGES, page) { page = it } }
                BlocCarte("Ouverture") { ChoixSegments(listOf(Option("entiere", "Page entière"), Option("largeur", "Largeur")), ouverture) { ouverture = it } }
            }
            TitreGroupe("Pendant la lecture")
            Carte(marge) {
                RangeeInterrupteur("Garder l'écran allumé", allume, icone = R.drawable.accueil_reglages) { allume = it }
                RangeeInterrupteur("Reprendre à la dernière page", false, icone = R.drawable.ic_defiler, valeur = "Dans une setlist aussi") {}
                RangeeInterrupteur("Tourner avec la tête", true, icone = R.drawable.ic_pedale, valeur = "Pas de caméra sur cet appareil", actif = false) {}
                Rangee("Clarinette en Si♭ 1", valeur = "Choisie", choisie = true) {}
                Rangee("Place utilisée", fin = { Text("412 Mo") })
                BlocCarte {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        BoutonSecondaire("Annuler", {}, Modifier.weight(1f))
                        BoutonPrincipal("Jouer", {}, Modifier.weight(1f))
                    }
                }
            }
            Column(marge.padding(top = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                ChampRecherche("", {}, Modifier.fillMaxWidth(), indication = "Chercher un morceau")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Puce("Tous", choisie = true) {}
                    Puce("Favoris", choisie = false) {}
                }
                BoutonSecondaire("Sur la table, sans trait", {})
            }
        }
    }
}

private fun formation(uuid: String, nom: String, couleur: String) = FormationAccueil(Formation(uuid, nom, "harmonie", couleur, archive = false), 12, emptyList())

/** Une page avec la navigation du profil : la barre par-dessus au téléphone, dessous sur liseuse, la colonne sur tablette. */
@Composable
private fun AvecNavigation(colonne: Boolean, page: @Composable () -> Unit) {
    CompositionLocalProvider(LocalSurTable provides true) {
        when {
            colonne -> AccentFormation("#2E7D6B") {
                Row(Modifier.fillMaxSize()) {
                    ColonneNavigation(Rubriques.formation("b"), listOf(formation("a", "Harmonie de démonstration", "#1E5A8C"), formation("b", "Quatuor", "#2E7D6B")), {}, attente = true)
                    Box(Modifier.weight(1f)) { page() }
                }
            }
            estEink -> Column(Modifier.fillMaxSize()) {
                Box(Modifier.weight(1f)) { page() }
                BarreBas(Onglet.PLUS, {}, attente = true)
            }
            else -> Box(Modifier.fillMaxSize()) {
                CompositionLocalProvider(LocalMargeBasse provides placeBarreFlottante + 16.dp) { page() }
                BarreBas(Onglet.PLUS, {}, Modifier.align(Alignment.BottomCenter))
            }
        }
    }
}

/** La galerie des briques : ce que la charte (§12.9) promet, sur chaque écran, de jour, de nuit et sur liseuse. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class GalerieBriquesTest(private val profil: ProfilsCapture) {
    @get:Rule
    val capture = RegleCapture(profil)

    @Test
    fun rangees() {
        capture.capturer("briques-rangees") { AvecNavigation(profil == ProfilsCapture.TABLETTE) { PageDeRangees() } }
        assertEquals(emptyList<String>(), capture.compose.defautsDeToucher())
        assertEquals(emptyList<String>(), capture.compose.motsCoupes())
        if (profil.profil == ProfilEcran.EINK) return
        capture.sombre = true
        capture.photographier("briques-rangees-nuit")
    }

    @Test
    fun commandes() {
        val compose = capture.compose
        capture.capturer("briques-commandes") { PageDeCommandes() }
        assertEquals(emptyList<String>(), compose.defautsDeToucher())
        assertEquals(emptyList<String>(), compose.motsCoupes())
        if (profil.profil != ProfilEcran.EINK) {
            capture.sombre = true
            capture.photographier("briques-commandes-nuit")
        }

        // Toute la rangée se touche, et le menu écrit ce qu'on y choisit.
        compose.onNodeWithText("Garder l'écran allumé").assertIsOn().performClick()
        compose.onNodeWithText("Largeur").performClick().assertIsSelected()
        compose.onNodeWithText("Une à la fois").performClick()
        compose.onNodeWithText("En défilant").performClick()
        compose.onNodeWithText("Deux côte à côte").assertDoesNotExist()
        compose.onNodeWithText("En défilant").assertExists()
    }

    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres(): List<Array<Any>> = listOf(ProfilsCapture.TELEPHONE, ProfilsCapture.LISEUSE, ProfilsCapture.TABLETTE).map { arrayOf(it) }
    }
}

/** Les mêmes avec le texte agrandi à 130 %, au téléphone courant puis sur le plus étroit : rien n'est coupé, tout se touche. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class GalerieBriquesPoliceTest(private val etroit: Boolean) {
    @get:Rule
    val capture = RegleCapture(ProfilsCapture.TELEPHONE, police = 1.3f, qualificatifs = if (etroit) "w320dp-h640dp-port-hdpi" else ProfilsCapture.TELEPHONE.qualificatifs)

    private fun verifier(nom: String, contenu: @Composable () -> Unit) {
        if (etroit) capture.afficher(contenu) else capture.capturer("$nom-police", contenu)
        assertEquals(emptyList<String>(), capture.compose.defautsDeToucher())
        assertEquals(emptyList<String>(), capture.compose.motsCoupes())
    }

    @Test
    fun rangees() {
        verifier("briques-rangees") { AvecNavigation(false) { PageDeRangees() } }
        // Le dernier élément se dégage entièrement de la barre qui flotte.
        val compose = capture.compose
        compose.degager(hasText("À propos"))
        assertTrue(compose.onNodeWithText("À propos").getUnclippedBoundsInRoot().bottom <= compose.onNodeWithTag("barre-bas").getUnclippedBoundsInRoot().top)
    }

    @Test
    fun commandes() = verifier("briques-commandes") { PageDeCommandes() }

    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "320 dp : {0}")
        fun parametres(): List<Array<Any>> = listOf(arrayOf(false), arrayOf(true))
    }
}
