package fr.partitions.lecteur.donnees

import fr.partitions.noyau.modeles.DonneesOeuvre
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesSetlist
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.time.Instant
import java.time.LocalDate

/*
 * Ce que l'interface lit de la base, déjà « résolu » (titres, libellés, ma partie…), produit par
 * [LectureBibliotheque]. Ces classes ne s'écrivent jamais : pour modifier, passer par [EcrituresLocales].
 */

/** Un compte de la famille (Profil du NAS). */
data class Profil(val uuid: String, val nomAffiche: String, val couleur: String)

/** Une formation (harmonie, big band, groupe…). */
data class Formation(val uuid: String, val nom: String, val type: String, val couleur: String, val archive: Boolean)

/** « Ma partie » d'une œuvre (§7.2). */
sealed interface MaPartie {
    /** La partie à ouvrir. */
    data class Partie(val uuid: String) : MaPartie

    /** La personne ne joue pas ce morceau. */
    data object Tacet : MaPartie

    /** Rien ne correspond : le lecteur demande, il n'ouvre jamais une autre partie de lui-même. */
    data object Aucune : MaPartie
}

/** Une partie d'œuvre, avec son libellé affiché et la présence de son PDF sur la tablette. */
data class PartieResume(
    val uuid: String,
    val oeuvre: String?,
    /** Libellé affiché : celui du NAS, sinon calculé (« Clarinette en Si♭ 1 »). */
    val libelle: String,
    val type: String,
    val ordre: Int,
    val sha256: String,
    val nbPages: Int,
    /** Le PDF est sur la tablette et vérifié : la partie s'ouvre sans réseau. */
    val presente: Boolean,
    /** Une version plus récente existe (`remplacee_par`). */
    val remplacee: Boolean,
)

/** Une œuvre dans une liste (bibliothèque, formation, recherche). */
data class OeuvreResume(
    val uuid: String,
    val titre: String,
    val titreTri: String,
    val compositeur: String,
    val arrangeur: String,
    val maPartie: MaPartie,
    val favori: Boolean,
    /** Ma partie est sur la tablette (ou tacet) : l'œuvre s'ouvre hors ligne. */
    val disponible: Boolean,
    /** uuid des formations qui l'ont au répertoire. */
    val formations: Set<String>,
    /** Parmi elles, celles où la personne de la tablette l'a archivé (pour elle seule, §4.1). */
    val archiveeDans: Set<String> = emptySet(),
)

/** La fiche d'une œuvre : ses données complètes et toutes ses parties. */
data class FicheOeuvre(
    val resume: OeuvreResume,
    val donnees: DonneesOeuvre,
    val parties: List<PartieResume>,
    /** Les familles que je joue ici (§7.4, « Saxophones ») et, parmi les parties, celles de ces familles. */
    val mesFamilles: List<String> = emptyList(),
    val partiesDeMaFamille: Set<String> = emptySet(),
)

/** Une partie montrée en bouton sous un morceau (§7.4), avec son libellé court (« Alto 1 »). */
data class PartieBouton(
    val uuid: String,
    val libelle: String,
    val mienne: Boolean,
    /** Son PDF est sur la tablette : le bouton l'ouvre. */
    val presente: Boolean,
)

/** Un morceau dans la liste d'une formation. */
data class MorceauFormation(
    val oeuvre: OeuvreResume,
    /** Archivé pour la personne de la tablette, dans cette formation. */
    val archive: Boolean,
    /** Ma partie d'abord, puis celles de la famille choisie. */
    val parties: List<PartieBouton>,
    /** Nombre de parties en service du morceau, montrées ou non. */
    val nbParties: Int,
    /** Le PDF dont on montre la miniature : ma partie, sinon la première présente sur la tablette. */
    val vitrine: String?,
)

/** La liste d'une formation : les morceaux (en cours et archivés, triés par titre) et le sélecteur d'instrument. */
data class ListeFormation(
    val morceaux: List<MorceauFormation>,
    /** Les familles d'instruments qui ont au moins une partie, dans l'ordre du conducteur. */
    val familles: List<String>,
    /** Les miennes dans cette formation ; vide : je n'y ai pas de pupitre, « Mes instruments » n'a pas de sens. */
    val miennes: List<String>,
    /** Le choix appliqué : `Familles.MES_INSTRUMENTS`, `Familles.TOUS` ou le nom d'une famille. */
    val choix: String,
) {
    val enCours: List<MorceauFormation> get() = morceaux.filter { !it.archive }
    val archives: List<MorceauFormation> get() = morceaux.filter { it.archive }
}

/** Une partie prête à lire. `fichier` est null tant que le PDF n'est pas sur la tablette. */
data class PartieDetaillee(
    val uuid: String,
    val oeuvre: String?,
    val titreOeuvre: String,
    val libelle: String,
    val donnees: DonneesPartie,
    val fichier: File?,
)

/** Une setlist dans une liste. */
data class SetlistResume(
    val uuid: String,
    val titre: String,
    val ensemble: String?,
    val type: String,
    val date: LocalDate?,
    val heure: String?,
    val lieu: String,
    val nbMorceaux: Int,
)

/** Un élément de setlist résolu (§5.4) : une œuvre avec ma partie, une pause, un texte ou une partition reçue. */
data class ElementResolu(
    val cle: String,
    val type: String,
    /** L'œuvre (type « oeuvre ») ; null si elle n'est pas (encore) sur la tablette. */
    val oeuvre: OeuvreResume?,
    val note: String?,
    val enchainer: Boolean,
    val texte: String?,
    val titre: String?,
    /** uuid de l'import (type « fichier » : partition reçue pas encore rangée). */
    val import: String?,
)

data class SetlistDetaillee(
    val resume: SetlistResume,
    val donnees: DonneesSetlist,
    val elements: List<ElementResolu>,
)

/** Une annotation telle que le calque la dessine. */
data class AnnotationLocale(
    val uuid: String,
    val utilisateur: String?,
    val partie: String?,
    val page: Int,
    val type: String,
    /** Le dessin (§5.5), en repère de page. */
    val dessin: JsonObject,
    /** Pas encore acquittée par le NAS. */
    val enAttente: Boolean,
)

/** Une partie ouverte récemment sur cette tablette. */
data class PartieRecente(val partie: String, val derniere: Instant)
