// Module « noyau » (architecture §12.2) : Kotlin pur, sans Android. Modèles de la synchro, client de
// l'API v1, moteur de synchro, règles du lecteur (navigation, géométrie, tourne-page…). Il est testé sur
// la JVM avec tous les cas de contrats/ ; l'appli (android/app) s'appuie dessus.
plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

kotlin {
    jvmToolchain(21)
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

dependencies {
    api(libs.kotlinx.serialization.json)
    api(libs.kotlinx.coroutines.core)
    api(libs.okhttp)
    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
}

// Les contrats partagés (Python ↔ Kotlin ↔ JavaScript) sont lus directement à la racine du dépôt.
val dossierContrats = rootProject.layout.projectDirectory.dir("../contrats")
val dossierDepot = rootProject.layout.projectDirectory.dir("..")
// Essai contre un vrai serveur Django (ci/serveur_de_test.sh) : seulement avec « -Pintegration ».
val avecIntegration = providers.gradleProperty("integration").isPresent

// La liste fermée des erreurs de l'API (contrats/erreurs.json) voyage dans le noyau, sous
// « contrats/erreurs.json » : l'appli affiche les mêmes messages que le site.
tasks.processResources {
    from(dossierContrats.file("erreurs.json")) { into("contrats") }
}

tasks.test {
    useJUnit()
    inputs.dir(dossierContrats).withPropertyName("contrats").withPathSensitivity(PathSensitivity.RELATIVE)
    systemProperty("partitions.contrats", dossierContrats.asFile.absolutePath)
    systemProperty("partitions.depot", dossierDepot.asFile.absolutePath)
    if (avecIntegration) {
        systemProperty("partitions.integration", "1")
        providers.gradleProperty("python").orNull?.let { systemProperty("partitions.python", it) }
        // Le dossier serveur/ à lancer (par défaut celui du dépôt).
        providers.gradleProperty("serveur").orNull?.let { systemProperty("partitions.serveur", it) }
        // Noms de fichiers accentués (« Bibliothèque ») : la JVM de test doit lire les chemins en UTF-8.
        environment("LC_ALL", "C.UTF-8")
        // L'essai d'intégration lance un vrai serveur : on ne le met jamais en cache.
        outputs.upToDateWhen { false }
    } else {
        exclude("**/integration/**")
    }
    testLogging {
        events("failed")
        showStandardStreams = false
        exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
    }
}
