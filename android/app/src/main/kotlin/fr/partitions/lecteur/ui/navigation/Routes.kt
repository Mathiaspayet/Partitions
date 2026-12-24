package fr.partitions.lecteur.ui.navigation

import kotlinx.serialization.Serializable

/*
 * Toutes les routes de l'appli (navigation typée de Navigation Compose). Chaque route appartient à un
 * module, qui écrit l'écran correspondant DANS SON paquet ; ce fichier ne change que pour ajouter une
 * route (voir docs/architecture.md, « Structure de l'appli »).
 */

// --- premierlancement ---
@Serializable data object RoutePremierLancement

// --- appairage --- (lien : le lien partitions://appairer?… reçu, pour pré-remplir l'écran)
@Serializable data class RouteAppairage(val lien: String? = null)

// --- synchro ---
@Serializable data object RoutePremiereSynchro

// --- ui/bibliotheque ---
@Serializable data object RouteBibliotheque
@Serializable data class RouteFormation(val ensemble: String)
@Serializable data object RouteRecherche

// --- ui/oeuvre --- (ensemble : la formation d'où l'on vient, pour « ma partie »)
@Serializable data class RouteOeuvre(val oeuvre: String, val ensemble: String? = null)

// --- ui/setlists --- (RouteEditionSetlist sans setlist : nouvelle setlist, avec déjà le morceau `oeuvre` et la formation `ensemble` d'où l'on vient)
@Serializable data object RouteSetlists
@Serializable data class RouteSetlist(val setlist: String)
@Serializable data class RouteEditionSetlist(val setlist: String? = null, val oeuvre: String? = null, val ensemble: String? = null)

// --- lecture ---
/**
 * Ouvrir le lecteur : une partie seule (`partie`), une setlist à partir d'un élément (`setlist`,
 * `element` = clé de l'élément), ou une partition reçue (`recue` = uuid de l'EnvoiImport).
 * `position` : où reprendre (position de lecture dans la partie, ou dans l'élément de la setlist) ;
 * null : au début de l'élément, ou à la dernière position lue hors setlist (L11).
 */
@Serializable data class RouteLecture(
    val partie: String? = null,
    val setlist: String? = null,
    val element: String? = null,
    val recue: String? = null,
    val position: Int? = null,
)

// --- imports ---
@Serializable data object RouteRecues

// --- tournepage --- (apprentissage de la pédale, zones tactiles, geste de tête, minuté)
@Serializable data object RoutePedale

// --- ui/reglages ---
/** Une rubrique des réglages en plein écran (`rubrique` : son nom dans l'énumération Rubrique). */
@Serializable data class RouteRubrique(val rubrique: String)

// --- ui/etat ---
@Serializable data object RouteEtatSynchro

// --- maj ---
@Serializable data object RouteMiseAJour

// --- aide --- (sujet : nom du fichier d'aide sans « .md », par exemple « pedale »)
@Serializable data object RouteAide
@Serializable data class RouteSujetAide(val sujet: String)
