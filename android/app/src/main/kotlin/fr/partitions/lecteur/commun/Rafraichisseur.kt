package fr.partitions.lecteur.commun

import android.view.View

/**
 * Nettoyage de l'écran e-ink (§12.9). Implémenté par le module `annotations` : version Onyx
 * (`EpdController.invalidate(vue, UpdateMode.GC)`) et version e-ink générique (une image noire puis
 * une blanche). Sur écran classique : [RafraichisseurNul].
 *
 * Le lecteur appelle [pageTournee] à chaque page tournée (le module compte jusqu'à N, réglage
 * « Nettoyage complet toutes les N pages ») et [menuFerme] après la fermeture d'un menu par-dessus la page.
 */
interface Rafraichisseur {
    fun pageTournee(vue: View)
    fun menuFerme(vue: View)

    /** Nettoyage complet tout de suite. */
    fun nettoyer(vue: View)
}

object RafraichisseurNul : Rafraichisseur {
    override fun pageTournee(vue: View) = Unit
    override fun menuFerme(vue: View) = Unit
    override fun nettoyer(vue: View) = Unit
}
