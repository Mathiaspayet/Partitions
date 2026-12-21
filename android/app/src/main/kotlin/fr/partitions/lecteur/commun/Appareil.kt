package fr.partitions.lecteur.commun

import android.os.Build
import fr.partitions.lecteur.reglages.ProfilEcran

/** Ce qu'on sait de l'appareil (fabricant), pour les choix du §12.8 et du §12.9. */
object Appareil {
    private val LISEUSES = setOf("onyx", "bigme", "meebook")

    fun estOnyx(fabricant: String? = Build.MANUFACTURER, marque: String? = Build.BRAND): Boolean =
        fabricant.equals("ONYX", ignoreCase = true) || marque.equals("ONYX", ignoreCase = true)

    fun estLiseuse(fabricant: String? = Build.MANUFACTURER): Boolean = fabricant?.lowercase() in LISEUSES

    /** Présélection du premier lancement (« Est-ce une liseuse ? »), toujours modifiable. */
    fun profilPropose(fabricant: String? = Build.MANUFACTURER): ProfilEcran =
        if (estLiseuse(fabricant)) ProfilEcran.EINK else ProfilEcran.CLASSIQUE

    /** Nom proposé pour la tablette à l'appairage (« Onyx Tab Ultra C »). */
    fun modele(): String = listOf(Build.MANUFACTURER, Build.MODEL).filter { !it.isNullOrBlank() }.joinToString(" ")
}
