package fr.partitions.noyau.perimetre

import fr.partitions.noyau.modeles.Perimetres
import java.time.Duration
import java.time.Instant
import java.time.LocalDate

/**
 * Périmètre d'une tablette (architecture §7.3) : quels PDF télécharger, dans quel ordre (§12.4), et
 * lesquels retirer quand ils en sortent (§12.4, règle d'or 4). Les données (fiches, annotations,
 * setlists…) sont toujours toutes tirées : seul le téléchargement des PDF dépend du périmètre.
 */
object Perimetre {
    const val JOURS_SETLIST = 30L
    const val JOURS_OUVERTURE = 30L
    const val JOURS_AVANT_RETRAIT = 7L

    /** Une setlist vue du périmètre : ses œuvres (éléments de type « oeuvre ») et sa date. */
    data class Setlist(
        val uuid: String,
        val ensemble: String?,
        val proprietaire: String?,
        val date: LocalDate?,
        val oeuvres: List<String>,
        val supprime: Boolean = false,
    )

    data class Favori(val utilisateur: String?, val oeuvre: String?, val supprime: Boolean = false)

    /** Le fichier d'une partie (sha256 vide : pas encore de PDF). */
    data class Fichier(val sha256: String, val taille: Long)

    /** Tout ce que la tablette sait localement. */
    data class Donnees(
        val correspondance: Correspondance.Donnees,
        val fichiers: Map<String, Fichier> = emptyMap(),
        val setlists: List<Setlist> = emptyList(),
        val favoris: List<Favori> = emptyList(),
        /** Couples (utilisateur, partie) qui ont au moins une annotation non supprimée. */
        val annotations: Set<Pair<String, String>> = emptySet(),
        /** Les comptes connus (uuid des Profils), pour « inclure l'autre compte ». */
        val utilisateurs: List<String> = emptyList(),
    ) {
        val parties get() = correspondance.parties
    }

    /** Réglages et souvenirs propres à la tablette. */
    data class Contexte(
        val utilisateur: String,
        val perimetre: String = Perimetres.MES_PARTIES,
        val inclureAutreCompte: Boolean = true,
        val aujourdHui: LocalDate,
        val maintenant: Instant,
        /** Parties nées des partitions « Reçues » de la tablette (uuid_partie et parties de l'import). */
        val partiesRecues: Set<String> = emptySet(),
        /** Dernière ouverture de chaque partie sur cette tablette. */
        val ouvertures: Map<String, Instant> = emptyMap(),
    )

    private fun pupitres(d: Donnees, utilisateur: String) = d.correspondance.pupitres.filter { it.utilisateur == utilisateur && !it.supprime }

    private fun ensemblesAvecPupitre(d: Donnees, utilisateur: String) = pupitres(d, utilisateur).mapNotNull { it.ensemble }.toSet()

    /**
     * Setlists retenues : non supprimées, dont la personne est propriétaire, ou d'un ensemble où elle a
     * un pupitre, ou sans ensemble ; et parmi elles, celles à venir, sans date, ou datées de moins de 30 jours.
     */
    fun setlistsRetenues(d: Donnees, utilisateur: String, aujourdHui: LocalDate): List<Setlist> {
        val ensembles = ensemblesAvecPupitre(d, utilisateur)
        val limite = aujourdHui.minusDays(JOURS_SETLIST)
        return d.setlists.filter { s ->
            !s.supprime &&
                (s.proprietaire == utilisateur || s.ensemble.isNullOrEmpty() || s.ensemble in ensembles) &&
                (s.date == null || !s.date.isBefore(limite))
        }
    }

    /** Œuvres retenues : répertoire (hors archive) de ses ensembles, œuvres des setlists retenues, favoris. */
    fun oeuvresRetenues(d: Donnees, utilisateur: String, aujourdHui: LocalDate): Set<String> {
        val ensembles = ensemblesAvecPupitre(d, utilisateur)
        val repertoire = d.correspondance.repertoires.filter { !it.supprime && it.statut != "archive" && it.ensemble in ensembles }.mapNotNull { it.oeuvre }
        val setlists = setlistsRetenues(d, utilisateur, aujourdHui).flatMap { it.oeuvres }
        val favoris = d.favoris.filter { !it.supprime && it.utilisateur == utilisateur }.mapNotNull { it.oeuvre }
        return (repertoire + setlists + favoris).toSet()
    }

