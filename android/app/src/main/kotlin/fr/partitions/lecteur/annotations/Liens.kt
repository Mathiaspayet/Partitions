package fr.partitions.lecteur.annotations

import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.noyau.modeles.DessinLien
import fr.partitions.noyau.modeles.JsonApi

/** Un lien de saut touché : où il mène (§12.6). `ciblePage` = numéro de page du PDF (0 = première). */
data class LienTouche(val uuid: String, val ciblePage: Int, val cibleY: Double?, val libelle: String)

/**
 * Pour le lecteur : le lien de saut sous un toucher (A1, §12.6). Le lecteur fait le saut lui-même
 * (première position après la position courante dont la page est `ciblePage`, bouton « ← retour »).
 * Les liens restent actifs en scène et quel que soit l'outil choisi.
 */
object Liens {
    /** Les liens visibles d'une page (les miens, et ceux de l'autre compte s'il est affiché). */
    fun dePage(annotations: List<AnnotationLocale>, page: PageAffichee, moi: String?, autreCompte: Boolean): List<Pair<AnnotationLocale, DessinLien>> =
        annotations.filter { a ->
            a.type == "lien" && a.partie == page.partie && a.page == page.page && (a.utilisateur == moi || autreCompte)
        }.mapNotNull { a ->
            runCatching { JsonApi.decodeFromJsonElement(DessinLien.serializer(), a.dessin) }.getOrNull()?.let { a to it }
        }

    /**
     * Le lien sous le point (x, y) en pixels de la vue de lecture, ou null. Si deux liens se
     * recouvrent, le dernier dessiné (celui du dessus) gagne.
     */
    fun aLaPosition(
        annotations: List<AnnotationLocale>,
        page: PageAffichee,
        x: Float,
        y: Float,
        moi: String?,
        autreCompte: Boolean,
    ): LienTouche? {
        val r = page.versRepere(x, y)
        return dePage(annotations, page, moi, autreCompte).lastOrNull { (_, d) ->
            r.x >= d.x && r.x <= d.x + d.largeur && r.y >= d.y && r.y <= d.y + d.hauteur
        }?.let { (a, d) -> LienTouche(a.uuid, d.ciblePage, d.cibleY, d.libelle) }
    }
}
