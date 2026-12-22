@file:Suppress("DEPRECATION") // DexFile : seul moyen de lister les classes d'un APK, comme le fait AndroidX Test.

package fr.partitions.lecteur.essai

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dalvik.system.DexFile
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Toutes les classes de l'appli et du noyau s'initialisent sur ce vrai Android ([InitialisationClasses], §12.12). */
@RunWith(AndroidJUnit4::class)
class InitialisationClassesReelTest {
    private val cible = InstrumentationRegistry.getInstrumentation().targetContext
    private val chargeur = javaClass.classLoader!!

    /** Les classes du projet, lues dans les DEX de l'APK de l'appli. */
    private fun classesDuProjet(): List<String> {
        val dex = DexFile(cible.packageCodePath)
        try {
            return dex.entries().asSequence().filter { it.startsWith("fr.partitions.") }.toList()
        } finally {
            dex.close()
        }
    }

    @Test
    fun toutes_les_classes_de_l_appli_et_du_noyau_s_initialisent() {
        val noms = classesDuProjet()
        // Une liste vide ou tronquée passerait sans rien vérifier.
        assertTrue("classes de l'appli trouvées : ${noms.size}", noms.count { it.startsWith("fr.partitions.lecteur.") } > 1000)
        assertTrue("classes du noyau trouvées", noms.count { it.startsWith("fr.partitions.noyau.") } > 150)
        for (temoin in listOf("fr.partitions.noyau.perimetre.Correspondance", "fr.partitions.lecteur.aide.MarkdownAide")) {
            assertTrue("$temoin absente de la liste", temoin in noms)
        }
        val echecs = InitialisationClasses.echecs(noms, chargeur)
        assertTrue("${echecs.size} classes sur ${noms.size} ne s'initialisent pas :\n${echecs.joinToString("\n")}", echecs.isEmpty())
    }

    @Test
    fun une_expression_refusee_par_android_est_vue() {
        assertEquals(2, InitialisationClasses.echecs(listOf(ClasseQuiEchoue::class.java.name, MotifRefuseParAndroid::class.java.name), chargeur).size)
    }
}

/** Le défaut d'origine : accepté par la JVM, refusé par Android. */
object MotifRefuseParAndroid {
    val motif = Regex("(?U)\\d+")
}
