"""
Écritures faites depuis les pages web (fiches, formations, choix de partie...), architecture §4.0 et §9.

Chaque fonction :
- écrit par un save() par objet (Synchronisable.save donne la révision dans la même transaction) ;
  jamais de QuerySet.update(), bulk_create() ni delete() ;
- trace l'action dans l'historique (bibliotheque.historique.tracer), dans la même transaction ;
- passe par bibliotheque.corbeille pour retirer quelque chose (jamais d'effacement).

Les objets à uuid déterministe (ChoixPartie, Favori) et les lignes de répertoire sont réactivés
s'ils existent déjà à la corbeille (§4.0.4) : on ne crée jamais un second objet pour la même chose.
"""
import datetime

from django.db import transaction
from django.utils import timezone

from bibliotheque import corbeille, historique, taches
from bibliotheque.models import ChoixPartie, Ensemble, Favori, Oeuvre, Pupitre, Repertoire


class EcritureRefusee(ValueError):
    """L'écriture demandée est impossible ; le message, en français, dit pourquoi et quoi faire."""


def _affichable(valeur):
    """Valeur d'un champ en JSON, pour l'historique (avant/après)."""
    if valeur is None or isinstance(valeur, (str, int, float, bool, list, dict)):
        return valeur
    if isinstance(valeur, (datetime.date, datetime.time)):
        return valeur.isoformat()
    if hasattr(valeur, "uuid"):
        return str(valeur.uuid)
    return str(valeur)


def _reactiver(objet):
    """Sort un objet de la corbeille en mémoire (il sera enregistré par l'appelant)."""
    objet.supprime = False
    objet.supprime_le = None
    objet.lot_suppression = None
    objet.suppression_directe = False


def creer(objet, *, par, via="web", resume):
    """Enregistre un objet neuf et trace sa création."""
    with transaction.atomic():
        objet.save()
        historique.tracer("creer", objet, par=par, via=via, resume=resume)
    return objet


def modifier(objet, champs, *, par, via="web", resume, action="modifier"):
    """
    Change les champs donnés ({nom: valeur}) d'un objet synchronisable et trace ce qui a changé.
    Renvoie la liste des champs modifiés (vide : rien n'a changé, aucune écriture).
    « resume » peut contenir « {champs} » : la liste des champs modifiés.
    """
    changes = [nom for nom, valeur in champs.items() if getattr(objet, nom) != valeur]
    if not changes:
        return []
    avant = {nom: _affichable(getattr(objet, nom)) for nom in changes}
    with transaction.atomic():
        for nom in changes:
            setattr(objet, nom, champs[nom])
        objet.save()
        historique.tracer(
            action,
            objet,
            par=par,
            via=via,
            resume=resume.format(champs=", ".join(changes)),
            details={"avant": avant, "apres": {nom: _affichable(getattr(objet, nom)) for nom in changes}},
        )
    return changes


# ---------------------------------------------------------------------------
# Choix de partie, favoris
# ---------------------------------------------------------------------------

AUTOMATIQUE = "auto"


