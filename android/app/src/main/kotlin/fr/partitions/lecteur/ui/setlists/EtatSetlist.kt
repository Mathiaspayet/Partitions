package fr.partitions.lecteur.ui.setlists

import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.donnees.SetlistDetaillee
import fr.partitions.noyau.navigation.OeuvreSetlist
import fr.partitions.noyau.navigation.PartieSetlist
import fr.partitions.noyau.navigation.PreparationSetlist

/**
 * La marque d'un élément de setlist (§12.11) : ce que la tablette peut en faire HORS LIGNE.
 * `probleme` : l'élément ne pourra pas être joué tel quel (il compte dans « N problèmes »).
 */
enum class Marque(val probleme: Boolean) {
    /** ✓ : ma partie trouvée et son PDF vérifié sur la tablette. */
    PRETE(false),

    /** « Pas de partie pour moi » : aucune partie ne correspond à mon pupitre (§7.2, étape 4). */
    PAS_DE_PARTIE(true),

    /** « Tacet » : j'ai indiqué ne pas jouer ce morceau. */
    TACET(false),

    /** « Fichier pas encore téléchargé » : ma partie existe, son PDF n'est pas (encore) sur la tablette. */
    A_TELECHARGER(true),

    /** « Reçue, pas encore rangée » : partition reçue sur CETTE tablette, lisible tout de suite. */
    RECUE(false),

    /** Partition reçue sur une autre tablette, pas encore rangée sur le NAS. */
    RECUE_AILLEURS(true),

    /** L'œuvre a été supprimée de la bibliothèque. */
    SUPPRIMEE(true),

    /** Pause ou texte : rien à télécharger. */
    AUCUNE(false),
}

/** Un élément de setlist tel que la tablette le voit (titre, ma partie, marque). */
data class ElementEtat(
    val cle: String,
    /** oeuvre, pause, texte, fichier (§5.4). */
    val type: String,
    /** État du noyau (PreparationSetlist) : partie, recue, pause, texte, tacet, sans_partie… */
    val etat: String,
    val marque: Marque,
    /** Titre affiché (« Marche de Radetzky », « Entracte », « Œuvre supprimée »). */
    val titre: String,
    /** Libellé de ma partie (« Clarinette en Si♭ 1 »), vide sinon. */
    val libelle: String,
    /** Numéro parmi les morceaux (œuvres et partitions reçues) ; null pour une pause ou un texte. */
    val numero: Int?,
    val total: Int,
    val note: String,
    val enchainer: Boolean,
    val oeuvre: String?,
    val partie: String?,
    val import: String?,
)

/** L'état hors ligne d'une setlist : « Prête hors ligne » ou « N problèmes ». */
data class EtatSetlistHorsLigne(val elements: List<ElementEtat>) {
    /** Nombre d'éléments qui posent problème (pas de partie, fichier manquant…). */
    val problemes: Int get() = elements.count { it.marque.probleme }

    /** Nombre de PDF que la synchro peut encore apporter (« Tout télécharger maintenant »). */
    val aTelecharger: Int get() = elements.count { it.marque == Marque.A_TELECHARGER }

    val prete: Boolean get() = problemes == 0

    /** Le premier élément jouable (pour « Jouer la setlist »), sinon le premier élément. */
    val premier: ElementEtat? get() = elements.firstOrNull { it.etat in PreparationSetlist.JOUABLES } ?: elements.firstOrNull()
}

/**
 * Calcule l'état d'une setlist avec les règles du lecteur (noyau : [PreparationSetlist]), pour que
 * l'écran de la setlist et le lecteur disent toujours la même chose.
 */
object CalculEtatSetlist {
    /**
     * `detail` : la setlist résolue (ma partie dans SA formation) ; `parties` : toutes les parties
     * visibles par uuid ; `recues` : nombre de pages de chaque partition reçue sur cette tablette,
     * par uuid d'import.
     */
    fun calculer(detail: SetlistDetaillee, parties: Map<String, PartieResume>, recues: Map<String, Int>): EtatSetlistHorsLigne {
        val oeuvres = detail.elements.mapNotNull { it.oeuvre }
        val maPartie: Map<String, String?> = oeuvres.associate { o ->
            o.uuid to when (val m = o.maPartie) {
                is MaPartie.Partie -> m.uuid
                MaPartie.Tacet -> PreparationSetlist.TACET
                MaPartie.Aucune -> null
            }
        }
        val partiesUtiles = maPartie.values.filterNotNull().mapNotNull { uuid ->
            parties[uuid]?.let { p -> uuid to PartieSetlist(p.libelle, p.nbPages, null, p.presente) }
        }.toMap()
        val morceaux = PreparationSetlist.preparer(
            elements = detail.donnees.elements,
            oeuvres = oeuvres.associate { it.uuid to OeuvreSetlist(it.titre) },
            maPartie = maPartie,
            parties = partiesUtiles,
            recues = recues,
        )
        val parCle = detail.donnees.elements.associateBy { it.cle }
        return EtatSetlistHorsLigne(
            morceaux.map { m ->
                ElementEtat(
                    cle = m.cle, type = m.type, etat = m.etat, marque = marque(m.etat),
                    titre = m.titre, libelle = m.libelle, numero = m.numero, total = m.total, note = m.note,
                    enchainer = m.enchainer, oeuvre = parCle[m.cle]?.oeuvre, partie = m.partie, import = parCle[m.cle]?.import,
                )
            },
        )
    }

    /** État du noyau → marque affichée (§12.11). */
    fun marque(etat: String): Marque = when (etat) {
        "partie" -> Marque.PRETE
        "sans_partie" -> Marque.PAS_DE_PARTIE
        "tacet" -> Marque.TACET
        "fichier_manquant" -> Marque.A_TELECHARGER
        "recue" -> Marque.RECUE
        "recue_absente" -> Marque.RECUE_AILLEURS
        "corbeille", "supprimee" -> Marque.SUPPRIMEE
        else -> Marque.AUCUNE
    }
}
