package fr.partitions.lecteur.annotations

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonObject

/** Une annotation recopiée (pour la recréer après une suppression annulée). */
data class CopieAnnotation(val partie: String, val page: Int, val type: String, val dessin: JsonObject)

/** Une écriture faite par la personne, telle que l'historique sait la défaire et la refaire. */
sealed interface Operation {
    data class Creation(val uuid: String, val copie: CopieAnnotation) : Operation
    data class Suppression(val uuid: String, val copie: CopieAnnotation) : Operation
    data class Modification(val uuid: String, val avant: JsonObject, val apres: JsonObject) : Operation
}

/**
 * Ce que l'historique demande à la base pour défaire ou refaire (le service passe par
 * conteneur.ecritures : chaque écriture fait monter `version_locale` et part au NAS à la synchro).
 */
interface EcrivainAnnotations {
    /** Crée une annotation et renvoie son uuid (toujours NOUVEAU, voir [Historique]). */
    suspend fun creer(copie: CopieAnnotation): String

    /** Supprime une annotation ; faux si elle n'existe plus (supprimée entre-temps, par la synchro…). */
    suspend fun supprimer(uuid: String): Boolean

    /** Remplace le dessin d'une annotation ; faux si elle n'existe plus. */
    suspend fun remplacerDessin(uuid: String, dessin: JsonObject): Boolean
}

/**
 * Annuler / rétablir (A1). Chaque action de la personne (un trait, un coup de gomme, un déplacement
 * de plusieurs annotations…) est UNE entrée, défaite d'un seul appui.
 *
 * Défaire une suppression recrée l'annotation sous un NOUVEL uuid : sur le NAS, une annotation
 * supprimée le reste (une modification reçue sur une annotation supprimée perd, §6.4.3). L'historique
 * garde la correspondance ancien uuid → nouveau pour que les entrées suivantes visent la bonne annotation.
 * Rien n'est jamais effacé de la base : une suppression est une pierre tombale envoyée au NAS.
 */
class Historique(private val limite: Int = 100) {
    private val passe = ArrayDeque<List<Operation>>()
    private val futur = ArrayDeque<List<Operation>>()
    private val alias = HashMap<String, String>()
    private val verrou = Mutex()

    val peutAnnuler: Boolean get() = passe.isNotEmpty()
    val peutRefaire: Boolean get() = futur.isNotEmpty()

    /** L'uuid actuel d'une annotation (après d'éventuelles recréations). */
    fun courant(uuid: String): String {
        var u = uuid
        var tours = 0
        while (true) {
            val suivant = alias[u] ?: return u
            u = suivant
            if (++tours > 10_000) return u // garde-fou : jamais de boucle infinie
        }
    }

    /** Note une action faite (une liste vide n'est pas notée). Le « rétablir » est oublié. */
    suspend fun noter(action: List<Operation>) = verrou.withLock {
        if (action.isEmpty()) return@withLock
        passe.addLast(action)
        while (passe.size > limite) passe.removeFirst()
        futur.clear()
    }

    /** Défait la dernière action. Faux s'il n'y avait rien à défaire. */
    suspend fun annuler(e: EcrivainAnnotations): Boolean = verrou.withLock {
        val action = passe.removeLastOrNull() ?: return@withLock false
        for (op in action.asReversed()) defaire(op, e)
        futur.addLast(action)
        true
    }

    /** Refait la dernière action défaite. Faux s'il n'y avait rien à refaire. */
    suspend fun refaire(e: EcrivainAnnotations): Boolean = verrou.withLock {
        val action = futur.removeLastOrNull() ?: return@withLock false
        for (op in action) refaireOp(op, e)
        passe.addLast(action)
        true
    }

    /** Oublie tout (changement de compte, effacement des données). */
    suspend fun vider() = verrou.withLock {
        passe.clear()
        futur.clear()
        alias.clear()
    }

    private suspend fun recreer(uuid: String, copie: CopieAnnotation, e: EcrivainAnnotations) {
        val ancien = courant(uuid)
        val nouveau = e.creer(copie)
        if (nouveau != ancien) alias[ancien] = nouveau
    }

    private suspend fun defaire(op: Operation, e: EcrivainAnnotations) {
        when (op) {
            is Operation.Creation -> e.supprimer(courant(op.uuid))
            is Operation.Suppression -> recreer(op.uuid, op.copie, e)
            is Operation.Modification -> e.remplacerDessin(courant(op.uuid), op.avant)
        }
    }

    private suspend fun refaireOp(op: Operation, e: EcrivainAnnotations) {
        when (op) {
            is Operation.Creation -> recreer(op.uuid, op.copie, e)
            is Operation.Suppression -> e.supprimer(courant(op.uuid))
            is Operation.Modification -> e.remplacerDessin(courant(op.uuid), op.apres)
        }
    }
}
