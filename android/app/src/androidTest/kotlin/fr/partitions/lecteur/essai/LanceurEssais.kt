package fr.partitions.lecteur.essai

import android.content.Context
import android.content.res.AssetManager
import android.os.Bundle
import androidx.test.runner.AndroidJUnitRunner
import java.io.File

/**
 * Le lanceur des tests sur appareil (§12.12) : celui d'AndroidX, qui trouve tout seul les tests de l'APK de
 * test, ceux du noyau compris. Avant, il copie les vecteurs de contrats/ de cet APK dans un dossier de
 * l'appareil et l'indique aux tests du noyau (propriété « partitions.contrats »), comme Gradle sur la JVM.
 */
class LanceurEssais : AndroidJUnitRunner() {
    override fun onCreate(arguments: Bundle?) {
        val dossier = targetContext.getDir("contrats-essai", Context.MODE_PRIVATE)
        dossier.deleteRecursively()
        copier(context.assets, "contrats", dossier)
        System.setProperty("partitions.contrats", dossier.absolutePath)
        super.onCreate(arguments)
    }

    private fun copier(assets: AssetManager, chemin: String, cible: File) {
        val contenu = assets.list(chemin).orEmpty()
        if (contenu.isEmpty()) {
            assets.open(chemin).use { source -> cible.outputStream().use { source.copyTo(it) } }
        } else {
            cible.mkdirs()
            for (nom in contenu) copier(assets, "$chemin/$nom", File(cible, nom))
        }
    }
}
