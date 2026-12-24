package fr.partitions.noyau.perimetre

import fr.partitions.noyau.perimetre.Correspondance.Instrument
import fr.partitions.noyau.perimetre.Correspondance.Partie
import fr.partitions.noyau.perimetre.Correspondance.Pupitre
import fr.partitions.noyau.regles.Libelles
import fr.partitions.noyau.regles.Motifs

/**
 * Les parties montrées pour un morceau dans une formation (architecture §7.4) : la mienne d'abord, puis
 * celles de ma famille de pupitres (« tous les saxophones »), ou d'une autre famille choisie dans le petit
 * sélecteur.
 *
 * Mêmes règles que `bibliotheque/familles.py` ; cas communs dans contrats/familles.json. Rien n'est écrit en
 * dur pour un instrument : tout vient de son groupe, tenu à jour sur le NAS. « instruments » est toujours le
 * dictionnaire de TOUS les instruments : les libellés courts dépendent de la famille entière.
 */
object Familles {
    /** Valeurs du sélecteur, à côté du nom d'une famille. */
    const val MES_INSTRUMENTS = "mes"
    const val TOUS = "tous"

    /** Après les parties d'instrument : grilles, lead sheets, paroles, le reste, et le conducteur en dernier. */
    private const val RANG_AUTRE = 4
    private const val RANG_CONDUCTEUR = 5
    private val ORDRE_SANS_INSTRUMENT = listOf("grille", "lead_sheet", "paroles")

    data class PartieMontree(val uuid: String, val libelle: String, val mienne: Boolean)

    /** `maPartie` : uuid, [Correspondance.TACET] ou null ; `total` : nombre de parties en service du morceau. */
    data class Montrees(val maPartie: String?, val parties: List<PartieMontree>, val total: Int)

    /** La famille de pupitres d'un instrument ; sans famille, il forme la sienne. */
    fun groupeDe(instrument: Instrument): String = instrument.groupe.ifEmpty { instrument.nom }

    private fun dansLOrdreDuConducteur(uuids: Collection<String?>, instruments: Map<String, Instrument>): List<String> =
        uuids.mapNotNull { instruments[it] }.distinctBy { it.uuid }
            .sortedWith(compareBy({ it.ordre }, { it.uuid }))
            .map(::groupeDe).distinct()

    /** Les familles à proposer dans le sélecteur : celles qui ont au moins une partie en service. */
    fun groupesPresents(parties: Collection<Partie>, instruments: Map<String, Instrument>): List<String> =
        dansLOrdreDuConducteur(parties.filter(Correspondance::estCandidate).mapTo(HashSet()) { it.instrument }, instruments)

    /**
     * Les familles que la personne joue dans cette formation ; sans pupitre ici, celles de tous ses pupitres.
     * Liste vide : elle n'a aucun pupitre, on lui montre tout.
     */
    fun mesGroupes(pupitres: Collection<Pupitre>, instruments: Map<String, Instrument>, utilisateur: String, ensemble: String? = null): List<String> =
        dansLOrdreDuConducteur(pupitresDIci(pupitres, utilisateur, ensemble).map { it.instrument }, instruments)

    /** Les instruments (uuid) des mêmes pupitres : ceux d'un pupitre principal, puis dans l'ordre du conducteur. */
    fun mesInstruments(pupitres: Collection<Pupitre>, instruments: Map<String, Instrument>, utilisateur: String, ensemble: String? = null): List<String> =
        pupitresDIci(pupitres, utilisateur, ensemble).mapNotNull { p -> instruments[p.instrument]?.let { p.principal to it } }
            .sortedWith(compareBy({ !it.first }, { it.second.ordre }, { it.second.uuid }))
            .map { it.second.uuid }.distinct()

    /** Les pupitres de la personne dans cette formation ; aucun ici : tous les siens. */
    private fun pupitresDIci(pupitres: Collection<Pupitre>, utilisateur: String, ensemble: String?): List<Pupitre> {
        val siens = pupitres.filter { it.utilisateur == utilisateur && !it.supprime }
        return siens.filter { !ensemble.isNullOrEmpty() && it.ensemble == ensemble }.ifEmpty { siens }
    }

