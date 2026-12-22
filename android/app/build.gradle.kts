// Appli Android « Partitions » (architecture §12). Lecteur hors ligne pour tablettes classiques et
// liseuses e-ink : Compose, Room, DataStore, WorkManager, PdfRenderer, stylet Onyx ou Jetpack Ink.
//
// Contrat d'environnement avec la CI (§12.1), tout est facultatif en local :
//   ANDROID_KEYSTORE_FICHIER, ANDROID_KEYSTORE_MDP, ANDROID_CLE_ALIAS, ANDROID_CLE_MDP : clé de publication ;
//   PARTITIONS_VERSION_CODE (numéro d'exécution de ci.yml), PARTITIONS_VERSION_NOM (AAAA.MM.JJ-sha7).
// Propriété Gradle « -PessaiAppliPubliee » : l'APK release garde en plus l'architecture de l'émulateur
// (x86_64). Seul le job CI « Appli publiée sur émulateur » l'utilise, jamais pour l'APK livré (§12.12).
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    alias(libs.plugins.android.application)
    // AGP 9 intègre Kotlin : on n'applique PAS org.jetbrains.kotlin.android.
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
    alias(libs.plugins.room)
    alias(libs.plugins.roborazzi)
}

// --- Version et signature : lues dans l'environnement (rien de secret dans le dépôt) ---
val versionCodeCi: Int = providers.environmentVariable("PARTITIONS_VERSION_CODE").orNull?.toIntOrNull() ?: 1
val versionNomCi: String = providers.environmentVariable("PARTITIONS_VERSION_NOM").orNull ?: "local"
val fichierCle: String? = providers.environmentVariable("ANDROID_KEYSTORE_FICHIER").orNull?.takeIf { it.isNotBlank() }
val signatureDisponible = fichierCle != null

// Dossiers partagés du dépôt (hors android/) : contrats (vecteurs de test, PDF d'essai) et aide intégrée.
val dossierDepot = rootProject.layout.projectDirectory.dir("..")
val dossierContrats = dossierDepot.dir("contrats")
val dossierAide = dossierDepot.dir("aide")
// Essai contre un vrai serveur Django (ci/serveur_de_test.sh) : seulement avec « -Pintegration ».
val avecIntegration = providers.gradleProperty("integration").isPresent
// Essai de l'appli publiée sur émulateur (ci/essai_appli_publiee.py) : seulement avec « -PessaiAppliPubliee ».
val essaiAppliPubliee = providers.gradleProperty("essaiAppliPubliee").isPresent

