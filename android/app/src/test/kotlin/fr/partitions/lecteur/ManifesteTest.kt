package fr.partitions.lecteur

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.FeatureInfo
import android.content.pm.PackageManager
import android.net.Uri
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Le manifeste fusionné (avec les bibliothèques) respecte §12.1 et la règle d'or 6. */
@RunWith(AndroidJUnit4::class)
class ManifesteTest {
    private val contexte = ApplicationProvider.getApplicationContext<Context>()
    private val pm = contexte.packageManager

    @Test
    fun `permissions voulues, et aucune de celles du SDK Onyx`() {
        val permissions = pm.getPackageInfo(contexte.packageName, PackageManager.GET_PERMISSIONS).requestedPermissions!!.toSet()
        for (p in listOf("INTERNET", "ACCESS_NETWORK_STATE", "CAMERA", "REQUEST_INSTALL_PACKAGES", "ACCESS_NOTIFICATION_POLICY", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS")) {
            assertTrue(p, "android.permission.$p" in permissions)
        }
        for (p in listOf("READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE", "SYSTEM_ALERT_WINDOW", "DUMP", "CHANGE_WIFI_STATE", "BLUETOOTH")) {
            assertFalse(p, "android.permission.$p" in permissions)
        }
    }

    @Test
    fun `rien n'empeche l'installation sur un telephone`() {
        // Un matériel exigé (stylet, grand écran…) ferait refuser l'appli par les appareils qui ne l'ont pas.
        val exiges = pm.getPackageInfo(contexte.packageName, PackageManager.GET_CONFIGURATIONS).reqFeatures.orEmpty()
            .filter { it.flags and FeatureInfo.FLAG_REQUIRED != 0 && it.name != null }
            .map { it.name }
        assertEquals(emptyList<String>(), exiges)
        // Aucune taille d'écran écartée (pas de `supports-screens` restrictif).
        val tailles = ApplicationInfo.FLAG_SUPPORTS_SMALL_SCREENS or ApplicationInfo.FLAG_SUPPORTS_NORMAL_SCREENS or
            ApplicationInfo.FLAG_SUPPORTS_LARGE_SCREENS or ApplicationInfo.FLAG_SUPPORTS_XLARGE_SCREENS
        assertEquals(tailles, contexte.applicationInfo.flags and tailles)
    }

    @Test
    fun `une seule activite, qui ne se recree pas et n'impose aucune orientation`() {
        val activites = pm.getPackageInfo(contexte.packageName, PackageManager.GET_ACTIVITIES).activities!!
            .filter { it.name.startsWith("fr.partitions") }
        assertEquals(listOf(ActivitePrincipale::class.java.name), activites.map { it.name })
        val info = pm.getActivityInfo(ComponentName(contexte, ActivitePrincipale::class.java), 0)
        val attendus = ActivityInfo.CONFIG_ORIENTATION or ActivityInfo.CONFIG_SCREEN_SIZE or ActivityInfo.CONFIG_SCREEN_LAYOUT or
            ActivityInfo.CONFIG_SMALLEST_SCREEN_SIZE or ActivityInfo.CONFIG_KEYBOARD or ActivityInfo.CONFIG_KEYBOARD_HIDDEN or
            ActivityInfo.CONFIG_NAVIGATION or ActivityInfo.CONFIG_UI_MODE or ActivityInfo.CONFIG_DENSITY
        assertEquals(attendus, info.configChanges and attendus)
        assertEquals(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED, info.screenOrientation)
    }

    @Test
    fun `partages et lien d'appairage arrivent a l'activite`() {
        fun cible(intent: Intent) = pm.queryIntentActivities(intent.setPackage(contexte.packageName), 0).map { it.activityInfo.name }
        for (type in listOf("application/pdf", "image/jpeg", "image/png", "image/heic")) {
            assertEquals(type, listOf(ActivitePrincipale::class.java.name), cible(Intent(Intent.ACTION_SEND).setType(type)))
            assertEquals(type, listOf(ActivitePrincipale::class.java.name), cible(Intent(Intent.ACTION_SEND_MULTIPLE).setType(type)))
        }
        assertTrue(cible(Intent(Intent.ACTION_SEND).setType("text/plain")).isEmpty())
        val lien = Intent(Intent.ACTION_VIEW, Uri.parse("partitions://appairer?v=1&code=ABCD2345")).addCategory(Intent.CATEGORY_BROWSABLE)
        assertEquals(listOf(ActivitePrincipale::class.java.name), cible(lien))
    }
}
