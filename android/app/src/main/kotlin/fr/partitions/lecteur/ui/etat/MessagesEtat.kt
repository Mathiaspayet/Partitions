package fr.partitions.lecteur.ui.etat

import fr.partitions.lecteur.synchro.AttenteWifi
import fr.partitions.lecteur.synchro.Formats
import fr.partitions.lecteur.synchro.OrchestrateurSynchro
import fr.partitions.lecteur.synchro.ResultatSynchro
import fr.partitions.lecteur.ui.composants.TonBandeau
import fr.partitions.lecteur.ui.navigation.RouteAppairage
import fr.partitions.lecteur.ui.navigation.RouteEtatSynchro
import fr.partitions.lecteur.ui.navigation.RouteMiseAJour
import fr.partitions.noyau.reseau.NasInjoignable
import fr.partitions.noyau.reseau.Telechargeur
import fr.partitions.noyau.synchro.EtatSynchro
import fr.partitions.noyau.synchro.IssueSynchro
import fr.partitions.noyau.synchro.MoteurSynchro

/** Un message d'état de la synchro : ce qui s'est passé, puis ce qu'on peut faire (et où aller pour ça). */
data class MessageEtat(val texte: String, val ton: TonBandeau, val action: String? = null, val route: Any? = null)

/** Ce que le bandeau d'état doit savoir. */
data class SituationSynchro(
    val etat: EtatSynchro,
    /** Un jeton lisible est dans le coffre (faux : jamais appairée, ou clé perdue). */
    val jetonPresent: Boolean,
    val dernier: ResultatSynchro? = null,
    /** Rejets dont la personne n'a pas encore pris connaissance. */
    val rejetsNonVus: Int = 0,
    /** Annotations pas encore envoyées depuis plus de 24 h (§12.3 règle 10). */
    val annotationsAnciennes: Int = 0,
    /** Place qui manquait à la dernière synchro, en octets. */
    val placeManquante: Long? = null,
)

object MessagesEtat {
    const val TEXTE_JETON_REFUSE = OrchestrateurSynchro.TEXTE_JETON_REFUSE
    const val TEXTE_PAS_APPAIREE = "La tablette n'est pas encore reliée au NAS : reliez-la pour recevoir vos partitions."
    const val TEXTE_MAJ_REQUISE =
        "Cette version de l'appli est trop ancienne pour le NAS : la synchronisation attend la mise à jour. La lecture continue normalement."
    /**
     * Le garde-fou des 50 % (§6.3 étape 5) : un seul texte, celui du moteur. Ailleurs que dans l'écran
     * d'état, « Voir » y mène ; là, c'est le bandeau [BandeauGardeFou] qui le montre, avec sa question.
     */
    const val TEXTE_GARDE_FOU = MoteurSynchro.TEXTE_GARDE_FOU

    /**
     * Le message le plus important, ou null si tout va bien. Un NAS injoignable n'est jamais une faute
     * (le soir, il est éteint) : ton neutre, sans action. Rien n'est jamais effacé : ces messages le disent.
     * `annotationsEtNas = false` : sans les messages « annotations pas encore envoyées » et « NAS éteint »,
     * que la bibliothèque affiche déjà par ses propres bandeaux (§12.11) ; jamais deux fois le même.
     */
    fun principal(s: SituationSynchro, annotationsEtNas: Boolean = true): MessageEtat? {
        val e = s.etat
        return when {
            e.utilisateur != null && (e.jetonRefuse || !s.jetonPresent) ->
                MessageEtat(TEXTE_JETON_REFUSE, TonBandeau.ATTENTION, "Relier de nouveau", RouteAppairage())
            e.utilisateur == null && !s.jetonPresent ->
                MessageEtat(TEXTE_PAS_APPAIREE, TonBandeau.INFO, "Relier", RouteAppairage())
            e.majRequise -> MessageEtat(TEXTE_MAJ_REQUISE, TonBandeau.ATTENTION, "Mettre à jour", RouteMiseAJour)
            s.placeManquante != null && s.placeManquante > 0 -> MessageEtat(
                Telechargeur.Issue.PlaceInsuffisante(s.placeManquante).message + " " + OrchestrateurSynchro.TEXTE_LIBERER,
                TonBandeau.ATTENTION, "Voir", RouteEtatSynchro,
            )
            s.rejetsNonVus > 0 -> MessageEtat(
                if (s.rejetsNonVus == 1) "1 modification refusée par le NAS : elle reste gardée sur la tablette."
                else "${s.rejetsNonVus} modifications refusées par le NAS : elles restent gardées sur la tablette.",
                TonBandeau.ATTENTION, "Voir", RouteEtatSynchro,
            )
            annotationsEtNas && s.annotationsAnciennes > 0 -> MessageEtat(
                if (s.annotationsAnciennes == 1) "1 annotation pas encore envoyée au NAS."
                else "${s.annotationsAnciennes} annotations pas encore envoyées au NAS.",
                TonBandeau.INFO, "Voir", RouteEtatSynchro,
            )
            e.gardeFou -> MessageEtat(TEXTE_GARDE_FOU, TonBandeau.ATTENTION, "Voir", RouteEtatSynchro)
            annotationsEtNas && s.dernier?.issue == IssueSynchro.NAS_INJOIGNABLE -> MessageEtat(NasInjoignable.TEXTE, TonBandeau.INFO)
            s.dernier?.attenteWifi != null -> MessageEtat(attenteWifi(s.dernier.attenteWifi), TonBandeau.INFO, "Voir", RouteEtatSynchro)
            else -> null
        }
    }

    /** « Données mobiles : 12 partitions (45 Mo) attendent le Wi-Fi. » (§12.4) */
    fun attenteWifi(a: AttenteWifi): String =
        "Données mobiles : ${Formats.nombre(a.partitions, "partition")} (${Formats.taille(a.octets)}) " +
            (if (a.partitions <= 1) "attend" else "attendent") + " le Wi-Fi."

    /** Le nom affiché d'un type d'objet refusé. */
    fun libelleType(type: String): String = when (type) {
        "annotation" -> "Annotation"
        "setlist" -> "Setlist"
        "favori" -> "Favori"
        "choix_partie" -> "Choix de partie"
        "lecture" -> "Position de lecture"
        "partie" -> "Réglages des pages"
        "morceau_archive" -> "Morceau archivé"
        else -> "Modification"
    }

    /** « 3 modifications de cette tablette pas encore envoyées au NAS. » */
    fun enAttente(n: Int): String = when (n) {
        0 -> "Tout est envoyé au NAS."
        1 -> "1 modification de cette tablette pas encore envoyée au NAS."
        else -> "$n modifications de cette tablette pas encore envoyées au NAS."
    }

    /** « 2 annotations de Sacha en attente » (§12.3 règle 9). */
    fun enAttenteDe(n: Int, nom: String): String =
        "${Formats.nombre(n, "annotation")} de $nom en attente : ${if (n <= 1) "elle partira" else "elles partiront"} quand la tablette sera reliée au compte de $nom."
}