def choisir_partie(utilisateur, oeuvre, ensemble, partie, *, par, via="web"):
    """
    « Pour ce morceau (dans cette formation, ou partout si ensemble est None), ma partie est… » (B4).
    partie : une Partie de l'œuvre, None pour « je ne joue pas ce morceau » (tacet), ou AUTOMATIQUE
    pour revenir aux règles (le choix existant va à la corbeille, comme une gomme).
    Renvoie le ChoixPartie (ou None après un retour à l'automatique).
    """
    uuid_choix = ChoixPartie.uuid_pour(utilisateur, oeuvre, ensemble)
    lieu = f"dans « {ensemble.nom} »" if ensemble is not None else "partout"
    with transaction.atomic():
        existant = ChoixPartie.objects.filter(uuid=uuid_choix).first()
        if partie == AUTOMATIQUE:
            if existant is None or existant.supprime:
                return None
            corbeille.mettre_a_la_corbeille(existant, par=par, via=via)
            historique.tracer(
                "choix_partie",
                oeuvre,
                par=par,
                via=via,
                resume=f"« {oeuvre.titre} » : la partie de {nom_compte(utilisateur)} {lieu} est de nouveau choisie automatiquement.",
            )
            return None
        if partie is not None:
            if partie.supprime or partie.oeuvre_id != oeuvre.pk:
                raise EcritureRefusee("Cette partie n'appartient pas (ou plus) à ce morceau : rechargez la page.")
            while partie.remplacee_par_id:  # toujours la version en cours
                partie = partie.remplacee_par
        choix = existant or ChoixPartie(utilisateur=utilisateur, oeuvre=oeuvre, ensemble=ensemble)
        if existant is not None and not existant.supprime and existant.partie_id == (partie.pk if partie else None):
            return existant
        if existant is not None:
            _reactiver(choix)
        choix.partie = partie
        choix.save()
        quoi = f"« {partie.libelle_affiche} »" if partie is not None else "« je ne joue pas ce morceau »"
        historique.tracer(
            "choix_partie",
            choix,
            par=par,
            via=via,
            resume=f"« {oeuvre.titre} » : partie de {nom_compte(utilisateur)} {lieu} : {quoi}.",
        )
    return choix


def changer_favori(utilisateur, oeuvre, favori, *, par, via="web"):
    """Ajoute (favori=True) ou retire une œuvre des favoris d'un compte. Renvoie le nouvel état."""
    uuid_favori = Favori.uuid_pour(utilisateur, oeuvre)
    with transaction.atomic():
        existant = Favori.objects.filter(uuid=uuid_favori).first()
        if not favori:
            if existant is not None and not existant.supprime:
                corbeille.mettre_a_la_corbeille(existant, par=par, via=via)
            return False
        if existant is not None and not existant.supprime:
            return True
        objet = existant or Favori(utilisateur=utilisateur, oeuvre=oeuvre)
        if existant is not None:
            _reactiver(objet)
        objet.save()
        historique.tracer("favori", objet, par=par, via=via, resume=f"« {oeuvre.titre} » ajoutée aux favoris.")
    return True


def nom_compte(utilisateur):
    profil = getattr(utilisateur, "profil", None)
    return getattr(profil, "nom_affiche", "") or utilisateur.get_username()


# ---------------------------------------------------------------------------
# Répertoire et pupitres
# ---------------------------------------------------------------------------


def mettre_au_repertoire(ensemble, oeuvre, statut, *, par, via="web"):
    """
    Met une œuvre au répertoire d'une formation avec ce statut (ou change son statut). Une ligne
    retirée auparavant est réactivée (§4.0.4) plutôt que doublée. Renvoie la ligne Repertoire.
    """
    if statut not in Repertoire.Statut.values:
        raise EcritureRefusee("Statut de répertoire inconnu.")
    if ensemble.supprime or oeuvre.supprime:
        raise EcritureRefusee("Cette formation ou cette œuvre est à la corbeille : restaurez-la d'abord.")
    libelle = Repertoire.Statut(statut).label.lower()
    with transaction.atomic():
        ligne = Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre=oeuvre).first()
        if ligne is not None:
            modifier(
                ligne,
                {"statut": statut},
                par=par,
                via=via,
                resume=f"« {oeuvre.titre} » passe en « {libelle} » au répertoire de « {ensemble.nom} ».",
            )
            return ligne
        ligne = (
            Repertoire.objects.filter(ensemble=ensemble, oeuvre=oeuvre, supprime=True)
            .order_by("-revision")
            .first()
        )
        if ligne is not None:
            _reactiver(ligne)
            ligne.statut = statut
        else:
            ligne = Repertoire(ensemble=ensemble, oeuvre=oeuvre, statut=statut)
        ligne.save()
        historique.tracer(
            "repertoire",
            ligne,
            par=par,
            via=via,
            resume=f"« {oeuvre.titre} » ajoutée au répertoire de « {ensemble.nom} » ({libelle}).",
        )
    return ligne


