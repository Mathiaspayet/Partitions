package fr.partitions.lecteur.integration

import org.junit.Assert.assertTrue
import java.io.File
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.util.concurrent.TimeUnit

/**
 * Un vrai serveur Partitions jetable, lancé par `ci/serveur_de_test.sh` (base neuve dans un dossier
 * temporaire, données de démonstration, codes d'appairage connus pour le compte « camille »), et, si
 * on le demande, son worker (analyse et validation des imports, comme le conteneur « worker » du NAS).
 *
 * Pour les essais `integration/` seulement (`-Pintegration`) : si le serveur ne démarre pas, l'essai
 * échoue (jamais sauté). [arreter] arrête tout et efface le dossier jetable.
 */
class ServeurDeTest private constructor(val codes: List<String>, avecWorker: Boolean) {
    private val dossier: File = Files.createTempDirectory("partitions-integration-appli").toFile()
    private val dossierServeur = File(dossier, "serveur").apply { mkdirs() }
    val port: Int = ServerSocket(0).use { it.localPort }
    val adresse: String get() = "http://127.0.0.1:$port"
    private val journalServeur = File(dossier, "serveur.log")
    private val journalWorker = File(dossier, "worker.log")
    private val serveur: Process
    private var worker: Process? = null

    init {
        serveur = environnement(ProcessBuilder(listOf("bash", script.absolutePath, port.toString()) + codes))
            .redirectErrorStream(true).redirectOutput(journalServeur).start()
        attendrePort()
        if (avecWorker) {
            worker = environnement(ProcessBuilder("bash", script.absolutePath, "--worker"))
                .redirectErrorStream(true).redirectOutput(journalWorker).start()
        }
    }

    private fun environnement(pb: ProcessBuilder) = pb.apply {
        environment()["DOSSIER"] = dossierServeur.absolutePath
        environment()["PYTHON"] = python
        System.getProperty("partitions.serveur")?.let { environment()["SERVEUR"] = it }
    }

    private fun attendrePort() {
        val limite = System.nanoTime() + TimeUnit.SECONDS.toNanos(120)
        while (true) {
            val pret = try {
                Socket().use { it.connect(InetSocketAddress("127.0.0.1", port), 500) }
                true
            } catch (_: java.io.IOException) {
                false
            }
            if (pret) return
            if (!serveur.isAlive || System.nanoTime() > limite) {
                serveur.destroy()
                throw AssertionError("Le serveur de test n'a pas démarré :\n" + journalServeur.readText().takeLast(4000))
            }
            Thread.sleep(250)
        }
    }

    /** Les dernières lignes du journal du serveur (requêtes reçues, erreurs). */
    fun journalDuServeur(): String = journalServeur.readText().takeLast(3000)

    /** Les dernières lignes du journal du worker (pour comprendre un échec). */
    fun journalDuWorker(): String = if (journalWorker.isFile) journalWorker.readText().takeLast(4000) else "(pas de worker)"

    /** Vérifie que le worker tourne toujours (sinon l'essai échoue avec son journal). */
    fun verifierWorker() {
        val w = worker ?: return
        if (!w.isAlive) throw AssertionError("Le worker de test s'est arrêté :\n" + journalDuWorker())
    }

    /** Du code Python dans la base du serveur (vérifications, révocation…). Renvoie la dernière ligne affichée. */
    fun python(code: String): String {
        val p = environnement(ProcessBuilder("bash", script.absolutePath, "--python", code)).redirectErrorStream(true).start()
        val sortie = p.inputStream.bufferedReader().readText()
        assertTrue("python a échoué : $sortie", p.waitFor(120, TimeUnit.SECONDS) && p.exitValue() == 0)
        return sortie.trim().lines().last()
    }

    fun arreter() {
        for (p in listOfNotNull(worker, serveur)) {
            p.destroy()
            if (!p.waitFor(10, TimeUnit.SECONDS)) p.destroyForcibly()
        }
        dossier.deleteRecursively() // dossier jetable de l'essai
    }

    companion object {
        val depotGit = File(System.getProperty("partitions.depot") ?: error("propriété partitions.depot absente (lancer avec -Pintegration)"))
        private val script get() = File(depotGit, "ci/serveur_de_test.sh")

        /** L'interpréteur Python du serveur (`-Ppython=…`). */
        val python: String = System.getProperty("partitions.python") ?: "python3"

        fun demarrer(codes: List<String>, avecWorker: Boolean = false) = ServeurDeTest(codes, avecWorker)
    }
}
