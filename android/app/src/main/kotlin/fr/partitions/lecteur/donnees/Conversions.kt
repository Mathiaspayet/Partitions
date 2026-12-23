package fr.partitions.lecteur.donnees

import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.regles.Normalisation
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.LigneLocale
import fr.partitions.noyau.synchro.Rejet
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.longOrNull

/*
 * Passage d'une ligne Room à une LigneLocale du noyau, et retour. Les colonnes « recopiées » (titre,
 * partie d'une annotation…) sont recalculées ici à partir du JSON `donnees`, à chaque écriture.
 */

/** Lit un objet JSON stocké en texte (vide ou illisible : objet vide, jamais d'exception). */
internal fun objetJson(texte: String?): JsonObject =
    if (texte.isNullOrEmpty()) JsonObject(emptyMap())
    else runCatching { JsonApi.parseToJsonElement(texte).jsonObject }.getOrElse { JsonObject(emptyMap()) }

internal fun texteJson(objet: JsonObject): String = JsonApi.encodeToString(JsonObject.serializer(), objet)

private val listeTextes = ListSerializer(String.serializer())

internal fun listeJson(texte: String?): List<String> =
    if (texte.isNullOrEmpty()) emptyList() else runCatching { JsonApi.decodeFromString(listeTextes, texte) }.getOrElse { emptyList() }

internal fun texteListe(liste: List<String>): String = JsonApi.encodeToString(listeTextes, liste)

