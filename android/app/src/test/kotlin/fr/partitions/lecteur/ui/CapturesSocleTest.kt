package fr.partitions.lecteur.ui

import android.graphics.drawable.AdaptiveIconDrawable
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.res.colorResource
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.PLACE_LIBRE_ESSAI
import fr.partitions.lecteur.essai.ProfilsCapture
import fr.partitions.lecteur.essai.RegleCapture
import fr.partitions.lecteur.essai.ouvrirRubrique
import fr.partitions.lecteur.ui.bibliotheque.Rubriques
import fr.partitions.lecteur.premierlancement.EcranPremierLancement
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.ui.composants.BandeauInfo
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeAdaptee
import fr.partitions.lecteur.ui.composants.Puce
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.NavigateurInerte
import fr.partitions.lecteur.ui.navigation.NavigationPartitions
import fr.partitions.lecteur.ui.navigation.RouteBibliotheque
import fr.partitions.lecteur.ui.reglages.LocalPlaceLibre
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.annotation.GraphicsMode

/**
 * Captures du socle (thème, composants communs, écrans provisoires, icône) sur la tablette classique
 * et sur la liseuse e-ink. Enregistrer : `gradle-verrou.sh :app:recordRoborazziDebug` ; vérifier :
 * `:app:verifyRoborazziDebug`. Les PNG sont dans src/test/screenshots/ : les regarder.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CapturesSocleTest(private val profil: ProfilsCapture) {
    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun parametres() = ProfilsCapture.parametres()
    }

    @get:Rule
    val capture = RegleCapture(profil)

    private val essai = ConteneurEssai.creer(profil.profil)

    @After
    fun fermer() = essai.fermer()

    private data class Ligne(val titre: String, val detail: String)

    private val oeuvres = listOf(
        Ligne("Amazing Grace", "John Newton · Clarinette 1"),
        Ligne("Le Beau Danube bleu", "Johann Strauss II · Clarinette 1"),
        Ligne("Canon en ré", "Johann Pachelbel · Piano"),
        Ligne("Carmen – Prélude", "Georges Bizet · Clarinette 1"),
        Ligne("Danse hongroise n° 5", "Johannes Brahms · Clarinette 1"),
        Ligne("Greensleeves", "Traditionnel · Saxophone alto"),
        Ligne("Jésus que ma joie demeure", "Jean-Sébastien Bach · Clarinette 1"),
        Ligne("Maple Leaf Rag", "Scott Joplin · Saxophone alto"),
        Ligne("Marche de Radetzky", "Johann Strauss I · Clarinette 1"),
        Ligne("Ode à la joie", "Ludwig van Beethoven · Clarinette 1"),
        Ligne("The Entertainer", "Scott Joplin · Saxophone alto"),
        Ligne("When the Saints Go Marching In", "Traditionnel · Saxophone alto"),
    )

    /** Un papier blanc et cinq lignes noires, comme l'image d'une partition. */
    private object PageDEssai : Painter() {
        override val intrinsicSize = Size.Unspecified
        private var filtre: ColorFilter? = null
        override fun applyColorFilter(colorFilter: ColorFilter?) = true.also { filtre = colorFilter }
        override fun DrawScope.onDraw() {
            drawRect(Color.White, colorFilter = filtre)
            for (i in 1..5) drawRect(Color.Black, Offset(size.width * 0.1f, size.height * (0.25f + 0.1f * i)), Size(size.width * 0.8f, 1.dp.toPx()), colorFilter = filtre)
        }
    }

    @Composable
    private fun Galerie() {
        EcranAvecBarre(
            titre = "Harmonie de démonstration",
            sousTitre = "12 œuvres · Clarinette 1",
            retour = {},
            actions = {
                IconButton(onClick = {}) { Icon(painterResource(R.drawable.ic_recherche), contentDescription = "Rechercher") }
                IconButton(onClick = {}) { Icon(painterResource(R.drawable.ic_reglages), contentDescription = "Réglages") }
            },
        ) {
            Column {
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    BandeauInfo("Dernière synchronisation hier à 18 h 02. Les partitions sont à jour sur la tablette.", ton = TonBandeau.SUCCES)
                    BandeauInfo(
                        "Le NAS ne répond pas. Vous pouvez lire et annoter normalement ; la synchronisation reprendra seule.",
                        ton = TonBandeau.ATTENTION,
                        action = "Réessayer",
                    )
                    BandeauInfo("Concert de Noël ce soir à 20 h 30.", action = "Ouvrir la setlist")
                    BandeauInfo("Une partition n'a pas pu être téléchargée. Elle le sera à la prochaine synchronisation.", ton = TonBandeau.ERREUR)
                }
                FlowRow(Modifier.padding(start = 16.dp, end = 16.dp, top = 16.dp), horizontalArrangement = Arrangement.spacedBy(16.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                    for (couleur in listOf(null, "#F2C14E")) {
                        AccentFormation(couleur) {
                            // Une page et ses notes : la nuit, le filtre l'assombrit.
                            Box(Modifier.size(104.dp, 76.dp).feuille(), contentAlignment = Alignment.Center) {
                                Image(PageDEssai, contentDescription = null, colorFilter = LocalNuancier.current.filtrePage, modifier = Modifier.fillMaxSize())
                            }
                            Puce("Alto 1", choisie = true) {}
                        }
                    }
                    Puce("Ténor", choisie = false) {}
                }
                Row(
                    Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    BoutonPrincipal("Lire", {})
                    BoutonSecondaire("Changer de partie", {})
                    BoutonTexte("Annuler", {})
                    BoutonPrincipal("Indisponible", {}, actif = false)
                }
                ListeAdaptee(oeuvres, cle = { it.titre }, parPage = 6, modifier = Modifier.weight(1f)) { o ->
                    Column(Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
                        Text(o.titre, style = MaterialTheme.typography.titleMedium)
                        Text(o.detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }

    @Test
    fun galerie() {
        capture.capturer("socle-galerie") { Galerie() }
        if (profil.profil != ProfilEcran.EINK) {
            capture.sombre = true
            capture.photographier("socle-galerie-nuit")
        }
        if (profil.profil == ProfilEcran.EINK) {
            // En e-ink, la liste est découpée en pages (pas de défilement).
            capture.compose.onNodeWithText("Page 1 sur 2").assertExists()
            capture.compose.onNodeWithText("Suivante").performClick()
            capture.compose.onNodeWithText("Page 2 sur 2").assertExists()
            capture.compose.onNodeWithText("When the Saints Go Marching In").assertExists()
        }
    }

    @Test
    fun ecranVideEtChargement() = capture.capturer("socle-etats") {
        Column(Modifier.fillMaxSize()) {
            EcranVide(
                titre = "Aucune partition pour l'instant",
                message = "Reliez la tablette au NAS : vos partitions seront copiées dessus et lisibles même sans réseau.",
                action = "Relier la tablette au NAS",
                actionSecondaire = "Voir l'aide",
                modifier = Modifier.weight(1f),
            )
            Chargement(Modifier.weight(0.4f))
        }
    }

    @Test
    fun ecransProvisoires() {
        capture.afficher {
            CompositionLocalProvider(LocalConteneur provides essai.conteneur, LocalPlaceLibre provides PLACE_LIBRE_ESSAI) { NavigationPartitions(depart = RouteBibliotheque) }
        }
        // La base répond sur un autre fil : on attend l'écran chargé (tablette pas encore reliée).
        capture.compose.waitUntil(10_000) { capture.compose.onAllNodesWithText("Relier la tablette").fetchSemanticsNodes().isNotEmpty() }
        capture.photographier("socle-bibliotheque")
        // « Plus » est la page des réglages, sur la liseuse comme dans la colonne de la tablette ; elle attend d'avoir toutes ses valeurs.
        capture.compose.ouvrirRubrique(Rubriques.PLUS)
        capture.compose.waitUntil(10_000) { capture.compose.onAllNodesWithTag("rangee:LECTURE").fetchSemanticsNodes().isNotEmpty() }
        capture.photographier("socle-reglages")
    }

    @Test
    fun premierLancement() = capture.capturer("socle-premier-lancement") {
        // Le vrai écran (module premierlancement) lit le Conteneur : on le lui donne.
        CompositionLocalProvider(LocalConteneur provides essai.conteneur) { EcranPremierLancement(NavigateurInerte) }
    }

    @Test
    fun icone() {
        capture.capturer("socle-icone") {
            Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background), contentAlignment = Alignment.Center) {
                Box(Modifier.size(216.dp).clip(RoundedCornerShape(48.dp)).background(colorResource(R.color.icone_fond))) {
                    Image(painterResource(R.drawable.ic_launcher_premier_plan), contentDescription = "Partitions", modifier = Modifier.fillMaxSize())
                }
            }
        }
        val icone = ContextCompat.getDrawable(ApplicationProvider.getApplicationContext(), R.mipmap.ic_launcher)
        assertTrue("icône adaptative attendue", icone is AdaptiveIconDrawable)
    }

    @Test
    fun profilDuTheme() {
        var eink: Boolean? = null
        capture.afficher { eink = estEink }
        assertEquals(profil.profil == ProfilEcran.EINK, eink)
    }
}
