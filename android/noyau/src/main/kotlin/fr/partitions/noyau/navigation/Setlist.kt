package fr.partitions.noyau.navigation

import fr.partitions.noyau.geometrie.ElementEcran
import fr.partitions.noyau.geometrie.PageDefilement
import fr.partitions.noyau.modeles.ElementSetlist

/**
 * Setlist dans le lecteur (architecture §12.6) : préparation des éléments, puis un seul flux de pages.
 * Mêmes règles que `bibliotheque/navigation.py` (preparer_setlist, Setlist) ; cas dans
 * contrats/setlist.json.
 */

/** Un élément de setlist prêt pour le lecteur de cette tablette. */
data class MorceauSetlist(
    val cle: String,
    val type: String,
    val etat: String,
    val titre: String,
    val libelle: String,
    val numero: Int?,
    val total: Int,
    val note: String,
    val enchainer: Boolean,
    val partie: String?,
    val positions: List<Int>?,
    val motif: String,
)

/** Œuvre telle que la préparation la voit (absente des données : purgée). */
data class OeuvreSetlist(val titre: String, val supprime: Boolean = false)

/** Partie telle que la préparation la voit ; `disponible` : PDF présent et vérifié sur la tablette. */
data class PartieSetlist(val libelle: String, val nbPages: Int, val ordreLecture: List<Int>?, val disponible: Boolean)

/** État dans une setlist : l'élément courant, et l'état de lecture dedans (position null sur une page spéciale). */
data class EtatSetlist(
    val element: String,
    val position: Int?,
    val demi: Boolean = false,
    val decalage: Double? = null,
    val retour: EtatLecture? = null,
)

data class PageSpeciale(val titre: String, val motif: String)

data class Bandeau(val texte: String, val note: String?, val enchainer: Boolean)

data class AffichageSetlist(
    val ecran: List<ElementEcran>,
    val special: PageSpeciale?,
    val repere: String?,
    val bandeau: Bandeau?,
)

object PreparationSetlist {
    val MOTIFS = mapOf(
        "partie" to "", "recue" to "", "pause" to "", "texte" to "",
        "tacet" to "Tacet", "sans_partie" to "Pas de partie", "fichier_manquant" to "Partition manquante",
        "corbeille" to "À la corbeille", "supprimee" to "",
        "recue_absente" to "Partition reçue sur une autre tablette, pas encore rangée",
    )
    val JOUABLES = setOf("partie", "recue")
    const val TITRE_PAUSE = "Pause"
    const val TITRE_SUPPRIMEE = "Œuvre supprimée"
    val NUMEROTES = setOf("oeuvre", "fichier")
    const val TACET = "tacet"

    /**
     * Setlist.elements (§5.4) → morceaux prêts pour le lecteur de CETTE tablette.
     * maPartie : par œuvre, l'uuid de la partie, « tacet » ou null (§7.2 dans le contexte de la
     * setlist) ; recues : nombre de pages de chaque partition reçue sur cette tablette (par uuid d'import).
     */
    fun preparer(
        elements: List<ElementSetlist>,
        oeuvres: Map<String, OeuvreSetlist>,
        maPartie: Map<String, String?>,
        parties: Map<String, PartieSetlist>,
        recues: Map<String, Int>,
    ): List<MorceauSetlist> {
        val connus = elements.filter { it.type in setOf("oeuvre", "fichier", "pause", "texte") }
        val total = connus.count { it.type in NUMEROTES }
        var numero = 0
        return connus.map { element ->
            val nature = element.type
            val num = if (nature in NUMEROTES) ++numero else null
            var etat: String
            var titre = ""
            var libelle = ""
            var partie: String? = null
            var positions: List<Int>? = null
            when (nature) {
                "pause" -> {
                    etat = "pause"
                    titre = element.texte?.takeIf { it.isNotEmpty() } ?: TITRE_PAUSE
                }
                "texte" -> {
                    etat = "texte"
                    titre = element.texte ?: ""
                }
                "fichier" -> {
                    titre = element.titre ?: ""
                    val pages = recues[element.import]
                    if (pages != null) {
                        etat = "recue"
                        positions = (0 until pages).toList()
                    } else {
                        etat = "recue_absente"
                    }
                }
                else -> {
                    val oeuvre = oeuvres[element.oeuvre]
                    if (oeuvre == null) {
                        etat = "supprimee"
                        titre = TITRE_SUPPRIMEE
                    } else {
                        titre = oeuvre.titre
                        val choix = maPartie[element.oeuvre]
                        when {
                            oeuvre.supprime -> etat = "corbeille"
                            choix == TACET -> etat = "tacet"
                            choix == null -> etat = "sans_partie"
                            else -> {
                                val p = parties[choix]
                                partie = choix
                                libelle = p?.libelle ?: ""
                                if (p != null && p.disponible) {
                                    etat = "partie"
                                    positions = Navigation.positionsDe(p.nbPages, p.ordreLecture)
                                } else {
                                    etat = "fichier_manquant"
                                }
                            }
                        }
                    }
                }
            }
            MorceauSetlist(
                cle = element.cle, type = nature, etat = etat, titre = titre, libelle = libelle, numero = num,
                total = total, note = element.note ?: "", enchainer = element.enchainer ?: false,
                partie = partie, positions = positions, motif = MOTIFS.getValue(etat),
            )
        }
    }