// Petits lecteurs de champs : une valeur absente ou du mauvais type donne la valeur par défaut.
private fun JsonObject.texte(cle: String): String? = (this[cle] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull
private fun JsonObject.texteOuVide(cle: String): String = texte(cle) ?: ""
private fun JsonObject.entier(cle: String): Int = (this[cle] as? JsonPrimitive)?.intOrNull ?: 0
private fun JsonObject.long(cle: String): Long = (this[cle] as? JsonPrimitive)?.longOrNull ?: 0L
private fun JsonObject.booleen(cle: String): Boolean = (this[cle] as? JsonPrimitive)?.booleanOrNull ?: false
private fun JsonObject.objet(cle: String): JsonObject = (this[cle] as? JsonObject) ?: JsonObject(emptyMap())

internal fun colonnes(ligne: LigneLocale) = ColonnesSynchro(
    donnees = texteJson(ligne.donnees),
    supprime = ligne.supprime,
    revisionBase = ligne.revisionBase,
    donneesBase = ligne.donneesBase?.let { texteJson(it) },
    versionLocale = ligne.versionLocale,
    versionEnvoyee = ligne.versionEnvoyee,
    auteur = ligne.auteur,
    modifieLe = ligne.modifieLe,
    ecouleMs = ligne.ecouleMs,
    boot = ligne.boot,
    idChangement = ligne.idChangement,
    idVersion = ligne.idVersion,
)

internal fun ligneLocale(type: String, uuid: String, c: ColonnesSynchro) = LigneLocale(
    type = type,
    uuid = uuid,
    donnees = objetJson(c.donnees),
    supprime = c.supprime,
    revisionBase = c.revisionBase,
    donneesBase = c.donneesBase?.let { objetJson(it) },
    versionLocale = c.versionLocale,
    versionEnvoyee = c.versionEnvoyee,
    auteur = c.auteur,
    modifieLe = c.modifieLe,
    ecouleMs = c.ecouleMs,
    boot = c.boot,
    idChangement = c.idChangement,
    idVersion = c.idVersion,
)

/**
 * Une table synchronisable vue par [DepotRoom] : son type (§6.2), son DAO et les deux conversions.
 * Ajouter un type synchronisable = une entité dans Tables.kt, un DAO, et une entrée dans [tablesSynchro].
 */
internal class TableSynchro<E : Any>(
    val type: String,
    val dao: DaoSynchro<E>,
    private val versLigne: (E) -> LigneLocale,
    private val depuisLigne: (LigneLocale) -> E,
) {
    fun lire(uuid: String): LigneLocale? = dao.parUuid(uuid)?.let(versLigne)
    fun toutes(): List<LigneLocale> = dao.toutes().map(versLigne)
    fun enAttente(): List<LigneLocale> = dao.enAttente().map(versLigne)
    fun ecrire(ligne: LigneLocale) = dao.ecrire(depuisLigne(ligne))
    fun retirer(uuid: String) = dao.retirer(uuid)
}

internal fun tablesSynchro(base: BaseLecteur): Map<String, TableSynchro<*>> = listOf(
    TableSynchro(TypesObjet.UTILISATEUR, base.utilisateurs(), { ligneLocale(TypesObjet.UTILISATEUR, it.uuid, it.sync) }) { l ->
        LigneUtilisateur(l.uuid, colonnes(l), l.donnees.texteOuVide("nom_affiche"), l.donnees.texteOuVide("couleur"))
    },
    TableSynchro(TypesObjet.INSTRUMENT, base.instruments(), { ligneLocale(TypesObjet.INSTRUMENT, it.uuid, it.sync) }) { l ->
        LigneInstrument(l.uuid, colonnes(l), l.donnees.texteOuVide("nom"), l.donnees.entier("ordre"))
    },
    TableSynchro(TypesObjet.ENSEMBLE, base.ensembles(), { ligneLocale(TypesObjet.ENSEMBLE, it.uuid, it.sync) }) { l ->
        LigneEnsemble(
            l.uuid, colonnes(l), l.donnees.texteOuVide("nom"), l.donnees.texteOuVide("type"),
            l.donnees.texteOuVide("couleur"), l.donnees.booleen("archive"),
        )
    },
    TableSynchro(TypesObjet.PUPITRE, base.pupitres(), { ligneLocale(TypesObjet.PUPITRE, it.uuid, it.sync) }) { l ->
        LignePupitre(l.uuid, colonnes(l), l.donnees.texte("ensemble"), l.donnees.texte("utilisateur"), l.donnees.texte("instrument"))
    },
    TableSynchro(TypesObjet.OEUVRE, base.oeuvres(), { ligneLocale(TypesObjet.OEUVRE, it.uuid, it.sync) }) { l ->
        val titre = l.donnees.texteOuVide("titre")
        LigneOeuvre(
            l.uuid, colonnes(l), titre, Normalisation.titreTri(titre),
            l.donnees.texteOuVide("compositeur"), l.donnees.texteOuVide("arrangeur"),
        )
    },
    TableSynchro(TypesObjet.REPERTOIRE, base.repertoires(), { ligneLocale(TypesObjet.REPERTOIRE, it.uuid, it.sync) }) { l ->
        LigneRepertoire(l.uuid, colonnes(l), l.donnees.texte("ensemble"), l.donnees.texte("oeuvre"), l.donnees.texte("statut") ?: "actuel")
    },
    TableSynchro(TypesObjet.PARTIE, base.parties(), { ligneLocale(TypesObjet.PARTIE, it.uuid, it.sync) }) { l ->
        val fichier = l.donnees.objet("fichier")
        LignePartie(
            uuid = l.uuid, sync = colonnes(l),
            oeuvre = l.donnees.texte("oeuvre"),
            type = l.donnees.texte("type") ?: "partie",
            instrument = l.donnees.texte("instrument"),
            libelle = l.donnees.texteOuVide("libelle"),
            ordre = l.donnees.entier("ordre"),
            sha256 = fichier.texteOuVide("sha256"),
            taille = fichier.long("taille"),
            nbPages = fichier.entier("nb_pages"),
            remplaceePar = l.donnees.texte("remplacee_par")?.takeIf { it.isNotEmpty() },
        )
    },
    TableSynchro(TypesObjet.CHOIX_PARTIE, base.choixParties(), { ligneLocale(TypesObjet.CHOIX_PARTIE, it.uuid, it.sync) }) { l ->
        LigneChoixPartie(
            l.uuid, colonnes(l), l.donnees.texte("utilisateur"), l.donnees.texte("oeuvre"),
            l.donnees.texte("ensemble"), l.donnees.texte("partie"),
        )
    },
    TableSynchro(TypesObjet.LECTURE, base.lectures(), { ligneLocale(TypesObjet.LECTURE, it.uuid, it.sync) }) { l ->
        LigneLecture(l.uuid, colonnes(l), l.donnees.texte("utilisateur"), l.donnees.texte("partie"), l.donnees.entier("derniere_position"))
    },
    TableSynchro(TypesObjet.SETLIST, base.setlists(), { ligneLocale(TypesObjet.SETLIST, it.uuid, it.sync) }) { l ->
        LigneSetlist(
            l.uuid, colonnes(l), l.donnees.texteOuVide("titre"), l.donnees.texte("ensemble"),
            l.donnees.texte("type") ?: "autre", l.donnees.texte("date"), l.donnees.texte("heure"), l.donnees.texte("proprietaire"),
        )
    },
    TableSynchro(TypesObjet.ANNOTATION, base.annotations(), { ligneLocale(TypesObjet.ANNOTATION, it.uuid, it.sync) }) { l ->
        LigneAnnotation(
            l.uuid, colonnes(l), l.donnees.texte("utilisateur"), l.donnees.texte("partie"),
            l.donnees.entier("page"), l.donnees.texte("type") ?: "trait",
        )
    },
    TableSynchro(TypesObjet.FAVORI, base.favoris(), { ligneLocale(TypesObjet.FAVORI, it.uuid, it.sync) }) { l ->
        LigneFavori(l.uuid, colonnes(l), l.donnees.texte("utilisateur"), l.donnees.texte("oeuvre"))
    },
    TableSynchro(TypesObjet.MORCEAU_ARCHIVE, base.morceauxArchives(), { ligneLocale(TypesObjet.MORCEAU_ARCHIVE, it.uuid, it.sync) }) { l ->
        LigneMorceauArchive(l.uuid, colonnes(l), l.donnees.texte("utilisateur"), l.donnees.texte("ensemble"), l.donnees.texte("oeuvre"))
    },
).associateBy { it.type }

internal fun ligneEtat(etat: EtatSynchro) = LigneEtatSynchro(
    id = 1,
    utilisateur = etat.utilisateur,
    curseur = etat.curseur,
    seuil = etat.seuil,
    epoque = etat.epoque,
    adresses = texteListe(etat.adresses),
    jetonRefuse = etat.jetonRefuse,
    majRequise = etat.majRequise,
    modeComplet = etat.modeComplet,
    depuisComplet = etat.depuisComplet,
    seuilComplet = etat.seuilComplet,
    epoqueCible = etat.epoqueCible,
    derniereSynchro = etat.derniereSynchro,
    gardeFou = etat.gardeFou,
)

internal fun etatSynchro(l: LigneEtatSynchro?): EtatSynchro = if (l == null) EtatSynchro() else EtatSynchro(
    utilisateur = l.utilisateur,
    curseur = l.curseur,
    seuil = l.seuil,
    epoque = l.epoque,
    adresses = listeJson(l.adresses),
    jetonRefuse = l.jetonRefuse,
    majRequise = l.majRequise,
    modeComplet = l.modeComplet,
    depuisComplet = l.depuisComplet,
    seuilComplet = l.seuilComplet,
    epoqueCible = l.epoqueCible,
    derniereSynchro = l.derniereSynchro,
    gardeFou = l.gardeFou,
)

internal fun ligneRejet(r: Rejet) = LigneRejet(
    uuid = r.uuid, type = r.type, idChangement = r.idChangement, erreur = r.erreur,
    message = r.message, changement = r.changement, quand = r.quand,
)

internal fun rejet(l: LigneRejet) = Rejet(l.uuid, l.type, l.idChangement, l.erreur, l.message, l.changement, l.quand)