android {
    namespace = "fr.partitions.lecteur"
    // compileSdk 37.2 obligatoire (Compose BOM 2026.12, core 1.20, lifecycle 2.11, navigation 2.10,
    // OkHttp 5.5) ; targetSdk reste 36 (§12.1).
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "fr.partitions.lecteur"
        minSdk = 28
        targetSdk = 36
        versionCode = versionCodeCi
        versionName = versionNomCi
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Tablettes et liseuses : processeurs ARM. Le stylet Onyx n'existe qu'en arm64-v8a.
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }

    signingConfigs {
        if (signatureDisponible) {
            create("publication") {
                storeFile = file(fichierCle!!)
                storePassword = providers.environmentVariable("ANDROID_KEYSTORE_MDP").orNull
                keyAlias = providers.environmentVariable("ANDROID_CLE_ALIAS").orNull
                keyPassword = providers.environmentVariable("ANDROID_CLE_MDP").orNull
                // minSdk 28 : la signature v2 suffit (v1 inutile, v3 gardée par défaut).
                enableV1Signing = false
                enableV2Signing = true
            }
        }
    }

    buildTypes {
        debug {
            // Une appli d'essai s'installe à côté de la vraie, sans jamais la remplacer.
            applicationIdSuffix = ".essai"
            // Les tests sur émulateur de la CI tournent sur un émulateur x86_64 (§12.12) : l'APK de
            // debug garde aussi cette architecture. L'APK publié (release) reste ARM seulement.
            ndk { abiFilters += listOf("x86_64") }
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (signatureDisponible) signingConfig = signingConfigs.getByName("publication")
            // L'APK livré reste ARM seulement ; l'essai du même APK sur l'émulateur de la CI a besoin de
            // x86_64. Rien d'autre ne change : mêmes règles R8, même compactage, même identifiant.
            if (essaiAppliPubliee) ndk { abiFilters += listOf("x86_64") }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        // BuildConfig.VERSION_CODE sert à la mise à jour de l'appli (§12.11). Jamais d'adresse dedans.
        buildConfig = true
    }

    sourceSets {
        // Tests sur appareil : les PDF d'essai et leurs rendus de référence (§12.12), et les schémas
        // Room pour MigrationTestHelper.
        getByName("androidTest") {
            assets.directories.add(dossierContrats.dir("pdf").asFile.absolutePath)
            assets.directories.add(layout.projectDirectory.dir("schemas").asFile.absolutePath)
        }
    }

    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            all { test ->
                test.maxHeapSize = "3g"
                test.systemProperty("robolectric.graphicsMode", "NATIVE")
                test.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
                // Les contrats partagés (PDF d'essai, rendus, scénarios de synchro) sont lus dans le dépôt.
                test.systemProperty("partitions.contrats", dossierContrats.asFile.absolutePath)
                test.systemProperty("partitions.aide", dossierAide.asFile.absolutePath)
                test.inputs.dir(dossierContrats).withPropertyName("contrats").withPathSensitivity(PathSensitivity.RELATIVE)
                // Essai de bout en bout contre un vrai serveur Django (ci/serveur_de_test.sh), comme dans
                // le noyau : seulement avec « -Pintegration » ; sinon les tests `integration/` sont écartés.
                if (avecIntegration) {
                    test.systemProperty("partitions.integration", "1")
                    test.systemProperty("partitions.depot", dossierDepot.asFile.absolutePath)
                    providers.gradleProperty("python").orNull?.let { test.systemProperty("partitions.python", it) }
                    providers.gradleProperty("serveur").orNull?.let { test.systemProperty("partitions.serveur", it) }
                    test.environment("LC_ALL", "C.UTF-8")
                    test.outputs.upToDateWhen { false }
                } else {
                    test.exclude("**/integration/**")
                }
            }
        }
    }

    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "/META-INF/LICENSE*", "/META-INF/NOTICE*")
        // onyxsdk-pen et onyxsdk-pennative embarquent chacun lib/arm64-v8a/libc++_shared.so.
        jniLibs.pickFirsts += "lib/*/libc++_shared.so"
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

room3 {
    // Schémas exportés et versionnés (§12.4) : une Migration explicite par version, testée.
    schemaDirectory("$projectDir/schemas")
}

roborazzi {
    outputDir.set(file("src/test/screenshots"))
}

// --- Aide intégrée : ../aide/*.md copiés dans les assets, sous assets/aide/ ---
abstract class CopierAide : DefaultTask() {
    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val sources: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val sortie: DirectoryProperty

    @TaskAction
    fun copier() {
        val racine = sortie.get().asFile
        racine.deleteRecursively()
        val dossier = File(racine, "aide").apply { mkdirs() }
        sources.files.filter { it.isFile && it.name.endsWith(".md") }.forEach { it.copyTo(File(dossier, it.name), overwrite = true) }
    }
}

val copierAide = tasks.register<CopierAide>("copierAide") {
    sources.from(dossierAide.asFileTree.matching { include("*.md") })
    sortie.set(layout.buildDirectory.dir("generated/aide"))
}

androidComponents {
    onVariants { variante ->
        variante.sources.assets?.addGeneratedSourceDirectory(copierAide, CopierAide::sortie)
    }
}

// --- Dessin des annotations (module annotations, §5.5) : ../contrats/symboles/*.svg et la police
// ../contrats/polices/NotoSans-Regular.ttf copiés tels quels dans les assets, sous assets/contrats/ :
// une seule source pour la tablette, le lecteur web et l'export PDF. ---
abstract class CopierDessins : DefaultTask() {
    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val symboles: ConfigurableFileCollection

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val polices: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val sortie: DirectoryProperty

