package fr.partitions.lecteur.annotations

import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.Rafraichisseur
import fr.partitions.lecteur.commun.RafraichisseurNul
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.commun.SaisieNulle

/**
 * Choix de la saisie au stylet et du nettoyage e-ink selon l'appareil (§12.8, §12.9).
 *
 * PROVISOIRE (socle) : rien n'est saisi, rien n'est nettoyé. Le module `annotations` remplace ces
 * corps : SaisieOnyx / SaisieJetpackInk selon `Appareil.estOnyx()`, rafraîchisseur Onyx ou e-ink
 * générique selon `conteneur.reglages` (profil d'écran, « Nettoyage complet toutes les N pages »).
 */
object Fabriques {
    fun saisie(@Suppress("unused") conteneur: Conteneur): SaisieEncre = SaisieNulle()

    fun rafraichisseur(@Suppress("unused") conteneur: Conteneur): Rafraichisseur = RafraichisseurNul
}
