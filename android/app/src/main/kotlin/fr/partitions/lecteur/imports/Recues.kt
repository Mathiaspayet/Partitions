package fr.partitions.lecteur.imports

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.donnees.EnvoiImport
import fr.partitions.lecteur.donnees.EtatsEnvoi
import fr.partitions.lecteur.donnees.LigneAnnotation
import fr.partitions.lecteur.donnees.NiveauxJournal
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.ElementSetlist
import fr.partitions.noyau.modeles.JsonApi
import kotlinx.coroutines.withContext
import java.io.File

/** Où en est une partition reçue, en mots (pour l'écran « Partitions reçues »). */
data class EtatRecue(
    val texte: String,
    /** Faux : tout va bien ou ça suit son cours. Vrai : la personne a quelque chose à regarder. */
    val aRegarder: Boolean = false,
)

/**
 * La reçue est rangée dans la bibliothèque du NAS sous sa propre partie (même uuid que `uuid_partie`) :
 * ses annotations sont celles de cette partie rangée (elles y sont parties, ou y partiront). C'est vrai
 * dès que le NAS l'a validée ainsi, avant même que le PDF rangé soit sur la tablette (« Rangée sur le
 * NAS : elle quittera cette liste… »). Une reçue rangée autrement (plusieurs parties) ne l'est pas.
 */
fun rangeeSurNas(envoi: EnvoiImport): Boolean = envoi.etat == EtatsEnvoi.RANGEE ||
    (envoi.etatNas == EtatsImportNas.VALIDE && envoi.uuidPartie != null && envoi.uuidPartie in lireListe(envoi.parties))

/** Textes d'état d'une reçue (fonction pure, testée sans base). */
object TextesRecues {
    fun etat(envoi: EnvoiImport): EtatRecue = when (envoi.etat) {
        EtatsEnvoi.A_ENVOYER -> if (envoi.essais == 0) {
            EtatRecue("Pas encore envoyée au NAS : elle partira à la prochaine synchronisation.")
        } else {
            EtatRecue("Pas encore envoyée : le NAS n'a pas répondu. Elle repartira à la prochaine synchronisation.")
        }
        EtatsEnvoi.ENVOYEE -> when (envoi.etatNas) {
            EtatsImportNas.VALIDE -> EtatRecue("Rangée sur le NAS : elle quittera cette liste dès que la partition rangée sera sur la tablette.")
            EtatsImportNas.A_VERIFIER -> EtatRecue("Envoyée au NAS : elle attend d'être vérifiée sur la page Import du NAS.")
            else -> EtatRecue("Envoyée au NAS, en cours d'analyse.")
        }
        EtatsEnvoi.A_REVOIR -> EtatRecue(envoi.message ?: "Le NAS n'a pas pu la ranger.", aRegarder = true)
        EtatsEnvoi.RANGEE -> EtatRecue("Rangée dans la bibliothèque.")
        else -> EtatRecue("Supprimée de la tablette.")
    }

    /**
     * Ce qu'il faut savoir avant de la supprimer (affiché dans la confirmation). `annotations` : celles
     * qui seront effacées ([Recues.nombreAnnotations]) ; une reçue rangée sur le NAS n'en efface aucune.
     */
    fun confirmation(envoi: EnvoiImport, annotations: Int, setlists: Int): String {
        val lignes = ArrayList<String>()
        lignes += when {
            rangeeSurNas(envoi) -> "Vos annotations restent sur la partition rangée dans la bibliothèque."
            annotations == 0 -> "Vous n'avez fait aucune annotation sur cette partition."
            annotations == 1 -> "Votre annotation sur cette partition sera effacée."
            else -> "Vos $annotations annotations sur cette partition seront effacées."
        }
        if (setlists > 0) {
            lignes += if (setlists == 1) "Elle sera retirée de la setlist où vous l'aviez ajoutée." else "Elle sera retirée des $setlists setlists où vous l'aviez ajoutée."
        }
        lignes += if (envoi.envoyeLe != null) {
            "Le fichier reste gardé sur le NAS."
        } else {
            "Elle n'a pas encore été envoyée au NAS : elle ne le sera pas. Le fichier reste sur la tablette jusqu'à « Libérer de la place » (Plus, Tablette)."
        }
        return lignes.joinToString("\n")
    }

