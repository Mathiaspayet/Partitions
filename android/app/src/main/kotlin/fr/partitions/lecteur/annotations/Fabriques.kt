package fr.partitions.lecteur.annotations

import android.os.Build
import android.view.View
import com.onyx.android.sdk.api.device.epd.EpdController
import com.onyx.android.sdk.api.device.epd.UpdateMode
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.Appareil
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.SaisieEncre

/** La saisie au stylet qui convient à l'appareil (§12.8). */
enum class TypeSaisie {
    /** Liseuses Onyx Boox : SDK Onyx (tracé direct sur l'écran e-ink, latence minimale). */
    ONYX,

    /** Tous les autres appareils : Jetpack Ink (androidx.ink). */
    JETPACK_INK,
}

/**
 * Choix de la saisie au stylet et du nettoyage e-ink selon l'appareil (§12.8, §12.9). C'est le seul
 * endroit qui décide d'utiliser le SDK Onyx : il n'est jamais créé ailleurs, ni dans les tests
 * Robolectric (qui passent par [typeSaisie] et par les classes elles-mêmes, avec des faux).
 */
object Fabriques {
    /** Onyx si le fabricant (ou la marque) est ONYX, casse indifférente ; Jetpack Ink sinon. */
    fun typeSaisie(fabricant: String? = Build.MANUFACTURER, marque: String? = Build.BRAND): TypeSaisie =
        if (Appareil.estOnyx(fabricant, marque)) TypeSaisie.ONYX else TypeSaisie.JETPACK_INK

    /** Une saisie au stylet pour un écran de lecture. */
    fun saisie(conteneur: Conteneur, type: TypeSaisie = typeSaisie()): SaisieEncre {
        val service = ServiceAnnotations.de(conteneur)
        val styletSeulement = { conteneur.reglagesActuels.value.styletSeulement }
        return when (type) {
            TypeSaisie.ONYX -> SaisieOnyx(styletSeulement, service::styleEncre, service.stylet)
            TypeSaisie.JETPACK_INK -> SaisieJetpackInk(styletSeulement, service::styleEncre, stylet = service.stylet)
        }
    }

    /**
     * Le nettoyage de l'écran : il suit le profil d'écran du moment (classique : rien ; e-ink : Onyx ou
     * générique). `onyx` faux : jamais le SDK Onyx (tests).
     */
    fun rafraichisseur(conteneur: Conteneur, onyx: Boolean = Appareil.estOnyx()): Rafraichisseur {
        val toutesLesN = { conteneur.reglagesActuels.value.nettoyageEinkPages }
        return RafraichisseurSelonProfil(
            reglages = { conteneur.reglagesActuels.value },
            onyx = if (onyx) RafraichisseurOnyx(toutesLesN, ::invaliderOnyx) else null,
            generique = RafraichisseurEinkGenerique(toutesLesN),
        )
    }

    /** Rafraîchissement complet d'une liseuse Onyx (seul appel au SDK pour le nettoyage). */
    private fun invaliderOnyx(vue: View) {
        EpdController.invalidate(vue, UpdateMode.GC)
    }
}
