package fr.partitions.lecteur.donnees

import fr.partitions.noyau.modeles.DonneesInstrument
import fr.partitions.noyau.modeles.DonneesOeuvre
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.perimetre.Correspondance
import fr.partitions.noyau.perimetre.Familles
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.regles.Libelles
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.JsonObject
import java.time.Instant
import java.time.LocalDate

/**
 * Lectures de la base pour l'interface, sous forme de `Flow` : l'écran se met à jour tout seul quand
 * la synchro ou une écriture locale change quelque chose. Tout est calculé à partir des données
 * locales : rien ne dépend du réseau.
 *
 * Les objets supprimés sont cachés, et un objet dont le parent n'est pas (encore) sur la tablette
 * aussi (jointure interne, §12.3 règle 6). « Ma partie » est résolue par le noyau (§7.2).
 */
class LectureBibliotheque(
    private val base: BaseLecteur,
    private val dossiers: Dossiers,
    private val calcul: CoroutineDispatcher = Dispatchers.Default,
) {
    private fun <T> lire(texte: String, serialiseur: KSerializer<T>, defaut: T): T =
        runCatching { JsonApi.decodeFromJsonElement(serialiseur, objetJson(texte)) }.getOrDefault(defaut)

    /** L'état de la synchro (profil, dernière synchro, jeton refusé…). */
    fun etatSynchro(): Flow<EtatSynchro> = base.etatSynchro().flux().map { etatSynchro(it) }.distinctUntilChanged()

    /** uuid du profil de la tablette (null : pas encore appairée). */
    fun moi(): Flow<String?> = etatSynchro().map { it.utilisateur }.distinctUntilChanged()

    fun profils(): Flow<List<Profil>> = base.utilisateurs().fluxActives().map { lignes ->
        lignes.map { Profil(it.uuid, it.nomAffiche, it.couleur) }
    }

    fun formations(archivees: Boolean = false): Flow<List<Formation>> = base.ensembles().fluxActives().map { lignes ->
        lignes.filter { archivees || !it.archive }.map { Formation(it.uuid, it.nom, it.type, it.couleur, it.archive) }
    }

    /** Ce qu'il faut au noyau pour résoudre « ma partie » (instruments, parties, pupitres, choix, répertoires). */
    private fun correspondance(): Flow<Correspondance.Donnees> = combine(
        base.instruments().fluxToutes(),
        base.parties().fluxToutes(),
        base.pupitres().fluxToutes(),
        base.choixParties().fluxToutes(),
        base.repertoires().fluxToutes(),
    ) { instruments, parties, pupitres, choix, repertoires ->
        val lignes = instruments.map { ligneLocale(TypesObjet.INSTRUMENT, it.uuid, it.sync) } +
            parties.map { ligneLocale(TypesObjet.PARTIE, it.uuid, it.sync) } +
            pupitres.map { ligneLocale(TypesObjet.PUPITRE, it.uuid, it.sync) } +
            choix.map { ligneLocale(TypesObjet.CHOIX_PARTIE, it.uuid, it.sync) } +
            repertoires.map { ligneLocale(TypesObjet.REPERTOIRE, it.uuid, it.sync) }
        LignesPerimetre.depuis(lignes).correspondance
    }

    private fun presents(): Flow<Set<String>> = base.fichiers().fluxPresents().map { it.toSet() }.distinctUntilChanged()

    /** Libellé affiché d'une partie : celui du NAS, sinon le libellé automatique du noyau. */
    private fun libelle(ligne: LignePartie, donnees: DonneesPartie, instruments: Map<String, LigneInstrument>): String {
        if (ligne.libelle.isNotBlank()) return ligne.libelle
        val instrument = donnees.instrument?.let { instruments[it] }?.let {
            val fiche = lire(it.sync.donnees, DonneesInstrument.serializer(), DonneesInstrument())
            Libelles.InstrumentLibelle(it.nom, fiche.cleDefaut)
        }
        return Libelles.libelleAuto(donnees.type, donnees.transposition, donnees.cle, donnees.pupitre, donnees.tonalite, instrument)
    }

    private fun partiesResumees(): Flow<List<PartieResume>> = combine(
        base.parties().fluxActives(),
        base.instruments().fluxToutes(),
        presents(),
    ) { parties, instruments, presents ->
        val parUuid = instruments.associateBy { it.uuid }
        parties.map { p ->
            val donnees = lire(p.sync.donnees, DonneesPartie.serializer(), DonneesPartie())
            PartieResume(
                uuid = p.uuid, oeuvre = p.oeuvre, libelle = libelle(p, donnees, parUuid), type = p.type, ordre = p.ordre,
                sha256 = p.sha256, nbPages = p.nbPages, presente = p.sha256.isNotEmpty() && p.sha256 in presents,
                remplacee = p.remplaceePar != null,
            )
        }
    }

    /** Ce que la personne de la tablette a archivé : œuvre -> les formations où elle l'est. */
    fun archives(): Flow<Map<String, Set<String>>> = combine(moi(), base.morceauxArchives().fluxActives()) { moi, lignes ->
        lignes.filter { it.utilisateur == moi && it.oeuvre != null && it.ensemble != null }
            .groupBy({ it.oeuvre!! }, { it.ensemble!! }).mapValues { it.value.toSet() }
    }.distinctUntilChanged()

    /** Ce que la personne a rangé pour elle : ses favoris et ses morceaux archivés. */
    private class Rangement(val favoris: Set<String>, val archives: Map<String, Set<String>>)

    private class Contexte(
        val moi: String?,
        val correspondance: Correspondance.Donnees,
        val rangement: Rangement,
        val parties: Map<String, PartieResume>,
        val repertoires: Map<String, Set<String>>,
    )

    private fun contexte(): Flow<Contexte> = combine(
        moi(),
        correspondance(),
        combine(favoris(), archives(), ::Rangement),
        partiesResumees(),
        base.repertoires().fluxActives(),
    ) { moi, correspondance, rangement, parties, repertoires ->
        Contexte(
            moi = moi,
            correspondance = correspondance,
            rangement = rangement,
            parties = parties.associateBy { it.uuid },
            repertoires = repertoires.filter { it.oeuvre != null && it.ensemble != null }
                .groupBy({ it.oeuvre!! }, { it.ensemble!! }).mapValues { it.value.toSet() },
        )
    }

    private fun resumer(o: LigneOeuvre, ctx: Contexte, ensemble: String?): OeuvreResume {
        val ma = ctx.moi?.let { Correspondance.maPartie(ctx.correspondance, it, o.uuid, ensemble) }
        val maPartie = when (ma) {
            null -> MaPartie.Aucune
            Correspondance.TACET -> MaPartie.Tacet
            else -> MaPartie.Partie(ma)
        }
        val disponible = when (maPartie) {
            is MaPartie.Partie -> ctx.parties[maPartie.uuid]?.presente == true
            MaPartie.Tacet -> true
            MaPartie.Aucune -> false
        }
        val formations = ctx.repertoires[o.uuid].orEmpty()
        return OeuvreResume(
            uuid = o.uuid, titre = o.titre, titreTri = o.titreTri, compositeur = o.compositeur, arrangeur = o.arrangeur,
            maPartie = maPartie, favori = o.uuid in ctx.rangement.favoris, disponible = disponible,
            formations = formations,
            // Retiré du répertoire puis remis : l'archivage est toujours là. Entre-temps, il n'a pas de sens.
            archiveeDans = ctx.rangement.archives[o.uuid].orEmpty().intersect(formations),
        )
    }

    /**
     * Les œuvres, triées par titre (sans les articles). Avec `ensemble`, seulement celles de son
     * répertoire, et « ma partie » est celle de cette formation.
     */
    fun oeuvres(ensemble: String? = null): Flow<List<OeuvreResume>> =
        combine(base.oeuvres().fluxActives(), contexte()) { oeuvres, ctx ->
            oeuvres.filter { ensemble == null || ensemble in ctx.repertoires[it.uuid].orEmpty() }.map { resumer(it, ctx, ensemble) }
        }.flowOn(calcul)

    /**
     * La liste d'une formation (§7.4, §12.9) : ses morceaux, en cours ou archivés pour moi, chacun avec ma
     * partie puis celles de la famille d'instruments choisie. `choix` : ce que le sélecteur a retenu sur
     * l'appareil (« mes instruments » s'il n'a jamais servi, ou si sa famille n'est plus dans la formation).
     */
    fun repertoire(ensemble: String, choix: Flow<String>): Flow<ListeFormation> =
        combine(base.oeuvres().fluxActives(), contexte(), choix) { oeuvres, ctx, choisi ->
            val c = ctx.correspondance
            val siennes = oeuvres.filter { ensemble in ctx.repertoires[it.uuid].orEmpty() }
            val parOeuvre = c.parties.groupBy { it.oeuvre }
            val familles = Familles.groupesPresents(siennes.flatMap { parOeuvre[it.uuid].orEmpty() }, c.instrumentsParUuid)
            val miennes = ctx.moi?.let { Familles.mesGroupes(c.pupitres, c.instrumentsParUuid, it, ensemble) }.orEmpty()
            val mesInstruments = ctx.moi?.let { Familles.mesInstruments(c.pupitres, c.instrumentsParUuid, it, ensemble) }.orEmpty()
            val groupes = Familles.groupesChoisis(choisi, miennes, familles)
            ListeFormation(
                morceaux = siennes.map { o ->
                    val resume = resumer(o, ctx, ensemble)
                    val ma = resume.maPartie
                    val parties = parOeuvre[o.uuid].orEmpty()
                    val mienne = (ma as? MaPartie.Partie)?.let { c.partiesParUuid[it.uuid] }
                    val montrees = Familles.partiesMontrees(
                        if (mienne != null && mienne.oeuvre != o.uuid) parties + mienne else parties, // choisie dans une autre œuvre
                        c.instrumentsParUuid, groupes, if (ma == MaPartie.Tacet) Correspondance.TACET else mienne?.uuid, mesInstruments,
                    )
                    val resumees = parties.mapNotNull { ctx.parties[it.uuid] }.sortedBy { it.ordre }
                    MorceauFormation(
                        oeuvre = resume,
                        archive = ensemble in resume.archiveeDans,
                        parties = montrees.parties.map { PartieBouton(it.uuid, it.libelle, it.mienne, ctx.parties[it.uuid]?.presente == true) },
                        nbParties = montrees.total,
                        vitrine = (mienne?.let { ctx.parties[it.uuid] } ?: resumees.firstOrNull { it.presente } ?: resumees.firstOrNull())?.sha256,
                    )
                },
                familles = familles,
                miennes = miennes,
                choix = when {
                    choisi == Familles.TOUS || choisi in familles -> choisi
                    miennes.isEmpty() -> Familles.TOUS
                    else -> Familles.MES_INSTRUMENTS
                },
            )
        }.flowOn(calcul)

    /** La fiche d'une œuvre (null : inconnue ou supprimée). */
    fun ficheOeuvre(oeuvre: String, ensemble: String? = null): Flow<FicheOeuvre?> =
        combine(base.oeuvres().fluxParUuid(oeuvre), contexte()) { ligne, ctx ->
            if (ligne == null || ligne.sync.supprime) return@combine null
            val c = ctx.correspondance
            val miennes = ctx.moi?.let { Familles.mesGroupes(c.pupitres, c.instrumentsParUuid, it, ensemble) }.orEmpty()
            FicheOeuvre(
                resume = resumer(ligne, ctx, ensemble),
                donnees = lire(ligne.sync.donnees, DonneesOeuvre.serializer(), DonneesOeuvre()),
                parties = ctx.parties.values.filter { it.oeuvre == oeuvre }.sortedWith(compareBy({ it.ordre }, { it.libelle }, { it.uuid })),
                mesFamilles = miennes,
                partiesDeMaFamille = c.parties.filter { p ->
                    p.oeuvre == oeuvre && c.instrumentsParUuid[p.instrument]?.let { Familles.groupeDe(it) in miennes } == true
                }.map { it.uuid }.toSet(),
            )
        }.flowOn(calcul)

    /** Une partie prête à lire (null : inconnue ou supprimée). */
    fun partie(uuid: String): Flow<PartieDetaillee?> = combine(
        base.parties().fluxParUuid(uuid),
        base.oeuvres().fluxActives(),
        base.instruments().fluxToutes(),
        presents(),
    ) { p, oeuvres, instruments, presents ->
        if (p == null || p.sync.supprime) return@combine null
        val donnees = lire(p.sync.donnees, DonneesPartie.serializer(), DonneesPartie())
        val titre = oeuvres.firstOrNull { it.uuid == p.oeuvre }?.titre ?: ""
        PartieDetaillee(
            uuid = p.uuid, oeuvre = p.oeuvre, titreOeuvre = titre,
            libelle = libelle(p, donnees, instruments.associateBy { it.uuid }), donnees = donnees,
            fichier = if (p.sha256.isNotEmpty() && p.sha256 in presents) dossiers.pdf(p.sha256) else null,
        )
    }.flowOn(calcul)

    private fun resumerSetlist(s: LigneSetlist, d: DonneesSetlist) = SetlistResume(
        uuid = s.uuid, titre = s.titre, ensemble = s.ensemble, type = s.type,
        date = s.date?.let { runCatching { LocalDate.parse(it.take(10)) }.getOrNull() }, heure = s.heure, lieu = d.lieu,
        nbMorceaux = d.elements.count { it.type == "oeuvre" },
    )

    /** Toutes les setlists visibles, par date (les sans-date à la fin), puis heure et titre. */
    fun setlists(): Flow<List<SetlistResume>> = base.setlists().fluxActives().map { lignes ->
        lignes.map { resumerSetlist(it, lire(it.sync.donnees, DonneesSetlist.serializer(), DonneesSetlist())) }
            .sortedWith(compareBy<SetlistResume>({ it.date == null }, { it.date }, { it.heure ?: "" }, { it.titre }))
    }.flowOn(calcul)

    /** Une setlist et ses éléments résolus (ma partie dans la formation de la setlist). */
    fun setlist(uuid: String): Flow<SetlistDetaillee?> =
        combine(base.setlists().fluxParUuid(uuid), base.oeuvres().fluxActives(), contexte()) { s, oeuvres, ctx ->
            if (s == null || s.sync.supprime) return@combine null
            val d = lire(s.sync.donnees, DonneesSetlist.serializer(), DonneesSetlist())
            val parUuid = oeuvres.associateBy { it.uuid }
            SetlistDetaillee(
                resume = resumerSetlist(s, d),
                donnees = d,
                elements = d.elements.map { e ->
                    ElementResolu(
                        cle = e.cle, type = e.type,
                        oeuvre = e.oeuvre?.let { parUuid[it] }?.let { resumer(it, ctx, d.ensemble) },
                        note = e.note, enchainer = e.enchainer == true, texte = e.texte, titre = e.titre, import = e.import,
                    )
                },
            )
        }.flowOn(calcul)

    /** Les annotations visibles d'une partie (de tous les comptes ; le calque choisit quoi montrer). */
    fun annotations(partie: String): Flow<List<AnnotationLocale>> = base.annotations().fluxDeLaPartie(partie).map { lignes ->
        lignes.map { a ->
            val donnees = objetJson(a.sync.donnees)
            AnnotationLocale(
                uuid = a.uuid, utilisateur = a.utilisateur, partie = a.partie, page = a.page, type = a.type,
                dessin = donnees["donnees"] as? JsonObject ?: JsonObject(emptyMap()),
                enAttente = a.sync.versionLocale > a.sync.versionEnvoyee,
            )
        }
    }.flowOn(calcul)

    /** Les œuvres favorites de la personne de la tablette. */
    fun favoris(): Flow<Set<String>> = combine(moi(), base.favoris().fluxActives()) { moi, favoris ->
        favoris.filter { it.utilisateur == moi }.mapNotNull { it.oeuvre }.toSet()
    }

    /** Dernière position de lecture de chaque partie (pour la personne de la tablette). */
    fun positions(): Flow<Map<String, Int>> = combine(moi(), base.lectures().fluxActives()) { moi, lectures ->
        lectures.filter { it.utilisateur == moi && it.partie != null }.associate { it.partie!! to it.dernierePosition }
    }

    /** Les partitions reçues sur la tablette (ni rangées ni supprimées), les plus récentes d'abord. */
    fun recues(): Flow<List<EnvoiImport>> = base.envois().fluxRecues()

    /** Les parties ouvertes récemment sur cette tablette. */
    fun recentes(limite: Int = 20): Flow<List<PartieRecente>> = base.ouvertures().fluxRecentes(limite).map { lignes ->
        lignes.mapNotNull { o -> runCatching { Instant.parse(o.derniere) }.getOrNull()?.let { PartieRecente(o.partie, it) } }
    }

    /** Changements refusés par le NAS (pour l'écran d'état de la synchro). */
    fun rejets(): Flow<List<LigneRejet>> = base.rejets().flux()

    /** Nombre d'annotations pas encore envoyées au NAS, modifiées avant `avant` (ISO 8601). */
    fun annotationsEnAttenteDepuis(avant: Instant): Flow<Int> =
        base.annotations().fluxEnAttenteDepuis(OutilsJson.texteDate(avant))
}