    /** « mes_parties » pour une personne et une œuvre (§7.3), sans la règle « rien → tout ». */
    private fun mesPartiesOeuvre(d: Donnees, utilisateur: String, oeuvre: String, setlists: List<Setlist>): Set<String> {
        val c = d.correspondance
        val parties = c.parties.filter { it.oeuvre == oeuvre && !it.supprime }
        val courantes = parties.filter { it.remplaceePar.isNullOrEmpty() }
        val resultat = LinkedHashSet<String>()

        // Partie résolue dans chaque contexte utile : chaque ensemble concerné, chaque setlist retenue, null.
        val contextes = LinkedHashSet<String?>()
        c.repertoires.filter { !it.supprime && it.oeuvre == oeuvre }.forEach { contextes += it.ensemble }
        setlists.filter { oeuvre in it.oeuvres }.forEach { contextes += it.ensemble?.takeIf { e -> e.isNotEmpty() } }
        contextes += null
        for (e in contextes) {
            val p = Correspondance.maPartie(c, utilisateur, oeuvre, e)
            if (p != null && p != Correspondance.TACET) resultat += p
        }

        // Toutes les parties des mêmes familles d'instruments que ses pupitres (« tous les saxophones », §7.4 ;
        // tous pupitres, toutes transpositions) : ce que l'écran d'une formation montre s'ouvre hors ligne. Un
        // instrument sans famille, ou que la tablette ne connaît pas, forme la sienne.
        val instruments = c.instrumentsParUuid
        fun famille(uuid: String) = instruments[uuid]?.let(Familles::groupeDe)?.ifEmpty { null } ?: uuid
        val familles = pupitres(d, utilisateur).mapNotNull { it.instrument }.map(::famille).toSet()
        courantes.filter { it.instrument != null && famille(it.instrument) in familles }.forEach { resultat += it.uuid }
        // Grilles, lead sheets et paroles.
        courantes.filter { it.type in Correspondance.TYPES_SANS_INSTRUMENT }.forEach { resultat += it.uuid }
        // Ses choix de partie (dernière version).
        c.choix.filter { !it.supprime && it.utilisateur == utilisateur && it.oeuvre == oeuvre && !it.partie.isNullOrEmpty() }.forEach {
            val p = Correspondance.derniereVersion(it.partie, c.partiesParUuid)
            if (p != null && !p.supprime) resultat += p.uuid
        }
        // Anciennes versions où elle a des annotations.
        parties.filter { !it.remplaceePar.isNullOrEmpty() && (utilisateur to it.uuid) in d.annotations }.forEach { resultat += it.uuid }
        return resultat
    }

    /** Les parties dont le PDF doit être sur la tablette. */
    fun parties(d: Donnees, ctx: Contexte): Set<String> {
        val vivantes = d.parties.filter { !it.supprime }
        val resultat = LinkedHashSet<String>()
        when (ctx.perimetre) {
            Perimetres.AUCUN -> Unit
            Perimetres.TOUT -> vivantes.forEach { resultat += it.uuid }
            Perimetres.MES_ENSEMBLES -> {
                val oeuvres = oeuvresRetenues(d, ctx.utilisateur, ctx.aujourdHui)
                vivantes.filter { it.oeuvre in oeuvres }.forEach { resultat += it.uuid }
            }
            else -> { // mes_parties (valeur par défaut, et repli pour une valeur inconnue)
                val comptes = listOf(ctx.utilisateur) + if (ctx.inclureAutreCompte) d.utilisateurs.filter { it != ctx.utilisateur } else emptyList()
                for (compte in comptes) {
                    val setlists = setlistsRetenues(d, compte, ctx.aujourdHui)
                    for (oeuvre in oeuvresRetenues(d, compte, ctx.aujourdHui)) {
                        val miennes = mesPartiesOeuvre(d, compte, oeuvre, setlists)
                        if (miennes.isEmpty()) vivantes.filter { it.oeuvre == oeuvre }.forEach { resultat += it.uuid } else resultat += miennes
                    }
                }
            }
        }
        // Toujours en plus : les « Reçues » et les parties ouvertes depuis moins de 30 jours.
        val existantes = vivantes.map { it.uuid }.toSet()
        resultat += ctx.partiesRecues.filter { it in existantes }
        val limite = ctx.maintenant.minus(Duration.ofDays(JOURS_OUVERTURE))
        resultat += ctx.ouvertures.filter { (p, quand) -> p in existantes && quand.isAfter(limite) }.keys
        return resultat
    }

    /**
     * Les fichiers à avoir, dans l'ordre des téléchargements (§12.4) : setlists à venir (par date, ma
     * partie d'abord), puis ma partie du répertoire, puis le reste. Un même fichier n'apparaît qu'une fois.
     */
    fun aTelecharger(d: Donnees, ctx: Contexte): List<Fichier> {
        val dedans = parties(d, ctx)
        val ordre = LinkedHashSet<String>()
        val u = ctx.utilisateur
        val aVenir = setlistsRetenues(d, u, ctx.aujourdHui).filter { it.date != null && !it.date.isBefore(ctx.aujourdHui) }.sortedBy { it.date }
        for (s in aVenir) {
            val e = s.ensemble?.takeIf { it.isNotEmpty() }
            s.oeuvres.mapNotNull { Correspondance.maPartie(d.correspondance, u, it, e) }.filter { it in dedans }.forEach { ordre += it }
            d.parties.filter { it.oeuvre in s.oeuvres && it.uuid in dedans }.sortedWith(compareBy({ it.ordre }, { it.uuid })).forEach { ordre += it.uuid }
        }
        val ensembles = ensemblesAvecPupitre(d, u)
        d.correspondance.repertoires.filter { !it.supprime && it.statut != "archive" && it.ensemble in ensembles && it.oeuvre != null }.forEach { r ->
            Correspondance.maPartie(d.correspondance, u, r.oeuvre!!, r.ensemble)?.takeIf { it in dedans }?.let { ordre += it }
        }
        d.parties.filter { it.uuid in dedans }.sortedWith(compareBy({ it.oeuvre ?: "" }, { it.ordre }, { it.uuid })).forEach { ordre += it.uuid }

        val vus = HashSet<String>()
        return ordre.mapNotNull { d.fichiers[it] }.filter { it.sha256.isNotEmpty() && it.taille > 0 && vus.add(it.sha256) }
    }

