package fr.partitions.lecteur.annotations

import android.graphics.Color
import android.view.Choreographer
import android.view.View
import android.view.ViewGroup
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.lecteur.reglages.ReglagesAppareil

/**
 * Compte les pages tournées et dit quand faire un nettoyage complet de l'écran e-ink (réglage
 * « Nettoyage complet toutes les N pages », 5 par défaut, 0 = jamais, §12.9).
 */
class CompteurNettoyage(private val toutesLesN: () -> Int) {
    private var pages = 0

    /** Une page de plus : vrai s'il faut nettoyer maintenant (le compte repart alors de zéro). */
    fun pageTournee(): Boolean {
        val n = toutesLesN()
        if (n <= 0) {
            pages = 0
            return false
        }
        pages++
        if (pages >= n) {
            pages = 0
            return true
        }
        return false
    }

    /** Un nettoyage fait pour une autre raison (menu fermé) remet le compte à zéro. */
    fun remettreAZero() {
        pages = 0
    }
}

/**
 * Nettoyage des liseuses Onyx : `EpdController.invalidate(vue, UpdateMode.GC)` (rafraîchissement
 * complet, qui efface la rémanence) toutes les N pages et après la fermeture d'un menu par-dessus la
 * page. `invalider` est fourni par [Fabriques] : c'est le seul endroit qui touche au SDK Onyx (jamais
 * appelé dans un test Robolectric).
 */
class RafraichisseurOnyx(toutesLesN: () -> Int, private val invalider: (View) -> Unit) : Rafraichisseur {
    private val compteur = CompteurNettoyage(toutesLesN)

    override fun pageTournee(vue: View) {
        if (compteur.pageTournee()) nettoyerSansCompter(vue)
    }

    override fun menuFerme(vue: View) = nettoyer(vue)

    override fun nettoyer(vue: View) {
        compteur.remettreAZero()
        nettoyerSansCompter(vue)
    }

    private fun nettoyerSansCompter(vue: View) {
        sansErreur { invalider(vue) }
    }
}

/**
 * Nettoyage des autres liseuses (sans SDK) : une image entièrement noire, puis une entièrement
 * blanche, une trame chacune, puis la page revient. L'écran e-ink repasse ainsi tous ses points par
 * le noir et le blanc, ce qui efface la rémanence.
 */
class RafraichisseurEinkGenerique(
    toutesLesN: () -> Int,
    /** Planifie une action à la trame suivante (Choreographer ; remplacé dans les tests). */
    private val trameSuivante: (() -> Unit) -> Unit = { action -> Choreographer.getInstance().postFrameCallback { action() } },
) : Rafraichisseur {
    private val compteur = CompteurNettoyage(toutesLesN)
    private var voile: View? = null

    /** Vrai pendant un nettoyage (le voile noir ou blanc est posé). */
    val enCours: Boolean get() = voile != null

    override fun pageTournee(vue: View) {
        if (compteur.pageTournee()) eclair(vue)
    }

    override fun menuFerme(vue: View) = nettoyer(vue)

    override fun nettoyer(vue: View) {
        compteur.remettreAZero()
        eclair(vue)
    }

    private fun eclair(vue: View) {
        if (voile != null) return
        val parent = vue.rootView?.findViewById<ViewGroup>(android.R.id.content) ?: vue.rootView as? ViewGroup ?: return
        val v = View(vue.context).apply {
            setBackgroundColor(Color.BLACK)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        voile = v
        parent.addView(v, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        trameSuivante {
            v.setBackgroundColor(Color.WHITE)
            trameSuivante {
                parent.removeView(v)
                voile = null
            }
        }
    }
}

/**
 * Le rafraîchisseur de l'appli : il suit le profil d'écran du moment (modifiable dans les réglages) :
 * classique → rien ; e-ink sur Onyx → [RafraichisseurOnyx] ; autre liseuse → [RafraichisseurEinkGenerique].
 */
class RafraichisseurSelonProfil(
    private val reglages: () -> ReglagesAppareil,
    private val onyx: Rafraichisseur?,
    private val generique: Rafraichisseur,
) : Rafraichisseur {
    /** Celui qui s'applique maintenant (null : écran classique, rien à faire). */
    fun actuel(): Rafraichisseur? = if (reglages().profilEcran != ProfilEcran.EINK) null else onyx ?: generique

    override fun pageTournee(vue: View) {
        actuel()?.pageTournee(vue)
    }

    override fun menuFerme(vue: View) {
        actuel()?.menuFerme(vue)
    }

    override fun nettoyer(vue: View) {
        actuel()?.nettoyer(vue)
    }
}
