package fr.partitions.lecteur.lecture

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.OuverturePartie
import fr.partitions.lecteur.donnees.PartieDetaillee
import fr.partitions.lecteur.donnees.SetlistDetaillee
import fr.partitions.lecteur.donnees.ligneLocale
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.navigation.OeuvreSetlist
import fr.partitions.noyau.perimetre.Correspondance
import fr.partitions.noyau.perimetre.LignesPerimetre
import fr.partitions.noyau.synchro.OutilsJson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.io.File
import java.time.LocalDate
import java.time.ZoneId

/** Une partie proposée par le sélecteur rapide (§12.6). */
data class PartieProposee(
    val uuid: String,
    val libelle: String,
    /** Le PDF est sur la tablette (sinon : grisée « pas sur la tablette »). */
    val presente: Boolean,
    /** Elle correspond à l'un de mes pupitres (§7.1). */
    val correspond: Boolean,
)

/**
 * Ce que le lecteur lit dans la base locale (jamais le réseau) : la partie, la setlist ou la
 * partition reçue de la route, sous forme de `Flow` (une synchro ou une écriture locale met l'écran
 * à jour), et les autres parties de l'œuvre pour le sélecteur rapide.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ChargementLecture(private val conteneur: Conteneur) {
    private val bibliotheque get() = conteneur.bibliotheque
    private val base get() = conteneur.base

    /** Le contenu de la route ; null : introuvable (supprimé, pas sur la tablette). */
    fun contenu(route: RouteLecture): Flow<ContenuLecture?> = when {
        route.setlist != null -> setlist(route.setlist, route.element)
        route.recue != null -> recue(route.recue)
        route.partie != null -> partie(route.partie)
        else -> flowOf(null)
    }

    /** Position où rouvrir une partie hors setlist (Lecture.derniere_position, L11). */
    suspend fun dernierePosition(partie: String): Int = bibliotheque.positions().first()[partie] ?: 0

    private fun partieLue(p: PartieDetaillee) = PartieLue(
        uuid = p.uuid, oeuvre = p.oeuvre, titre = p.titreOeuvre, libelle = p.libelle, fichier = p.fichier,
        reglages = p.donnees.pages, ordreLecture = p.donnees.ordreLecture, rognageIndependant = p.donnees.rognageIndependant,
        modifiable = true, nbPagesFiche = p.donnees.fichier.nbPages.takeIf { it > 0 } ?: p.donnees.pages.size,
    )

    private fun partie(uuid: String): Flow<ContenuLecture?> = bibliotheque.partie(uuid).map { p ->
        p?.let { ContenuLecture.Partie(partieLue(it)) }
    }

    /** Une partie prête à lire (pour le sélecteur rapide), ou null. */
    suspend fun partieSeule(uuid: String): PartieLue? = bibliotheque.partie(uuid).first()?.let { partieLue(it) }

    private fun fichierRecu(envoi: EnvoiImport): File? =
        File(conteneur.dossiers.racine, envoi.cheminAffichage ?: envoi.chemin).takeIf { it.isFile }

    /** Une partition reçue sur la tablette : ses annotations portent l'uuid de sa future partie (§12.11). */
    private fun recueLue(envoi: EnvoiImport, titre: String? = null) = PartieLue(
        uuid = envoi.uuidPartie, oeuvre = null,
        titre = titre?.takeIf { it.isNotBlank() } ?: envoi.nom.substringBeforeLast('.'),
        libelle = TEXTE_RECUE, fichier = fichierRecu(envoi), modifiable = false, nbPagesFiche = envoi.nbPages,
    )

    private fun recue(uuid: String): Flow<ContenuLecture?> = base.envois().fluxParUuid(uuid).map { envoi ->
        envoi?.takeIf { it.etat != EtatsEnvoi.SUPPRIMEE }?.let { ContenuLecture.Partie(recueLue(it)) }
    }.flowOn(conteneur.io)

    private fun setlist(uuid: String, element: String?): Flow<ContenuLecture?> =
        bibliotheque.setlist(uuid).flatMapLatest { s ->
            if (s == null) return@flatMapLatest flowOf(null)
            val uuidsParties = s.elements.mapNotNull { (it.oeuvre?.maPartie as? MaPartie.Partie)?.uuid }.distinct()
            val parties: Flow<List<PartieDetaillee?>> =
                if (uuidsParties.isEmpty()) flowOf(emptyList()) else combine(uuidsParties.map { bibliotheque.partie(it) }) { it.toList() }
            parties.map { liste -> preparerSetlist(s, element, liste.filterNotNull()) }
        }

    private suspend fun preparerSetlist(s: SetlistDetaillee, element: String?, parties: List<PartieDetaillee>): ContenuLecture.Setlist =
        withContext(conteneur.io) {
            val oeuvres = HashMap<String, OeuvreSetlist>()
            val maPartie = HashMap<String, String?>()
            for (e in s.elements) {
                val uuidOeuvre = s.donnees.elements.firstOrNull { it.cle == e.cle }?.oeuvre ?: continue
                val resolue = e.oeuvre
                if (resolue != null) {
                    oeuvres[uuidOeuvre] = OeuvreSetlist(resolue.titre)
                    maPartie[uuidOeuvre] = when (val m = resolue.maPartie) {
                        is MaPartie.Partie -> m.uuid
                        MaPartie.Tacet -> Correspondance.TACET
                        MaPartie.Aucune -> null
                    }
                } else {
                    // Œuvre à la corbeille (connue mais supprimée) ou purgée (inconnue) : le noyau distingue.
                    base.oeuvres().parUuid(uuidOeuvre)?.let { o -> if (o.sync.supprime) oeuvres[uuidOeuvre] = OeuvreSetlist(o.titre, supprime = true) }
                }
            }
            val recues = s.elements.filter { it.type == "fichier" && it.import != null }.mapNotNull { e ->
                base.envois().parUuid(e.import!!)?.takeIf { it.etat != EtatsEnvoi.SUPPRIMEE && fichierRecu(it) != null }
                    ?.let { e.import to recueLue(it, e.titre) }
            }.toMap()
            val aujourdHui = LocalDate.ofInstant(conteneur.horloges.maintenant(), ZoneId.systemDefault())
            ContenuLecture.Setlist(
                uuid = s.resume.uuid,
                titre = s.resume.titre,
                ensemble = s.resume.ensemble,
                elements = s.donnees.elements,
                oeuvres = oeuvres,
                maPartie = maPartie,
                parties = parties.associate { it.uuid to partieLue(it) },
                recues = recues,
                element = element,
                concertDuJour = s.resume.type == "concert" && s.resume.date == aujourdHui,
            )
        }

    /**
     * Les autres parties de l'œuvre (§12.6, sélecteur rapide) : d'abord celles qui correspondent à mes
     * pupitres (§7.1, règle du noyau ; dans la formation `ensemble` si elle est donnée), puis les autres.
     */
    suspend fun autresParties(oeuvre: String, ensemble: String?): List<PartieProposee> {
        val fiche = bibliotheque.ficheOeuvre(oeuvre, ensemble).first() ?: return emptyList()
        val moi = bibliotheque.moi().first()
        val donnees = withContext(conteneur.io) {
            val lignes = base.instruments().toutes().map { ligneLocale(TypesObjet.INSTRUMENT, it.uuid, it.sync) } +
                base.parties().toutes().map { ligneLocale(TypesObjet.PARTIE, it.uuid, it.sync) } +
                base.pupitres().toutes().map { ligneLocale(TypesObjet.PUPITRE, it.uuid, it.sync) }
            LignesPerimetre.depuis(lignes).correspondance
        }
        val miens = donnees.pupitres.filter { moi != null && it.utilisateur == moi && !it.supprime }
        val pupitres = miens.filter { ensemble == null || it.ensemble == ensemble }.ifEmpty { miens }
        return fiche.parties.filter { !it.remplacee }.map { p ->
            val c = donnees.partiesParUuid[p.uuid]
            val correspond = c != null && pupitres.any { Correspondance.correspond(c, it, donnees.instrumentsParUuid) }
            PartieProposee(p.uuid, p.libelle, p.presente, correspond)
        }.sortedBy { !it.correspond }
    }

    companion object {
        const val TEXTE_RECUE = "Partition reçue"
    }
}

