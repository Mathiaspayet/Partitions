package fr.partitions.lecteur.maj

import android.app.PendingIntent
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.synchro.OrchestrateurSynchro
import fr.partitions.noyau.reseau.ClientApi
import fr.partitions.noyau.reseau.ErreurApi
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.IssueSynchro
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.nio.file.FileAlreadyExistsException
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption

/**
 * La mise à jour de l'appli (§12.11, cahier S6).
 *
 * 1. À chaque synchro, `GET /api/v1/application` : si le NAS a une version plus récente que
 *    `BuildConfig.VERSION_CODE`, l'APK est téléchargé dans `filesDir/maj/partitions-<code>.apk` (reprise
 *    par `Range`, SHA-256 vérifié : c'est le [Telechargeur] du noyau).
 * 2. Le bandeau « Mise à jour disponible » apparaît dans la Bibliothèque seulement ([disponible]).
 * 3. [installer] : d'abord la file d'envoi part au NAS (sinon, pas d'installation, et on dit pourquoi) ;
 *    puis l'autorisation « sources inconnues » si besoin ; puis PackageInstaller.
 *
 * L'APK est signé avec la même clé à chaque version : la mise à jour garde la base locale, donc les
 * annotations, même celles pas encore envoyées.
 */
class MiseAJour(
    private val conteneur: Conteneur,
    private val client: () -> ClientApi,
    private val orchestrateur: OrchestrateurSynchro,
    private val placeLibre: () -> Long = { conteneur.dossiers.racine.usableSpace },
    private val reseauFacture: () -> Boolean = { false },
    private val lier: (lien: Path, existant: Path) -> Unit = { lien, existant -> Files.createLink(lien, existant) },
) {
    /** Une version prête à installer (APK vérifié sur la tablette). */
    data class VersionPrete(val versionCode: Long, val versionNom: String, val fichier: File)

    /** Ce qu'a donné un appui sur « Installer ». */
    sealed interface Installation {
        /** PackageInstaller a la main (Android peut demander une confirmation). */
        data object Lancee : Installation

        /** L'autorisation « Installer des applis inconnues » est à donner (réglages ouverts). */
        data object AutorisationDemandee : Installation

        /** Rien n'a été installé ; `message` dit pourquoi et quoi faire. */
        data class Refusee(val message: String) : Installation
    }

    private val etatDisponible = MutableStateFlow<VersionPrete?>(null)

    /** La version prête à installer, ou null. */
    val disponible: StateFlow<VersionPrete?> = etatDisponible.asStateFlow()

    /** Une version plus récente que l'appli n'a pas téléchargée : on est en données mobiles. */
    data class VersionEnAttente(val versionNom: String, val taille: Long)

    private val etatEnAttente = MutableStateFlow<VersionEnAttente?>(null)

    /** La version qui attend le Wi-Fi (ou « Télécharger maintenant »), ou null. */
    val enAttenteDeWifi: StateFlow<VersionEnAttente?> = etatEnAttente.asStateFlow()

    private val etatMessage = MutableStateFlow<String?>(null)

    /** Le dernier message à montrer sur l'écran de mise à jour (échec d'installation…). */
    val message: StateFlow<String?> = etatMessage.asStateFlow()

    private val dossier get() = conteneur.dossiers.maj

    private fun fichierVersion(code: Long) = File(dossier, "$PREFIXE$code.apk")

    private fun codeDe(fichier: File): Long? =
        fichier.name.takeIf { it.startsWith(PREFIXE) && it.endsWith(".apk") }?.removePrefix(PREFIXE)?.removeSuffix(".apk")?.toLongOrNull()

    /**
     * Au démarrage : un APK déjà vérifié pour une version plus récente ? Les APK des versions déjà
     * installées (fichiers temporaires de l'appli, liste fermée du §3.6) sont retirés.
     */
    fun relire() {
        val fichiers = dossier.listFiles().orEmpty()
        val prets = fichiers.mapNotNull { f -> codeDe(f)?.let { it to f } }
        prets.filter { it.first <= conteneur.versionCode }.forEach { (code, f) ->
            f.delete()
            File(dossier, "$PREFIXE$code.nom").delete()
        }
        val meilleur = prets.filter { it.first > conteneur.versionCode }.maxByOrNull { it.first }
        etatDisponible.value = meilleur?.let { (code, f) -> VersionPrete(code, nomDe(code), f) }
    }

    private fun nomDe(code: Long): String = runCatching { File(dossier, "$PREFIXE$code.nom").readText().trim() }.getOrDefault("").ifEmpty { code.toString() }

    /**
     * Après une synchro : une version plus récente sur le NAS ? La télécharger (avec reprise). En données
     * mobiles, si « Télécharger aussi en 4G et 5G » est coupé, elle attend le Wi-Fi ([enAttenteDeWifi]),
     * sauf `memeFacture` : « Télécharger maintenant ».
     */
    suspend fun verifier(memeFacture: Boolean = false) = withContext(conteneur.io) {
        if (conteneur.etatScene.enScene) return@withContext
        val c = client()
        val version = try {
            c.application()
        } catch (e: ErreurApi) {
            if (e.statut != 404) conteneur.depot.journal("attention", "Version de l'appli sur le NAS illisible (${e.statut}, ${e.code}).")
            null
        } catch (e: IOException) {
            null
        } ?: return@withContext
        etatEnAttente.value = null
        if (version.versionCode <= conteneur.versionCode) {
            relire()
            return@withContext
        }
        dossier.mkdirs()
        val final = fichierVersion(version.versionCode)
        if (!final.isFile && !memeFacture && !conteneur.reglages.actuels().telechargerEnMobile && reseauFacture()) {
            etatEnAttente.value = VersionEnAttente(version.versionNom, version.taille)
            return@withContext
        }
        if (!final.isFile) {
            val telechargeur = Telechargeur(dossier, c, placeLibre, extension = "apk")
            val issue = try {
                telechargeur.telecharger(version.sha256, version.taille, CHEMIN_APK)
            } catch (e: ErreurApi) {
                conteneur.depot.journal("attention", "Téléchargement de la mise à jour refusé (${e.statut}, ${e.code}).")
                return@withContext
            }
            when (issue) {
                is Telechargeur.Issue.Pret -> poser(issue.fichier, final)
                is Telechargeur.Issue.PlaceInsuffisante -> conteneur.depot.journal("attention", "Mise à jour : ${issue.message}")
                Telechargeur.Issue.Abime -> conteneur.depot.journal("erreur", "Mise à jour : APK abîmé sur le NAS (empreinte fausse).")
                else -> Unit // coupure, NAS occupé… : reprise à la prochaine synchro
            }
        }
        if (final.isFile) {
            try {
                File(dossier, "$PREFIXE${version.versionCode}.nom").writeText(version.versionNom)
            } catch (e: IOException) {
                // Sans ce petit fichier, l'écran montre le numéro de version au lieu de son nom.
            }
            relire()
        }
    }

    /**
     * L'APK vérifié (nommé par son empreinte) prend son nom de version : par lien dur (jamais d'écrasement),
     * sinon d'un seul coup. Android refuse les liens durs aux applis, c'est donc la seconde voie qui sert sur
     * une tablette. Jamais de copie : coupée en route, elle laisserait un APK tronqué pris pour un bon.
     */
    private fun poser(verifie: File, final: File) {
        try {
            lier(final.toPath(), verifie.toPath())
        } catch (e: FileAlreadyExistsException) {
            // Déjà là.
        } catch (e: IOException) {
            if (!final.exists()) Files.move(verifie.toPath(), final.toPath(), StandardCopyOption.ATOMIC_MOVE)
        } catch (e: UnsupportedOperationException) {
            if (!final.exists()) Files.move(verifie.toPath(), final.toPath(), StandardCopyOption.ATOMIC_MOVE)
        }
        if (final.isFile) verifie.delete()
    }

    /**
     * « Installer la mise à jour » (hors scène, depuis la Bibliothèque). `contexte` : l'activité (pour
     * ouvrir les réglages d'Android si l'autorisation manque).
     */
    suspend fun installer(contexte: Context): Installation {
        if (conteneur.etatScene.enScene) return Installation.Refusee(TEXTE_SCENE)
        val version = disponible.value ?: return Installation.Refusee(TEXTE_RIEN)
        // 1. Les modifications de la tablette partent d'abord au NAS.
        val envoi = orchestrateur.envoyerFile()
        if (envoi.issue != IssueSynchro.TERMINEE) {
            conteneur.journal("attention", "Mise à jour reportée : envoi de la file impossible (${envoi.issue}).")
            val action = if (envoi.issue == IssueSynchro.JETON_REFUSE) TEXTE_FILE_REAPPAIRER else TEXTE_FILE_ACTION
            return Installation.Refusee("$TEXTE_FILE $action").also { etatMessage.value = it.message }
        }
        // 2. L'autorisation d'installer des applis venues d'ailleurs que du Play Store.
        val pm = contexte.packageManager
        if (!pm.canRequestPackageInstalls()) {
            val reglages = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${contexte.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            try {
                contexte.startActivity(reglages)
            } catch (e: ActivityNotFoundException) {
                conteneur.journal("attention", "Réglage « Installer des applis inconnues » introuvable sur cette tablette.")
            }
            etatMessage.value = TEXTE_AUTORISATION
            return Installation.AutorisationDemandee
        }
        // 3. PackageInstaller : la session reçoit l'APK, puis le résultat arrive au RecepteurInstallation.
        return try {
            withContext(conteneur.io) { lancerSession(contexte, version.fichier) }
            etatMessage.value = TEXTE_EN_COURS
            conteneur.journal("info", "Installation de la version ${version.versionNom} lancée.")
            Installation.Lancee
        } catch (e: Exception) {
            conteneur.journal("erreur", "Installation impossible : ${e.javaClass.simpleName} ${e.message}")
            Installation.Refusee(TEXTE_ECHEC).also { etatMessage.value = it.message }
        }
    }

    private fun lancerSession(contexte: Context, apk: File) {
        val installateur = contexte.packageManager.packageInstaller
        val parametres = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(contexte.packageName)
            setSize(apk.length())
            // Android 12 et plus : sans confirmation si possible (au mieux ; sinon Android la demande).
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = installateur.createSession(parametres)
        installateur.openSession(id).use { session ->
            session.openWrite("partitions.apk", 0, apk.length()).use { sortie ->
                apk.inputStream().use { it.copyTo(sortie) }
                session.fsync(sortie)
            }
            val retour = Intent(contexte, RecepteurInstallation::class.java).setAction(RecepteurInstallation.ACTION).setPackage(contexte.packageName)
            val attente = PendingIntent.getBroadcast(contexte, id, retour, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
            session.commit(attente.intentSender)
        }
    }

    /** Résultat rapporté par le [RecepteurInstallation]. */
    fun noterResultat(message: String?) {
        etatMessage.value = message
    }

    companion object {
        const val PREFIXE = "partitions-"
        const val CHEMIN_APK = "/application/partitions.apk"

        const val TEXTE_SCENE = "Pas de mise à jour en mode scène. Sortez du mode scène pour l'installer."
        const val TEXTE_RIEN = "Aucune mise à jour n'est prête sur la tablette. Elle sera téléchargée à la prochaine synchronisation."
        const val TEXTE_FILE = "La mise à jour attend : les modifications de la tablette doivent d'abord partir au NAS, et l'envoi n'a pas abouti."
        const val TEXTE_FILE_ACTION = "Réessayez quand la tablette a du réseau (Wi-Fi ou 4G) et que le NAS est allumé."
        const val TEXTE_FILE_REAPPAIRER = "Reliez d'abord la tablette au NAS (Synchronisation, « Relier de nouveau »), puis réessayez."
        const val TEXTE_AUTORISATION =
            "Android doit autoriser Partitions à installer sa mise à jour. Dans l'écran qui s'ouvre, activez « Autoriser cette source », puis revenez et touchez de nouveau « Installer »."
        const val TEXTE_EN_COURS = "Installation en cours. L'appli va redémarrer d'elle-même ; vos partitions et annotations restent."
        const val TEXTE_ECHEC = "L'installation n'a pas pu démarrer. Réessayez ; si ça recommence, mettez l'appli à jour depuis la page Tablettes du site."
    }
}
