// Projet Gradle de l'appli Partitions (architecture §12.1).
// Dépôts : Google (limité aux groupes Android), Maven Central, et le dépôt Onyx Boox réservé au seul
// groupe com.onyx.android.sdk (exclusiveContent : aucune autre bibliothèque ne peut venir de là).
pluginManagement {
    repositories {
        google {
            content {
                includeGroupByRegex("com\\.android.*")
                includeGroupByRegex("com\\.google.*")
                includeGroupByRegex("androidx.*")
            }
        }
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google {
            content {
                includeGroupByRegex("com\\.android.*")
                includeGroupByRegex("com\\.google.*")
                includeGroupByRegex("androidx.*")
            }
        }
        // Robolectric seulement (outil de test, jamais dans l'APK) : le miroir de Maven Central hébergé par Google, mêmes
        // fichiers. En direct, Maven Central refuse souvent ces gros fichiers (220 Mo pour l'un) aux machines de GitHub,
        // « 429 Too Many Requests », et le contrôle échouait avant le premier test. Ce que le miroir n'a pas vient de
        // Maven Central, juste après.
        maven("https://maven-central.storage-download.googleapis.com/maven2/") {
            name = "MiroirRobolectric"
            content { includeGroup("org.robolectric") }
        }
        mavenCentral()
        // Onyx Boox SDK (stylet basse latence). Le serveur n'offre que DHE-RSA avec une clé DH de 1024 bits :
        // accepté par le JDK 21 (jdk.tls.disabledAlgorithms = "DH keySize < 1024"), refusé par curl/OpenSSL 3 en SECLEVEL 2.
        exclusiveContent {
            forRepository {
                maven("https://repo.boox.com/repository/maven-public/") { name = "OnyxBoox" }
            }
            filter { includeGroup("com.onyx.android.sdk") }
        }
    }
}

rootProject.name = "partitions"

// noyau : Kotlin pur (JVM), règles, modèles, client API et moteur de synchro (§12.2).
include(":noyau")

// app : l'appli Android elle-même. Elle n'est incluse que si son dossier existe, pour que le noyau se
// construise et se teste seul en attendant.
if (file("app/build.gradle.kts").exists()) {
    include(":app")
}