    /** Le message après une réception : ce qui est arrivé, puis ce qui n'a pas pu l'être et pourquoi. */
    fun bilan(bilan: BilanReception): String {
        val lignes = ArrayList<String>()
        val n = bilan.recues.size
        if (n == 1) {
            lignes += "Partition reçue : « ${bilan.recues.single().titre} ». Elle se lit tout de suite et partira au NAS à la prochaine synchronisation."
        } else if (n > 1) {
            lignes += "$n partitions reçues. Elles se lisent tout de suite et partiront au NAS à la prochaine synchronisation."
        }
        for (r in bilan.recues.filter { !it.lisibleSurTablette }) {
            lignes += if (r.typeMime == TypeRecu.PDF.mime) {
                "« ${r.titre} » ne s'ouvre pas sur la tablette (PDF protégé ou abîmé) : il partira quand même au NAS."
            } else {
                "« ${r.titre} » ne peut pas s'afficher sur la tablette : la photo partira quand même au NAS."
            }
        }
        val montres = bilan.refus.take(5)
        for (refus in montres) lignes += refus(refus)
        val autres = bilan.refus.size - montres.size
        if (autres > 0) lignes += if (autres == 1) "Et 1 autre fichier n'a pas été ajouté." else "Et $autres autres fichiers n'ont pas été ajoutés."
        return lignes.joinToString("\n")
    }

    fun refus(refus: BilanReception.Refus): String = when (refus.motif) {
        MotifRefus.TYPE -> "« ${refus.nom} » n'a pas été ajouté : seuls les PDF et les photos (JPEG, PNG, HEIC) sont acceptés."
        MotifRefus.VIDE -> "« ${refus.nom} » n'a pas été ajouté : le fichier est vide."
        MotifRefus.ILLISIBLE -> "« ${refus.nom} » n'a pas pu être lu. Partagez-le à nouveau depuis l'autre appli."
        MotifRefus.PLACE -> "« ${refus.nom} » n'a pas été ajouté : la tablette n'a plus de place. Libérez-en dans Plus, Tablette."
        MotifRefus.DEJA_RECUE -> "« ${refus.nom} » est déjà dans les partitions reçues."
        MotifRefus.DEJA_RANGEE -> "« ${refus.nom} » a déjà été reçue et rangée dans la bibliothèque : retrouvez-la dans " +
            (refus.oeuvre?.let { "l'œuvre « $it »." } ?: "la Bibliothèque.")
    }

    /** « PDF · 3 pages · 850 ko ». */
    fun details(envoi: EnvoiImport): String {
        val type = TypeRecu.entries.firstOrNull { it.mime == envoi.typeMime }?.libelle ?: "Fichier"
        val pages = when {
            envoi.typeMime != TypeRecu.PDF.mime || envoi.nbPages == 0 -> null
            envoi.nbPages == 1 -> "1 page"
            else -> "${envoi.nbPages} pages"
        }
        return listOfNotNull(type, pages, taille(envoi.taille)).joinToString(" · ")
    }

    /** Taille lisible : « 850 ko », « 2,4 Mo », « 412 Mo ». */
    fun taille(octets: Long): String = when {
        octets < 1000 -> "$octets octets"
        octets < 1_000_000 -> "${(octets + 500) / 1000} ko"
        octets < 10_000_000 -> String.format(java.util.Locale.FRANCE, "%.1f Mo", octets / 1_000_000.0)
        octets < 1_000_000_000 -> "${(octets + 500_000) / 1_000_000} Mo"
        else -> String.format(java.util.Locale.FRANCE, "%.1f Go", octets / 1_000_000_000.0)
    }
}

/**
 * La gestion des partitions reçues depuis l'écran : fichier à afficher, suppression (avec ses
 * annotations), ajout à une setlist, lien vers l'œuvre déjà dans la bibliothèque. Toute écriture
 * d'un objet synchronisable (annotation, setlist) passe par `conteneur.ecritures`.
 */
class Recues(private val conteneur: Conteneur) {
    private val base get() = conteneur.base

    /** Le fichier à afficher : le PDF reçu, ou le PDF fabriqué pour une photo ; null s'il ne s'ouvre pas. */
    fun fichierAffichage(envoi: EnvoiImport): File? {
        if (!envoi.lisibleSurTablette) return null
        val chemin = envoi.cheminAffichage ?: envoi.chemin
        return File(conteneur.dossiers.racine, chemin).takeIf { it.isFile }
    }

    /**
     * Les annotations que la suppression effacerait : les miennes (jamais celles d'un autre compte),
     * et aucune si la reçue est rangée sur le NAS (elles appartiennent alors à la partie rangée).
     */
    private fun aEffacer(envoi: EnvoiImport): List<LigneAnnotation> {
        val partie = envoi.uuidPartie ?: return emptyList()
        if (rangeeSurNas(envoi)) return emptyList()
        val moi = conteneur.depot.etat().utilisateur
        return base.annotations().deLaPartie(partie).filter { it.utilisateur == moi }
    }

    /** Nombre d'annotations que la suppression de la reçue effacerait ([aEffacer]). */
    suspend fun nombreAnnotations(envoi: EnvoiImport): Int = withContext(conteneur.io) { aEffacer(envoi).size }

