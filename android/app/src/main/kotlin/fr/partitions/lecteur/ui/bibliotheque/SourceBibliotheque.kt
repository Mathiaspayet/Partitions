package fr.partitions.lecteur.ui.bibliotheque

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.donnees.LigneInstrument
import fr.partitions.lecteur.donnees.LignePartie
import fr.partitions.lecteur.donnees.OeuvreResume
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.donnees.ligneLocale
import fr.partitions.lecteur.donnees.objetJson
import fr.partitions.lecteur.ui.setlists.CalculEtatSetlist
import fr.partitions.lecteur.ui.setlists.EtatSetlistHorsLigne
import fr.partitions.noyau.modeles.DonneesInstrument
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesPupitre
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.perimetre.Correspondance
import fr.partitions.noyau.perimetre.Familles
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.regles.Libelles
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.serialization.KSerializer
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** Un pupitre de la personne de la tablette (« Clarinette en Si♭ 1 » à l'harmonie). */
data class MonPupitre(val uuid: String, val ensemble: String?, val libelle: String, val principal: Boolean, val instrument: String = "")

/** Une formation sur l'écran d'accueil : la taille de son répertoire (dont ce que j'ai archivé) et mes pupitres. */
data class FormationAccueil(val formation: Formation, val nbOeuvres: Int, val mesPupitres: List<MonPupitre>, val nbArchives: Int = 0) {
    val nbEnCours: Int get() = nbOeuvres - nbArchives

    /** Je joue dans cette formation (j'y ai au moins un pupitre). */
    val mienne: Boolean get() = mesPupitres.isNotEmpty()
}

/** Les œuvres et toutes les parties, lues ENSEMBLE (pas de libellé « Ma partie » provisoire à l'affichage). */
data class Catalogue(val oeuvres: List<OeuvreResume>, val parties: Map<String, PartieResume>)

/** Une partie ouverte récemment sur cette tablette, avec le titre de son œuvre. `court` : son nom sous une vignette (« Alto 1 »). */
data class Recente(val partie: PartieResume, val titreOeuvre: String, val derniere: Instant, val court: String = partie.libelle)

/**
 * Les lectures propres aux écrans de la bibliothèque, en plus de [fr.partitions.lecteur.donnees.LectureBibliotheque] :
 * libellés de toutes les parties, mes pupitres, formations avec leur répertoire, récents et état
 * hors ligne des setlists. Tout vient de la base locale (aucun réseau) et se met à jour tout seul.
 *
 * Lecture seulement : les écritures passent TOUJOURS par `conteneur.ecritures`.
 */
class SourceBibliotheque(private val conteneur: Conteneur) {
    private val base = conteneur.base
    private val lecture = conteneur.bibliotheque

    private fun <T> lire(texte: String, serialiseur: KSerializer<T>, defaut: T): T =
        runCatching { JsonApi.decodeFromJsonElement(serialiseur, objetJson(texte)) }.getOrDefault(defaut)

    /** Le jour d'aujourd'hui sur la tablette (horloge de l'appli : figée dans les tests). */
    fun aujourdHui(): LocalDate = conteneur.horloges.maintenant().atZone(ZoneId.systemDefault()).toLocalDate()

    private fun instrumentLibelle(ligne: LigneInstrument?): Libelles.InstrumentLibelle? = ligne?.let {
        Libelles.InstrumentLibelle(it.nom, lire(it.sync.donnees, DonneesInstrument.serializer(), DonneesInstrument()).cleDefaut)
    }

    /** Libellé affiché d'une partie : celui du NAS, sinon le libellé automatique du noyau. */
    private fun libelle(ligne: LignePartie, donnees: DonneesPartie, instruments: Map<String, LigneInstrument>): String {
        if (ligne.libelle.isNotBlank()) return ligne.libelle
        return Libelles.libelleAuto(
            donnees.type, donnees.transposition, donnees.cle, donnees.pupitre, donnees.tonalite,
            instrumentLibelle(donnees.instrument?.let { instruments[it] }),
        )
    }

    /** Toutes les parties visibles, par uuid : libellé, nombre de pages, PDF présent sur la tablette. */
    fun parties(): Flow<Map<String, PartieResume>> = combine(
        base.parties().fluxActives(),
        base.instruments().fluxToutes(),
        base.fichiers().fluxPresents(),
    ) { parties, instruments, presents ->
        val parUuid = instruments.associateBy { it.uuid }
        val ici = presents.toSet()
        parties.associate { p ->
            val donnees = lire(p.sync.donnees, DonneesPartie.serializer(), DonneesPartie())
            p.uuid to PartieResume(
                uuid = p.uuid, oeuvre = p.oeuvre, libelle = libelle(p, donnees, parUuid), type = p.type, ordre = p.ordre,
                sha256 = p.sha256, nbPages = p.nbPages, presente = p.sha256.isNotEmpty() && p.sha256 in ici,
                remplacee = p.remplaceePar != null,
            )
        }
    }.flowOn(Dispatchers.Default)

    /** Les œuvres (celles du répertoire de `ensemble`, ou toutes) avec les parties, en une seule lecture. */
    fun catalogue(ensemble: String? = null): Flow<Catalogue> = combine(lecture.oeuvres(ensemble), parties()) { o, p -> Catalogue(o, p) }

    /** Les pupitres de la personne de la tablette, le principal d'abord. */
    fun mesPupitres(): Flow<List<MonPupitre>> = combine(
        lecture.moi(),
        base.pupitres().fluxActives(),
        base.instruments().fluxToutes(),
    ) { moi, pupitres, instruments ->
        val parUuid = instruments.associateBy { it.uuid }
        pupitres.filter { moi != null && it.utilisateur == moi }.map { p ->
            val d = lire(p.sync.donnees, DonneesPupitre.serializer(), DonneesPupitre())
            val instrument = instrumentLibelle(p.instrument?.let { parUuid[it] })
            MonPupitre(
                uuid = p.uuid,
                ensemble = p.ensemble,
                libelle = if (instrument == null) d.pupitre.trim() else Libelles.libelleAuto("partie", d.transposition, d.cle, d.pupitre, "", instrument),
                principal = d.principal,
                instrument = instrument?.nom.orEmpty(),
            )
        }.sortedWith(compareBy({ !it.principal }, { it.libelle }, { it.uuid }))
    }.distinctUntilChanged()

    /**
     * Les formations visibles (non archivées), mes formations d'abord, chacune avec le nombre
     * d'œuvres de son répertoire présentes sur la tablette.
     */
    fun formations(): Flow<List<FormationAccueil>> = combine(
        lecture.formations(),
        base.repertoires().fluxActives(),
        base.oeuvres().fluxActives(),
        mesPupitres(),
        lecture.archives(),
    ) { formations, repertoires, oeuvres, pupitres, archives ->
        val visibles = oeuvres.map { it.uuid }.toSet()
        val morceaux = repertoires.filter { it.oeuvre in visibles && it.ensemble != null }
            .groupBy { it.ensemble!! }.mapValues { (_, lignes) -> lignes.mapNotNull { it.oeuvre }.toSet() }
        formations.map { f ->
            val siens = morceaux[f.uuid].orEmpty()
            FormationAccueil(f, siens.size, pupitres.filter { it.ensemble == f.uuid }, nbArchives = siens.count { f.uuid in archives[it].orEmpty() })
        }
            .sortedWith(compareBy({ !it.mienne }, { it.formation.nom.lowercase() }))
    }

    /** Les parties ouvertes récemment (seulement celles encore visibles), les plus récentes d'abord. */
    fun recentes(limite: Int = 20): Flow<List<Recente>> = combine(
        lecture.recentes(limite),
        parties(),
        base.oeuvres().fluxActives(),
        base.parties().fluxActives(),
        base.instruments().fluxToutes(),
    ) { recentes, parties, oeuvres, lignes, instruments ->
        val titres = oeuvres.associate { it.uuid to it.titre }
        val siennes = recentes.mapNotNullTo(HashSet()) { parties[it.partie]?.oeuvre }
        val donnees = LignesPerimetre.depuis(
            lignes.filter { it.oeuvre in siennes }.map { ligneLocale(TypesObjet.PARTIE, it.uuid, it.sync) } +
                instruments.map { ligneLocale(TypesObjet.INSTRUMENT, it.uuid, it.sync) },
        ).correspondance
        recentes.mapNotNull { r ->
            val p = parties[r.partie] ?: return@mapNotNull null
            val titre = titres[p.oeuvre] ?: return@mapNotNull null
            Recente(p, titre, r.derniere, libelleCourt(donnees, p.uuid) ?: p.libelle)
        }
    }.flowOn(Dispatchers.Default)

    /** « Alto 1 » : le même nom court que dans la page d'une formation (§7.4), parmi les parties de sa famille d'instruments. */
    private fun libelleCourt(donnees: Correspondance.Donnees, uuid: String): String? {
        val instruments = donnees.instrumentsParUuid
        val partie = donnees.partiesParUuid[uuid] ?: return null
        val famille = instruments[partie.instrument]?.let(Familles::groupeDe)
        val parentes = donnees.parties.filter { it.oeuvre == partie.oeuvre && Familles.enService(it) && instruments[it.instrument]?.let(Familles::groupeDe) == famille }
        return Familles.libellesCourts(parentes, instruments).getOrNull(parentes.indexOf(partie))
    }

    /** Les partitions reçues sur la tablette et pas encore rangées (rubrique « Reçues »). */
    fun recues(): Flow<List<EnvoiImport>> = lecture.recues()

    /** Les setlists à venir (aujourd'hui compris), par date, puis les sans-date. */
    fun setlistsAVenir(jour: LocalDate = aujourdHui()): Flow<List<SetlistResume>> = lecture.setlists().map { liste ->
        liste.filter { it.date == null || !it.date.isBefore(jour) }
    }

    /**
     * Les setlists de l'accueil, chacune avec son état hors ligne. Les deux arrivent ensemble : quand une setlist s'ajoute
     * ou change de jour, l'accueil garde la réponse d'avant jusqu'à la nouvelle, complète. Lus à part, un état repartait
     * de zéro, et la carte à la une se montrait vide, « Jouer la setlist » éteint, le temps du calcul.
     */
    @OptIn(ExperimentalCoroutinesApi::class)
    internal fun setlistsAccueil(suivantes: Int, jour: LocalDate): Flow<SetlistsAccueil> = setlistsAVenir(jour).distinctUntilChanged().flatMapLatest { aVenir ->
        val choix = SetlistsAccueil.choisir(aVenir, jour, suivantes)
        // Effacée entre les deux lectures, une setlist n'a pas d'état : la liste sans elle suit aussitôt.
        etatsSetlists(choix.montrees).filter { it.keys.containsAll(choix.montrees) }.map(choix::avec)
    }

    /** L'état hors ligne d'une setlist (« Prête hors ligne » ou « N problèmes »), élément par élément. */
    fun etatSetlist(uuid: String): Flow<EtatSetlistHorsLigne?> = combine(
        lecture.setlist(uuid),
        parties(),
        lecture.recues(),
    ) { detail, parties, recues ->
        detail?.let { CalculEtatSetlist.calculer(it, parties, recues.associate { r -> r.uuid to r.nbPages }) }
    }.flowOn(Dispatchers.Default)

    /** Les setlists où ce morceau est déjà. */
    fun setlistsAvec(oeuvre: String): Flow<Set<String>> = base.setlists().fluxActives().map { lignes ->
        lignes.filter { l -> lire(l.sync.donnees, DonneesSetlist.serializer(), DonneesSetlist()).elements.any { it.oeuvre == oeuvre } }.map { it.uuid }.toSet()
    }.flowOn(Dispatchers.Default)

    /** L'état hors ligne de plusieurs setlists (liste des setlists, accueil), par uuid. */
    fun etatsSetlists(uuids: List<String>): Flow<Map<String, EtatSetlistHorsLigne>> {
        if (uuids.isEmpty()) return flowOf(emptyMap())
        val details = combine(uuids.map { lecture.setlist(it) }) { it.toList() }
        return combine(details, parties(), lecture.recues()) { liste, parties, recues ->
            val pages = recues.associate { r -> r.uuid to r.nbPages }
            liste.filterNotNull().associate { d -> d.resume.uuid to CalculEtatSetlist.calculer(d, parties, pages) }
        }.flowOn(Dispatchers.Default)
    }
}