    /** « 3/14 » pour un morceau numéroté ; null pour une pause ou un texte. */
    fun repere(m: MorceauSetlist): String? = m.numero?.let { "$it/${m.total}" }

    /** « Ensuite : 5/14 Africa – Trompette en Sib 2 » (bandeau de fin de morceau). */
    fun texteEnsuite(m: MorceauSetlist): String {
        val morceaux = mutableListOf("Ensuite :")
        repere(m)?.let { morceaux.add(it) }
        morceaux.add(m.titre)
        val texte = morceaux.joinToString(" ")
        val complement = if (m.etat == "partie") m.libelle else m.motif
        return if (complement.isNotEmpty()) "$texte – $complement" else texte
    }
}

/**
 * Flux de pages d'une setlist : les morceaux jouables enchaînés, les autres éléments (pause, texte,
 * tacet, partie manquante…) en pages plein écran passées d'une pression. En défilement, chaque
 * morceau jouable reçoit les pages de son défilement (`pagesDefilement[cle]`).
 */
class FluxSetlist(
    morceaux: List<MorceauSetlist>,
    mode: ModePage,
    hauteurEcran: Double? = null,
    pagesDefilement: Map<String, List<PageDefilement>> = emptyMap(),
) {
    var morceaux: List<MorceauSetlist> = morceaux.toList()
        private set
    var mode: ModePage = mode
        private set
    private var index: Map<String, Int> = emptyMap()
    private var contextes: Map<String, ContextePartie> = emptyMap()

    init {
        construire(mode, hauteurEcran, pagesDefilement)
    }

    private fun construire(mode: ModePage, hauteurEcran: Double?, pagesDefilement: Map<String, List<PageDefilement>>) {
        this.mode = mode
        index = morceaux.withIndex().associate { it.value.cle to it.index }
        contextes = morceaux.filter { it.etat in PreparationSetlist.JOUABLES }.associate { m ->
            val defilement = if (mode.type == ModePage.DEFILEMENT) Defilement(hauteurEcran, pagesDefilement[m.cle]) else null
            m.cle to ContextePartie(m.positions!!, mode, defilement)
        }
    }

    fun contexte(cle: String): ContextePartie? = contextes[cle]

    private fun avecElement(cle: String, e: EtatLecture?) =
        if (e == null) EtatSetlist(cle, null) else EtatSetlist(cle, e.position, e.demi, e.decalage, e.retour)

    private fun partie(e: EtatSetlist) = EtatLecture(e.position ?: 0, e.demi, e.decalage, e.retour)

    fun debutElement(numero: Int): EtatSetlist {
        val cle = morceaux[numero].cle
        return avecElement(cle, contextes[cle]?.let { Navigation.etatDebut(it) })
    }

    fun finElement(numero: Int): EtatSetlist {
        val cle = morceaux[numero].cle
        return avecElement(cle, contextes[cle]?.let { Navigation.etatFin(it) })
    }

    /** Début de la setlist, ou d'un élément (et d'une position) ; null si la setlist est vide. */
    fun ouvrir(cle: String? = null, position: Int? = null): EtatSetlist? {
        if (morceaux.isEmpty()) return null
        val numero = if (cle != null) index[cle] ?: 0 else 0
        var etat = debutElement(numero)
        val contexte = contextes[etat.element]
        if (position != null && contexte != null) etat = avecElement(etat.element, Navigation.allerA(contexte, position))
        return etat
    }

    /** Mêmes commandes qu'une partie, plus morceau suivant / précédent et « aller à » un élément. */
    fun appliquer(etat: EtatSetlist?, commande: Commande): Resultat<EtatSetlist?> {
        if (etat == null) {
            return when (commande) {
                Commande.Suivante, Commande.MorceauSuivant -> Resultat(null, Bords.FIN)
                Commande.Precedente, Commande.MorceauPrecedent -> Resultat(null, Bords.DEBUT)
                else -> Resultat(null)
            }
        }
        val numero = index.getValue(etat.element)
        val contexte = contextes[etat.element]
        val dernier = morceaux.size - 1
        val dansLaPartie = commande == Commande.Suivante || commande == Commande.Precedente || commande == Commande.Retour || commande is Commande.Lien
        if (dansLaPartie && contexte != null) {
            val (nouveau, bord) = Navigation.appliquer(contexte, partie(etat), commande)
            if (bord == Bords.FIN && numero < dernier) return Resultat(debutElement(numero + 1))
            if (bord == Bords.DEBUT && numero > 0) return Resultat(finElement(numero - 1))
            return Resultat(avecElement(etat.element, nouveau), bord)
        }
        return when (commande) {
            Commande.Suivante, Commande.MorceauSuivant ->
                if (numero < dernier) Resultat(debutElement(numero + 1)) else Resultat(etat, Bords.FIN)
            Commande.Precedente -> if (numero > 0) Resultat(finElement(numero - 1)) else Resultat(etat, Bords.DEBUT)
            Commande.MorceauPrecedent -> if (numero > 0) Resultat(debutElement(numero - 1)) else Resultat(etat, Bords.DEBUT)
            Commande.Retour, is Commande.Lien -> Resultat(etat)
            is Commande.AllerAElement -> {
                if (commande.element == null || commande.element !in index) Resultat(etat)
                else Resultat(ouvrir(commande.element, commande.position))
            }
            // Comme la référence Python : « aller à » sans élément ne fait rien dans une setlist.
            is Commande.AllerA -> Resultat(etat)
        }
    }

    /** Même élément et même position dans le nouveau mode (le retour de lien est perdu). */
    fun changerMode(etat: EtatSetlist?, mode: ModePage, hauteurEcran: Double? = null, pagesDefilement: Map<String, List<PageDefilement>> = emptyMap()): EtatSetlist? {
        construire(mode, hauteurEcran, pagesDefilement)
        if (etat == null) return null
        val contexte = contextes[etat.element] ?: return avecElement(etat.element, null)
        return avecElement(etat.element, Navigation.allerA(contexte, etat.position ?: 0))
    }

    /** Ce qu'il faut afficher : l'écran (ou la page spéciale), le repère n°/total et le bandeau « Ensuite ». */
    fun affichage(etat: EtatSetlist?): AffichageSetlist {
        if (etat == null) return AffichageSetlist(emptyList(), null, null, null)
        val numero = index.getValue(etat.element)
        val morceau = morceaux[numero]
        val contexte = contextes[etat.element]
        val contenu: List<ElementEcran>
        val special: PageSpeciale?
        val fin: Boolean
        if (contexte == null) {
            contenu = emptyList()
            special = PageSpeciale(morceau.titre, morceau.motif)
            fin = true
        } else {
            contenu = Navigation.ecran(contexte, partie(etat))
            special = null
            fin = Navigation.auBout(contexte, partie(etat))
        }
        var bandeau: Bandeau? = null
        if (fin && numero < morceaux.size - 1) {
            val suivant = morceaux[numero + 1]
            bandeau = Bandeau(PreparationSetlist.texteEnsuite(suivant), suivant.note.takeIf { it.isNotEmpty() }, morceau.enchainer)
        }
        return AffichageSetlist(contenu, special, PreparationSetlist.repere(morceau), bandeau)
    }
}