    /**
     * Traduit le choix retenu sur l'appareil ([MES_INSTRUMENTS], [TOUS] ou le nom d'une famille) en liste de
     * familles, ou null pour toutes les parties. Pas encore de choix, ou une famille disparue de la formation :
     * comme « Mes instruments ».
     */
    fun groupesChoisis(choix: String?, miens: List<String>, presents: List<String>): List<String>? = when (choix) {
        TOUS -> null
        in presents -> listOf(choix!!)
        else -> miens.ifEmpty { null }
    }

    /** Rang d'un pupitre : « 1 » avant « 2 », « 1 & 2 » avec les premiers ; vide ou « solo » en tête. */
    private fun numero(partie: Partie): Int =
        Correspondance.ensemblePupitres(partie.pupitre).filter { e -> e.all(Char::isDigit) }.mapNotNull { it.toIntOrNull() }.minOrNull() ?: 0

    private class Cle(val rangs: IntArray, val uuid: String) : Comparable<Cle> {
        override fun compareTo(other: Cle): Int {
            for (i in rangs.indices) if (rangs[i] != other.rangs[i]) return rangs[i].compareTo(other.rangs[i])
            return uuid.compareTo(other.uuid)
        }
    }

    /**
     * L'instrument d'où partent les autres parties d'un morceau : celui de ma partie, sinon le premier des miens, s'il
     * est d'une famille montrée. null (une autre famille, toutes les parties, aucun pupitre) : l'ordre du conducteur.
     */
    private fun instrumentDeDepart(mienne: Partie?, instruments: Map<String, Instrument>, groupes: List<String>?, mesInstruments: List<String>): Instrument? =
        if (groupes == null) null
        else (listOf(mienne?.instrument) + mesInstruments).firstNotNullOfOrNull { uuid -> instruments[uuid]?.takeIf { groupeDe(it) in groupes } }

    /**
     * L'instrument de départ, ceux de sa famille qui le suivent dans l'ordre du conducteur, ceux qui le précèdent, puis
     * les autres familles. Un alto lit « Ténor, Baryton, Soprano » : le soprano, rare, ne passe plus devant.
     */
    private fun rangInstrument(instrument: Instrument, depart: Instrument?): Int = when {
        depart == null || instrument.uuid == depart.uuid -> 0
        groupeDe(instrument) != groupeDe(depart) -> 3
        instrument.ordre >= depart.ordre -> 1
        else -> 2
    }

    private fun cleDeTri(partie: Partie, instruments: Map<String, Instrument>, depart: Instrument?): Cle {
        val instrument = instruments[partie.instrument]
        val sansInstrument = ORDRE_SANS_INSTRUMENT.indexOf(partie.type)
        val rangs = when {
            partie.type == "conducteur" -> intArrayOf(RANG_CONDUCTEUR, 0, 0, 0, partie.ordre)
            instrument != null -> intArrayOf(0, rangInstrument(instrument, depart), instrument.ordre, numero(partie), partie.ordre)
            sansInstrument >= 0 -> intArrayOf(1 + sansInstrument, 0, 0, 0, partie.ordre)
            else -> intArrayOf(RANG_AUTRE, 0, 0, numero(partie), partie.ordre)
        }
        return Cle(rangs, partie.uuid.lowercase())
    }

    /** En service : ni à la corbeille, ni remplacée (le conducteur en fait partie). */
    fun enService(partie: Partie) = !partie.supprime && partie.remplaceePar.isNullOrEmpty()

    /**
     * Les parties d'un morceau à montrer, dans l'ordre :
     * 1. ma partie (résultat de §7.2 : uuid, TACET ou null), toujours, quelle que soit la famille choisie ;
     * 2. celles des familles choisies : les autres pupitres de mon instrument, les instruments de sa famille qui le
     *    suivent dans l'ordre du conducteur, puis ceux qui le précèdent ; aucun instrument à moi dans ces familles :
     *    l'ordre du conducteur ; pour un même instrument, l'ordre des pupitres ;
     * 3. les grilles, lead sheets et paroles qui ne sont à aucun instrument.
     * Toutes les parties (groupes = null) : en plus, celles dont l'instrument n'est pas reconnu, et le conducteur
     * en dernier. Les anciennes versions et la corbeille n'y sont jamais.
     */
    fun partiesMontrees(
        parties: Collection<Partie>,
        instruments: Map<String, Instrument>,
        groupes: List<String>?,
        maPartie: String? = null,
        mesInstruments: List<String> = emptyList(),
    ): Montrees {
        val enService = parties.filter(::enService)
        val mienne = enService.firstOrNull { it.uuid == maPartie }

        fun aMontrer(partie: Partie): Boolean {
            if (groupes == null) return true
            if (partie.type == "conducteur") return false
            val instrument = instruments[partie.instrument] ?: return partie.type in Correspondance.TYPES_SANS_INSTRUMENT
            return groupeDe(instrument) in groupes
        }

        val depart = instrumentDeDepart(mienne, instruments, groupes, mesInstruments)
        val autres = enService.filter { it !== mienne && aMontrer(it) }.sortedBy { cleDeTri(it, instruments, depart) }
        val montrees = listOfNotNull(mienne) + autres
        val libelles = libellesCourts(montrees, instruments)
        return Montrees(
            maPartie = mienne?.uuid ?: maPartie.takeIf { it == Correspondance.TACET },
            parties = montrees.mapIndexed { i, partie -> PartieMontree(partie.uuid, libelles[i], partie === mienne) },
            total = enService.size,
        )
    }