    @TaskAction
    fun copier() {
        val racine = sortie.get().asFile
        racine.deleteRecursively()
        val dossierSymboles = File(racine, "contrats/symboles").apply { mkdirs() }
        symboles.files.filter { it.isFile }.forEach { it.copyTo(File(dossierSymboles, it.name), overwrite = true) }
        val dossierPolices = File(racine, "contrats/polices").apply { mkdirs() }
        polices.files.filter { it.isFile }.forEach { it.copyTo(File(dossierPolices, it.name), overwrite = true) }
    }
}

val copierDessins = tasks.register<CopierDessins>("copierDessins") {
    symboles.from(dossierContrats.dir("symboles").asFileTree.matching { include("*.svg") })
    polices.from(dossierContrats.dir("polices").asFileTree.matching { include("NotoSans-Regular.ttf") })
    sortie.set(layout.buildDirectory.dir("generated/dessins"))
}

androidComponents {
    onVariants { variante ->
        variante.sources.assets?.addGeneratedSourceDirectory(copierDessins, CopierDessins::sortie)
    }
}

// --- Robolectric hors ligne : son jar android-all est résolu par Gradle (cache, reprises) ---
val robolectricAndroidAll: Configuration = configurations.create("robolectricAndroidAll") { isTransitive = false }

tasks.withType<Test>().configureEach {
    val jars: FileCollection = robolectricAndroidAll
    inputs.files(jars).withPropertyName("robolectricAndroidAll").withNormalizer(ClasspathNormalizer::class)
    jvmArgumentProviders += CommandLineArgumentProvider {
        listOf(
            "-Drobolectric.offline=true",
            "-Drobolectric.dependency.dir=${jars.singleFile.parentFile.absolutePath}",
        )
    }
}

// onyxsdk-base tire deux AAR jamais publiés sur Maven Central et inutiles au stylet : exclus.
configurations.configureEach {
    exclude(group = "com.tencent", module = "mmkv")
    exclude(group = "pub.devrel", module = "easypermissions")
}

// Les scénarios de synchro du noyau (ScenariosTablettesTest, ServeurSimule) sont rejoués contre Room
// (DepotRoom) : les classes de test du noyau sont mises dans un jar (Android ne lit pas un dossier de
// classes comme dépendance) et ajoutées aux tests de l'appli.
val jarTestsNoyau = tasks.register<Jar>("jarTestsNoyau") {
    dependsOn(":noyau:testClasses")
    from(project(":noyau").layout.buildDirectory.dir("classes/kotlin/test"))
    archiveFileName.set("noyau-tests.jar")
    destinationDirectory.set(layout.buildDirectory.dir("noyau-tests"))
}
val classesTestNoyau = files(jarTestsNoyau)

dependencies {
    implementation(project(":noyau"))

    implementation(libs.androidx.core.ktx)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.process)
    implementation(libs.androidx.navigation.compose)

    implementation(libs.androidx.room.runtime)
    ksp(libs.androidx.room.compiler)
    implementation(libs.androidx.work.runtime.ktx)
    implementation(libs.androidx.datastore.preferences)

    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.okhttp)

    implementation(libs.bundles.camerax)
    implementation(libs.mlkit.barcode.scanning)
    implementation(libs.mlkit.face.detection)
    implementation(libs.mlkit.document.scanner)
    implementation(libs.play.services.base)
    implementation(libs.bundles.ink)
    implementation(libs.hiddenapibypass)
    implementation(libs.bundles.onyx)

    debugImplementation(libs.androidx.compose.ui.tooling)
    debugImplementation(libs.androidx.compose.ui.test.manifest)

    testImplementation(libs.bundles.robolectric.tests)
    testImplementation(platform(libs.androidx.compose.bom))
    testImplementation(libs.androidx.compose.ui.test.junit4)
    testImplementation(libs.bundles.roborazzi)
    testImplementation(libs.androidx.room.testing)
    testImplementation(libs.androidx.work.testing)
    testImplementation(classesTestNoyau)
    testImplementation(libs.okhttp.mockwebserver)
    robolectricAndroidAll(libs.robolectric.androidall.sdk36)

    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.core)
    androidTestImplementation(libs.androidx.test.ext.junit)
    androidTestImplementation(libs.junit)
    androidTestImplementation(libs.androidx.room.testing)
    androidTestImplementation(libs.kotlinx.coroutines.test)
}