    // --- Retrait (§12.4) ---

    /** Un PDF présent sur la tablette, avec la date où il est sorti du périmètre (null : dedans). */
    data class FichierLocal(val sha256: String, val horsPerimetreDepuis: Instant?)

    /**
     * Ce qu'une passe de retrait décide : les dates à poser ou à effacer, les fichiers à supprimer, et si
     * le garde-fou des 50 % a tout bloqué (à noter au journal).
     */
    data class PlanRetrait(
        val sortis: Set<String>,
        val revenus: Set<String>,
        val aSupprimer: List<String>,
        val gardeFou: Boolean,
    )

    const val JOURNAL_GARDE_FOU = "garde-fou : la passe de retrait aurait retiré plus de la moitié des partitions, rien n'a été retiré"

    /**
     * §12.4 : un PDF sorti du périmètre n'est supprimé que si la sortie date de plus de 7 jours, que sa
     * partie n'est pas ouverte, que l'appli n'est pas en mode scène, que la partie n'appartient à aucune
     * setlist datée d'aujourd'hui ou plus tard, n'est pas un favori et n'a pas été ouverte depuis moins
     * de 30 jours. Une passe qui retirerait plus de 50 % des fichiers locaux ne retire rien. Les
     * annotations, elles, ne sont jamais touchées.
     *
     * `liberation` : action « Libérer de la place » demandée par la personne (après une confirmation qui
     * montre le nombre de partitions et la place gagnée). Les mêmes protections s'appliquent, sauf le
     * délai de 7 jours (un fichier qui vient de sortir du périmètre peut partir) ; le garde-fou des
     * 50 % ne s'applique pas, puisque c'est une personne qui a vu la liste et décidé.
     */
    fun planifierRetrait(
        d: Donnees,
        ctx: Contexte,
        locaux: List<FichierLocal>,
        partiesOuvertes: Set<String>,
        modeScene: Boolean,
        liberation: Boolean = false,
    ): PlanRetrait {
        val dedans = parties(d, ctx).mapNotNull { d.fichiers[it]?.sha256 }.toSet()
        val sortis = locaux.filter { it.sha256 !in dedans && it.horsPerimetreDepuis == null }.map { it.sha256 }.toSet()
        val revenus = locaux.filter { it.sha256 in dedans && it.horsPerimetreDepuis != null }.map { it.sha256 }.toSet()
        if (modeScene) return PlanRetrait(sortis, revenus, emptyList(), false)

        val partiesDuFichier = d.fichiers.entries.groupBy({ it.value.sha256 }, { it.key })
        val oeuvreDe = d.parties.associate { it.uuid to it.oeuvre }
        val oeuvresSetlistsAVenir = d.setlists.filter { !it.supprime && it.date != null && !it.date.isBefore(ctx.aujourdHui) }.flatMap { it.oeuvres }.toSet()
        val oeuvresFavorites = d.favoris.filter { !it.supprime }.mapNotNull { it.oeuvre }.toSet()
        val limiteOuverture = ctx.maintenant.minus(Duration.ofDays(JOURS_OUVERTURE))
        val limiteSortie = ctx.maintenant.minus(Duration.ofDays(JOURS_AVANT_RETRAIT))

        fun protegee(partie: String): Boolean {
            val oeuvre = oeuvreDe[partie]
            return partie in partiesOuvertes ||
                (oeuvre != null && (oeuvre in oeuvresSetlistsAVenir || oeuvre in oeuvresFavorites)) ||
                ctx.ouvertures[partie]?.isAfter(limiteOuverture) == true
        }

        val aSupprimer = locaux.filter { f ->
            val depuis = f.horsPerimetreDepuis
            val delaiEcoule = liberation || (depuis != null && depuis.isBefore(limiteSortie))
            f.sha256 !in dedans && delaiEcoule && (partiesDuFichier[f.sha256] ?: emptyList()).none { protegee(it) }
        }.map { it.sha256 }
        if (!liberation && locaux.isNotEmpty() && aSupprimer.size * 2 > locaux.size) return PlanRetrait(sortis, revenus, emptyList(), true)
        return PlanRetrait(sortis, revenus, aSupprimer, false)
    }
}
