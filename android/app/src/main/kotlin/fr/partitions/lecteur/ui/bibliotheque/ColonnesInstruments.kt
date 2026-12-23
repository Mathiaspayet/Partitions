package fr.partitions.lecteur.ui.bibliotheque

import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.PartieBouton

/** Une case du tableau des autres parties : une partie, « +2 » (celles qui n'ont pas de colonne), ou rien. */
sealed interface CaseInstrument {
    data class Partie(val partie: PartieBouton) : CaseInstrument
    data class Plus(val nombre: Int) : CaseInstrument
    data object Vide : CaseInstrument
}

/**
 * Sur un grand écran, les autres parties d'un morceau se rangent en colonnes, une par instrument, alignées d'un
 * morceau à l'autre : on descend la colonne « Ténor » sans relire chaque ligne (§12.9).
 *
 * L'instrument est le premier mot du nom de la partie (« Ténor 1 » et « Ténor 1/2 » : Ténor) ; un second ténor dans le
 * même morceau a sa propre colonne. Les variantes entre parenthèses (« Alto 1 (solo alto) ») n'en ont jamais.
 */
object ColonnesInstruments {
    private data class Cle(val instrument: String, val numero: Int)

    private fun instrument(partie: PartieBouton) = partie.libelle.trim().substringBefore(' ')

    /**
     * Les autres parties qui méritent une pastille : toutes, sauf les variantes d'un instrument qui a déjà sa partie
     * (« Alto 1 (solo alto) » à côté d'« Alto 1 »), toujours derrière « +n ».
     */
    fun simples(morceau: MorceauFormation): List<PartieBouton> {
        val nommes = morceau.parties.filterNot { '(' in it.libelle }.mapTo(HashSet()) { instrument(it) }
        return autresParties(morceau).filterNot { '(' in it.libelle && instrument(it) in nommes }
    }

    private fun cles(morceau: MorceauFormation): Map<Cle, PartieBouton> {
        val vus = HashMap<String, Int>()
        return simples(morceau).associateBy {
            val instrument = instrument(it)
            Cle(instrument, vus.merge(instrument, 1, Int::plus)!!)
        }
    }

    /** Le nombre de colonnes nécessaires pour tout montrer. */
    fun nombre(morceaux: List<MorceauFormation>): Int = morceaux.flatMapTo(HashSet()) { cles(it).keys }.size

    /**
     * Les cases de chaque morceau (par uuid d'œuvre), toutes les lignes de même longueur. `garder` : le nombre de
     * colonnes d'instruments ; les plus fréquentes restent, les autres passent derrière « +n ». Ordre : celui des
     * parties dans les morceaux, les instruments présents dans moins d'un morceau sur deux à la fin.
     */
    fun ranger(morceaux: List<MorceauFormation>, garder: Int = Int.MAX_VALUE): Map<String, List<CaseInstrument>> {
        val parMorceau = morceaux.associate { it.oeuvre.uuid to cles(it) }
        val frequence = HashMap<Cle, Int>()
        val places = HashMap<Cle, MutableList<Float>>()
        for (cles in parMorceau.values) {
            cles.keys.forEachIndexed { i, cle ->
                frequence.merge(cle, 1, Int::plus)
                places.getOrPut(cle) { mutableListOf() } += (i + 0.5f) / cles.size
            }
        }
        val rang = compareBy<Cle>({ places.getValue(it).average() }, { it.instrument }, { it.numero })
        val ordre = frequence.keys.sortedWith(compareByDescending<Cle> { frequence[it] }.then(rang)).take(garder)
            .sortedWith(compareBy<Cle> { frequence.getValue(it) * 2 < morceaux.size }.then(rang))
        val lignes = morceaux.associate { m ->
            val cles = parMorceau.getValue(m.oeuvre.uuid)
            val cases = ordre.mapTo(ArrayList<CaseInstrument>()) { cle -> cles[cle]?.let { CaseInstrument.Partie(it) } ?: CaseInstrument.Vide }
            val reste = autresParties(m).size - cases.count { it is CaseInstrument.Partie }
            if (reste > 0) {
                // « +2 » prend la case du bout si elle est libre ; une colonne de plus seulement sinon.
                if (cases.lastOrNull() == CaseInstrument.Vide) cases[cases.lastIndex] = CaseInstrument.Plus(reste) else cases += CaseInstrument.Plus(reste)
            }
            m.oeuvre.uuid to cases
        }
        val large = lignes.values.maxOfOrNull { it.size } ?: 0
        return lignes.mapValues { (_, cases) -> cases + List(large - cases.size) { CaseInstrument.Vide } }
    }
}

/**
 * Les parties en pastilles : toutes celles montrées, sauf la mienne (le titre l'ouvre). Rien n'est encore copié sur
 * l'appareil : aucune, une phrase vaut mieux que six pastilles sans effet.
 */
fun autresParties(morceau: MorceauFormation): List<PartieBouton> =
    if (morceau.parties.any { it.presente }) morceau.parties.filterNot { it.mienne } else emptyList()