/**
 * Les écritures du lecteur, toutes par l'API d'écriture locale (`conteneur.ecritures`, qui fait monter
 * `version_locale`) : position de lecture, coupure, rotation, rognage, ordre de lecture. Une écriture
 * impossible (tablette pas encore appairée…) ne bloque jamais la lecture : elle est notée au journal
 * et, hors scène, signalée sans fenêtre.
 */
class EcrituresLecture(private val conteneur: Conteneur, private val delaiPositionMs: Long = DELAI_POSITION_MS) {
    private var positionEnAttente: Pair<String, Int>? = null
    private var minuteur: Job? = null

    private fun ecrire(quoi: String, bloc: suspend () -> Unit) {
        conteneur.portee.launch {
            try {
                bloc()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                conteneur.journal("attention", "Lecteur : $quoi impossible (${e.message})")
                conteneur.gardien.signaler(
                    Signalement("Le réglage n'a pas pu être enregistré sur la tablette. La lecture continue ; réessayez plus tard."),
                )
            }
        }
    }

    /**
     * Mémorise la position lue (L11), quelques secondes après le dernier changement : tourner dix
     * pages de suite ne fait qu'une écriture.
     */
    fun position(partie: String, position: Int) {
        positionEnAttente = partie to position
        minuteur?.cancel()
        minuteur = conteneur.portee.launch {
            delay(delaiPositionMs)
            enregistrerPosition()
        }
    }