def retirer_du_repertoire(ligne, *, par, via="web"):
    """Retire une œuvre du répertoire (la ligne va à la corbeille, l'œuvre reste dans la bibliothèque)."""
    with transaction.atomic():
        corbeille.mettre_a_la_corbeille(ligne, par=par, via=via)
        historique.tracer(
            "repertoire",
            ligne,
            par=par,
            via=via,
            resume=f"« {ligne.oeuvre.titre} » retirée du répertoire de « {ligne.ensemble.nom} ».",
        )


def ajouter_pupitre(ensemble, utilisateur, instrument, *, transposition="", cle="", pupitre="", principal=False, par, via="web"):
    if ensemble.supprime:
        raise EcritureRefusee("Cette formation est à la corbeille : restaurez-la d'abord.")
    objet = Pupitre(
        ensemble=ensemble,
        utilisateur=utilisateur,
        instrument=instrument,
        transposition=transposition,
        cle=cle,
        pupitre=pupitre,
        principal=principal,
    )
    with transaction.atomic():
        objet.save()
        historique.tracer(
            "pupitre",
            objet,
            par=par,
            via=via,
            resume=f"Pupitre ajouté dans « {ensemble.nom} » : {nom_compte(utilisateur)}, {objet}.",
        )
    return objet


def retirer_pupitre(objet, *, par, via="web"):
    with transaction.atomic():
        corbeille.mettre_a_la_corbeille(objet, par=par, via=via)
        historique.tracer(
            "pupitre",
            objet,
            par=par,
            via=via,
            resume=f"Pupitre retiré de « {objet.ensemble.nom} » : {nom_compte(objet.utilisateur)}, {objet}.",
        )


# ---------------------------------------------------------------------------
# Fiches
# ---------------------------------------------------------------------------


def creer_oeuvre(champs, *, par, via="web"):
    oeuvre = Oeuvre(**champs)
    return creer(oeuvre, par=par, via=via, resume=f"Œuvre « {oeuvre.titre} » créée (sans partie pour l'instant).")


def creer_ensemble(champs, *, par, via="web"):
    ensemble = Ensemble(**champs)
    return creer(ensemble, par=par, via=via, resume=f"Formation « {ensemble.nom} » créée.")


# Champs dont dépend le nom d'un fichier de Bibliothèque/ (titre, compositeur, libellé affiché).
CHAMPS_NOM_OEUVRE = {"titre", "compositeur"}
CHAMPS_NOM_PARTIE = {"libelle", "instrument", "type", "transposition", "cle", "pupitre", "tonalite"}


def planifier_rangement(raison):
    """
    Les dossiers de Bibliothèque/ suivent titres et libellés (§3.1) : le worker (seul à écrire dans
    la bibliothèque) remet les fichiers à leur place par la tâche « renommer_fichiers ». Une seule
    tâche en attente suffit : elle range tout ce qui n'est pas à sa place.
    """
    from bibliotheque.models import Tache

    deja = Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE).exists()
    if not deja:
        taches.planifier("renommer_fichiers", {"raison": raison})


def modifier_partie(partie, champs, *, par, via="web"):
    """Corrige la fiche d'une partie (jamais son fichier : une nouvelle version passe par remplacer_partie)."""
    if "fichier" in champs or "fichier_id" in champs:
        raise EcritureRefusee("Le fichier d'une partie ne change jamais : utilisez « Remplacer le PDF ».")
    return modifier(
        partie,
        champs,
        par=par,
        via=via,
        resume=f"Partie « {partie.oeuvre.titre} – {partie.libelle_affiche} » modifiée ({{champs}}).",
    )


def maintenant():
    return timezone.now()
