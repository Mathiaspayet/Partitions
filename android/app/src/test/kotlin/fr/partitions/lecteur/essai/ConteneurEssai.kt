package fr.partitions.lecteur.essai

import android.content.Context
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.test.core.app.ApplicationProvider
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.BaseLecteur
import fr.partitions.lecteur.donnees.Dossiers
import fr.partitions.lecteur.reglages.CoffreJeton
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.Reglages
import fr.partitions.noyau.synchro.Horloges
import fr.partitions.lecteur.pdf.MoteurPdf
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import java.io.File
import java.nio.file.Files
import java.time.Instant
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/** Horloges figées des tests : le 21 décembre 2026 à 18 h (UTC). */
class HorlogesEssai(var maintenant: Instant = Instant.parse("2026-12-21T18:00:00Z")) : Horloges {
    override fun maintenant(): Instant = maintenant
    override fun ecouleMs(): Long = 60_000L
    override fun boot(): Long? = 1
}

/**
 * Un Conteneur de test : base Room en mémoire, DataStore et dossiers dans un dossier temporaire, clé
 * du jeton logicielle (pas de Keystore sous Robolectric), moteur PDF à base d'images, réseau Wi-Fi.
 * Penser à [fermer] après le test.
 */
class ConteneurEssai private constructor(val conteneur: Conteneur, private val dossier: File, private val portee: CoroutineScope) {
    fun fermer() {
        portee.cancel()
        // Un écran encore affiché peut avoir une lecture Room en cours sur un autre fil (les flux de
        // LectureBibliotheque tournent sur Dispatchers.Default) : on lui laisse le temps de finir,
        // sinon fermer la base fait échouer le test (« connection pool has been closed »).
        Thread.sleep(100)
        conteneur.base.close()
        dossier.deleteRecursively()
    }

    companion object {
        private val cleLogicielle: SecretKey by lazy { KeyGenerator.getInstance("AES").apply { init(256) }.generateKey() }

        fun creer(
            profil: ProfilEcran = ProfilEcran.CLASSIQUE,
            contexte: Context = ApplicationProvider.getApplicationContext(),
            horloges: Horloges = HorlogesEssai(),
            moteurPdf: MoteurPdf = MoteurPdfImages(),
            // Par défaut tout s'exécute sur-le-champ (Unconfined) : les tests restent déterministes.
            // L'essai de bout en bout prend les fils de la vraie appli (Main et IO), comme sur la tablette.
            fils: CoroutineDispatcher = Dispatchers.Unconfined,
            io: CoroutineDispatcher = Dispatchers.Unconfined,
        ): ConteneurEssai {
            ReseauEssai.wifi()
            val dossier = Files.createTempDirectory("partitions-essai").toFile()
            val portee = CoroutineScope(SupervisorJob() + fils)
            val magasin = PreferenceDataStoreFactory.create(scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)) {
                File(dossier, "reglages.preferences_pb")
            }
            val conteneur = Conteneur(
                contexte = contexte,
                base = BaseLecteur.enMemoire(contexte),
                reglages = Reglages(magasin, profil),
                coffre = CoffreJeton(File(dossier, "jeton.bin"), { cleLogicielle }),
                moteurPdf = moteurPdf,
                dossiers = Dossiers(File(dossier, "files")).creer(),
                horloges = horloges,
                portee = portee,
                io = io,
                versionCode = 1,
                versionNom = "essai",
            )
            return ConteneurEssai(conteneur, dossier, portee)
        }
    }
}