    /** Les setlists (non supprimées) qui contiennent cette reçue. */
    suspend fun setlistsAvec(envoi: EnvoiImport): List<String> = withContext(conteneur.io) {
        base.setlists().toutes().filter { !it.sync.supprime && elements(it.sync.donnees).elements.any { e -> e.type == "fichier" && e.import == envoi.uuid } }
            .map { it.uuid }
    }

    private fun elements(donnees: String): DonneesSetlist =
        runCatching { JsonApi.decodeFromString(DonneesSetlist.serializer(), donnees) }.getOrDefault(DonneesSetlist())

    /**
     * Supprime une reçue, à la demande explicite de la personne (après confirmation) : mes annotations
     * sur elle sont supprimées (elles partent au NAS comme suppressions), elle est retirée des setlists,
     * elle n'est plus envoyée. Une reçue rangée sur le NAS ([rangeeSurNas]) garde ses annotations : elles
     * sont sur la partie rangée de la bibliothèque, seule la ligne de la liste disparaît. Les annotations
     * d'un autre compte ne sont jamais touchées. Ses copies sont effacées si le NAS a déjà le fichier ;
     * sinon elles restent jusqu'à « Libérer de la place ». Renvoie le nombre d'annotations supprimées.
     */
    suspend fun supprimer(uuid: String): Int = withContext(conteneur.io) {
        val envoi = base.envois().parUuid(uuid) ?: return@withContext 0
        if (envoi.etat == EtatsEnvoi.SUPPRIMEE) return@withContext 0
        var annotations = 0
        for (a in aEffacer(envoi)) {
            conteneur.ecritures.supprimer(a.uuid)
            annotations++
        }
        for (s in setlistsAvec(envoi)) {
            val ligne = base.setlists().parUuid(s) ?: continue
            val d = elements(ligne.sync.donnees)
            conteneur.ecritures.modifierSetlist(s, d.copy(elements = d.elements.filterNot { it.type == "fichier" && it.import == envoi.uuid }))
        }
        base.envois().ecrire(envoi.copy(etat = EtatsEnvoi.SUPPRIMEE))
        if (envoi.envoyeLe != null) effacerCopies(envoi)
        conteneur.journal(NiveauxJournal.INFO, "Partition reçue supprimée : ${envoi.nom} ($annotations annotations)")
        annotations
    }

    /** Efface les copies d'une reçue (le fichier reçu et son PDF d'affichage). */
    fun effacerCopies(envoi: EnvoiImport): Long {
        var liberes = 0L
        for (chemin in listOfNotNull(envoi.chemin, envoi.cheminAffichage)) {
            val f = File(conteneur.dossiers.racine, chemin)
            val taille = f.length()
            if (f.isFile && f.delete()) liberes += taille
        }
        return liberes
    }

    /** Ajoute la reçue à la fin d'une setlist (élément `fichier`, §5.4). Faux si elle y est déjà. */
    suspend fun ajouterASetlist(envoi: EnvoiImport, setlist: String): Boolean = withContext(conteneur.io) {
        val ligne = base.setlists().parUuid(setlist) ?: return@withContext false
        if (ligne.sync.supprime) return@withContext false
        val d = elements(ligne.sync.donnees)
        if (d.elements.any { it.type == "fichier" && it.import == envoi.uuid }) return@withContext false
        val element = ElementSetlist(cle = nouvelleCle(d.elements), type = "fichier", import = envoi.uuid, titre = "${envoi.titre} (reçue)")
        conteneur.ecritures.modifierSetlist(setlist, d.copy(elements = d.elements + element))
        true
    }

    /** L'œuvre de la bibliothèque qui a déjà cette partition (doublon), si elle est sur la tablette. */
    suspend fun oeuvreDuDoublon(envoi: EnvoiImport): String? = withContext(conteneur.io) {
        lireListe(envoi.doublonParties).firstNotNullOfOrNull { p -> base.parties().parUuid(p)?.takeIf { !it.sync.supprime }?.oeuvre }
            ?: lireListe(envoi.oeuvres).firstOrNull { o -> base.oeuvres().parUuid(o)?.sync?.supprime == false }
    }
}

/** Une clé d'élément libre dans la setlist : « e1 », « e2 »… après la plus grande déjà prise. */
fun nouvelleCle(elements: List<ElementSetlist>): String {
    val prises = elements.map { it.cle }.toSet()
    var n = elements.mapNotNull { Regex("^e(\\d+)$").find(it.cle)?.groupValues?.get(1)?.toIntOrNull() }.maxOrNull() ?: 0
    do {
        n++
    } while ("e$n" in prises)
    return "e$n"
}
