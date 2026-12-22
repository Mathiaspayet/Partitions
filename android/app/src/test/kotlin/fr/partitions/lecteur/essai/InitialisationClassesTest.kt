package fr.partitions.lecteur.essai

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.net.JarURLConnection

/**
 * La même vérification que sur l'émulateur (InitialisationClassesReelTest), sous Robolectric : une classe qui
 * ne s'initialise pas seule se voit déjà ici.
 */
@RunWith(AndroidJUnit4::class)
class InitialisationClassesTest {
    private val chargeur = javaClass.classLoader!!

    /** Les classes du jar ou du dossier qui contient `temoin` (l'appli, puis le noyau). */
    private fun classesAutourDe(temoin: String): List<String> {
        val chemin = temoin.replace('.', '/') + ".class"
        val url = chargeur.getResource(chemin)!!
        val fichiers = when (val connexion = url.openConnection()) {
            is JarURLConnection -> connexion.jarFile.entries().asSequence().map { it.name }.toList()
            else -> {
                val racine = File(url.toURI().path.removeSuffix(chemin))
                racine.walkTopDown().filter { it.isFile }.map { it.relativeTo(racine).invariantSeparatorsPath }.toList()
            }
        }
        return fichiers.filter { it.startsWith("fr/partitions/") && it.endsWith(".class") }.map { it.removeSuffix(".class").replace('/', '.') }
    }

    @Test
    fun toutes_les_classes_de_l_appli_et_du_noyau_s_initialisent() {
        val appli = classesAutourDe("fr.partitions.lecteur.aide.MarkdownAide")
        val noyau = classesAutourDe("fr.partitions.noyau.perimetre.Correspondance")
        assertTrue("classes de l'appli trouvées : ${appli.size}", appli.size > 1000)
        assertTrue("classes du noyau trouvées : ${noyau.size}", noyau.size > 150)
        val echecs = InitialisationClasses.echecs(appli + noyau, chargeur)
        assertTrue("${echecs.size} classes ne s'initialisent pas :\n${echecs.joinToString("\n")}", echecs.isEmpty())
    }

    @Test
    fun une_classe_qui_echoue_est_vue_avec_sa_cause() {
        val echecs = InitialisationClasses.echecs(listOf(ClasseQuiEchoue::class.java.name), chargeur)
        assertEquals(1, echecs.size)
        assertTrue(echecs.single(), "échec voulu" in echecs.single())
    }
}