    // --- Libellés courts ---

    private val BLANCS = Regex("${Motifs.BLANC}+")

    private fun mots(nom: String) = nom.trim().split(BLANCS).filter { it.isNotEmpty() }

    /**
     * « Saxophone alto » -> « Alto » : le premier mot est enlevé quand TOUS les instruments de la famille
     * commencent par lui et gardent un nom. « Clarinette basse » reste entière : il y a aussi « Clarinette ».
     */
    fun nomCourt(instrument: Instrument, instruments: Map<String, Instrument>): String {
        if (instrument.groupe.isEmpty()) return instrument.nom
        val noms = instruments.values.filter { it.groupe == instrument.groupe && !it.supprime }.map { mots(it.nom) }
        val premiers = noms.mapNotNullTo(HashSet()) { it.firstOrNull()?.lowercase() }
        if (noms.size < 2 || premiers.size != 1 || noms.any { it.size < 2 }) return instrument.nom
        return mots(instrument.nom).drop(1).joinToString(" ").replaceFirstChar { it.uppercaseChar() }
    }

    private fun auto(partie: Partie, instrument: Instrument?, nom: String = instrument?.nom ?: "", transposition: String = partie.transposition) =
        Libelles.libelleAuto(
            partie.type, transposition, partie.cle, partie.pupitre, partie.tonalite,
            instrument?.let { Libelles.InstrumentLibelle(nom, it.cleDefaut) },
        )

    /**
     * Un libellé court par partie, dans le même ordre, pour les boutons d'une ligne :
     * - un libellé écrit à la main ne change jamais ;
     * - le nom court de l'instrument, seulement si toutes ces parties sont de la même famille ;
     * - la transposition et la clé, seulement si elles ne sont pas celles, habituelles, de l'instrument ;
     * - deux libellés courts identiques : ces parties reprennent leur libellé complet.
     */
    fun libellesCourts(parties: List<Partie>, instruments: Map<String, Instrument>): List<String> {
        val uneSeuleFamille = parties.mapNotNull { instruments[it.instrument] }.map(::groupeDe).distinct().size == 1
        val courts = parties.map { libelleCourt(it, instruments, abrege = uneSeuleFamille) }
        return parties.mapIndexed { i, partie ->
            when {
                partie.libelle.isNotEmpty() -> partie.libelle
                courts.count { it == courts[i] } == 1 -> courts[i]
                else -> auto(partie, instruments[partie.instrument])
            }
        }
    }

    private fun libelleCourt(partie: Partie, instruments: Map<String, Instrument>, abrege: Boolean): String {
        if (partie.libelle.isNotEmpty()) return partie.libelle
        val instrument = instruments[partie.instrument]
        if (instrument == null || partie.type.ifEmpty { "partie" } != "partie") return auto(partie, instrument)
        val habituelle = partie.transposition == instrument.transpositionDefaut
        // libelleAuto n'écrit pas « en Ut » : ici, un saxophone alto en Ut est une exception à signaler.
        val enUt = if (partie.transposition == "ut" && !habituelle && instrument.transpositionDefaut.isNotEmpty()) " en Ut" else ""
        return auto(
            partie, instrument,
            nom = (if (abrege) nomCourt(instrument, instruments) else instrument.nom) + enUt,
            transposition = if (habituelle) "" else partie.transposition,
        )
    }
}