    /** Écrit tout de suite la position en attente (fermeture du lecteur). */
    fun enregistrerPosition() {
        val (partie, position) = positionEnAttente ?: return
        positionEnAttente = null
        minuteur?.cancel()
        ecrire("enregistrement de la position") { conteneur.ecritures.enregistrerLecture(partie, position) }
    }

    /** La partie vient d'être ouverte (parties récentes ; périmètre : ouvertes depuis moins de 30 jours). */
    fun ouverture(partie: String) = ecrire("note d'ouverture") {
        withContext(conteneur.io) {
            conteneur.base.ouvertures().ecrire(OuverturePartie(partie, OutilsJson.texteDate(conteneur.horloges.maintenant())))
        }
    }

    fun coupure(partie: String, page: Int, valeur: Double) = ecrire("enregistrement de la coupure") {
        conteneur.ecritures.modifierPages(partie, mapOf(page to buildJsonObject { put("coupure", JsonPrimitive(valeur)) }))
    }

    fun rotation(partie: String, page: Int, rotation: Int) = ecrire("enregistrement de la rotation") {
        conteneur.ecritures.modifierPages(partie, mapOf(page to buildJsonObject { put("rotation", JsonPrimitive(rotation)) }))
    }

    /** Rognage manuel [x0, y0, x1, y1] (repère des annotations) ; null : retour au rognage automatique. */
    fun rognage(partie: String, page: Int, boite: List<Double>?) = ecrire("enregistrement du rognage") {
        val valeur = boite?.let { b -> JsonArray(b.map { JsonPrimitive(SessionLecture.arrondir(it)) }) } ?: JsonNull
        conteneur.ecritures.modifierPages(partie, mapOf(page to buildJsonObject { put("rognage", valeur) }))
    }

    fun ordreLecture(partie: String, ordre: List<Int>?) = ecrire("enregistrement de l'ordre de lecture") {
        conteneur.ecritures.modifierOrdreLecture(partie, ordre)
    }

    companion object {
        const val DELAI_POSITION_MS = 3_000L
    }
}
