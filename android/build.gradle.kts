// Racine : on déclare les plugins sans les appliquer, pour qu'ils partagent un seul classloader.
// kotlin-jvm en "apply false" force aussi la version de KGP (2.5.0) utilisée par le Kotlin intégré d'AGP 9
// (AGP 9.5.3 ne dépend que de KGP 2.2.10 au runtime).
plugins {
    alias(libs.plugins.android.application) apply false
    alias(libs.plugins.kotlin.jvm) apply false
    alias(libs.plugins.kotlin.compose) apply false
    alias(libs.plugins.kotlin.serialization) apply false
    alias(libs.plugins.ksp) apply false
    alias(libs.plugins.room) apply false
    alias(libs.plugins.roborazzi) apply false
}
