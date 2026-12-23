package fr.partitions.lecteur.commun

import android.graphics.RectF
import android.view.View

/** Un point saisi à l'écran, en pixels de la vue de lecture. */
data class PointEcran(val x: Float, val y: Float, val pression: Float = 1f, val temps: Long = 0L)

/** L'outil choisi dans la barre d'annotations. */
enum class OutilEncre { STYLO, SURLIGNEUR, GOMME }

/**
 * Saisie au stylet (§12.8). Implémentée par le module `annotations` : `SaisieOnyx` (SDK Onyx, tracé
 * direct sur l'écran e-ink) sur les liseuses Onyx, `SaisieJetpackInk` ailleurs. Le lecteur ne connaît
 * que cette interface ; les tests utilisent [SaisieNulle].
 *
 * - [activer] : la zone où l'on écrit (la page) et les zones à laisser au doigt (barre d'outils…) ;
 * - [desactiver] : AVANT tout tourne-page, menu ou dialogue (sur Onyx, coupe le « raw drawing ») ;
 * - [Rappel.traitTermine] : un trait fini, en pixels de la vue ; le module le passe au noyau
 *   (lissage, normalisation §5.5) puis l'écrit par EcrituresLocales. Le calque d'annotations le redessine.
 */
interface SaisieEncre {
    fun interface Rappel {
        fun traitTermine(points: List<PointEcran>, outil: OutilEncre)

        /**
         * Android a repris un trait commencé tout au bord de l'écran (hauteur `y`, pixels de la vue) : il y
         * a vu le geste « retour ». Le trait est perdu ; le suivant, au même endroit, ne doit pas l'être.
         */
        fun traitReprisParAndroid(y: Float) = Unit

        /** Un nouveau toucher commence, n'importe où dans l'écran : le « retour » d'un geste précédent ne viendra plus. */
        fun toucherPose() = Unit

        /** Deux doigts agrandissent ou déplacent la page (pixels de la vue) : ils n'écrivent rien. */
        fun pince(mouvement: MouvementPince) = Unit

        /** Les doigts de la pince se lèvent. */
        fun pinceFinie() = Unit

        /** Ce n'était pas une pince mais la main : le stylet se pose. */
        fun pinceAnnulee() = pinceFinie()

        /**
         * Le toucher qui commence est large (un pouce, ou la paume ?) et il est rendu à l'écran du dessous, en
         * « stylet seulement » : il peut agrandir la page avec un autre doigt, jamais la tourner.
         */
        fun contactLargeRendu() = Unit
    }

    /** Attache la saisie à la vue qui affiche la page (appelé par le lecteur). */
    fun attacher(vue: View, rappel: Rappel)

    fun detacher()

    fun activer(zone: RectF, exclusions: List<RectF>, outil: OutilEncre)

    fun desactiver()

    val estActive: Boolean
}

/** Saisie qui ne fait rien (tests, appareil sans stylet, mode scène). */
class SaisieNulle : SaisieEncre {
    override fun attacher(vue: View, rappel: SaisieEncre.Rappel) = Unit
    override fun detacher() = Unit
    override fun activer(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) = Unit
    override fun desactiver() = Unit
    override val estActive: Boolean = false
}
