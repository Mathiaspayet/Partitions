"""
Écritures faites depuis les pages web (fiches, formations, choix de partie...), architecture §4.0 et §9.

Chaque fonction :
- écrit par un save() par objet (Synchronisable.save donne la révision dans la même transaction) ;
  jamais de QuerySet.update(), bulk_create() ni delete() ;
- trace l'action dans l'historique (bibliotheque.historique.tracer), dans la même transaction ;
- passe par bibliotheque.corbeille pour retirer quelque chose (jamais d'effacement).

Les objets à uuid déterministe (ChoixPartie, Favori, MorceauArchive) et les lignes de répertoire sont réactivés
s'ils existent déjà à la corbeille (§4.0.4) : on ne crée jamais un second objet pour la même chose.
"""
from django.db import transaction
from django.utils import timezone

from bibliotheque import corbeille, droits, fiches, historique, taches
from bibliotheque.models import ChoixPartie, Ensemble, Favori, MorceauArchive, Oeuvre, Pupitre, Repertoire, Setlist
from bibliotheque.setlists import enregistrer_setlist


class EcritureRefusee(ValueError):
    """L'écriture demandée est impossible ; le message, en français, dit pourquoi et quoi faire."""


def _reactiver(objet):
    """Sort un objet de la corbeille en mémoire (il sera enregistré par l'appelant)."""
    objet.supprime = False
    objet.supprime_le = None
    objet.lot_suppression = None
    objet.suppression_directe = False


def creer(objet, *, par, via="web", resume):
    """Enregistre un objet neuf, avec la personne qui l'ajoute (cree_par, bibliotheque.droits), et trace sa création."""
    if getattr(objet, "cree_par_id", "sans auteur") is None:
        objet.cree_par = droits.auteur(par)
    with transaction.atomic():
        objet.save()
        historique.tracer("creer", objet, par=par, via=via, resume=resume)
    return objet


def modifier(objet, champs, *, par, via="web", resume, action="modifier", base=None):
    """
    Change les champs donnés ({nom: valeur}) d'un objet synchronisable et trace ce qui a changé, par la
    fonction partagée des fiches (bibliotheque.fiches.modifier, §8.2) : la ligne est relue au moment
    d'écrire et seuls les champs modifiés sont enregistrés. « base » (fiche ouverte depuis un moment) :
    les valeurs affichées au chargement de la page ; un champ que la personne n'a pas touché n'est pas
    écrit, même si Claude, une tablette ou l'autre compte l'a changé entre-temps.
    Renvoie la liste des champs modifiés (vide : rien n'a changé, aucune écriture), avec « conflits ».
    « resume » peut contenir « {champs} » : la liste des champs modifiés.
    """
    try:
        return fiches.modifier(objet, champs, par=par, via=via, resume=resume, action=action, base=base)
    except fiches.ModificationImpossible as refus:
        raise EcritureRefusee(str(refus)) from refus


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
    if par is not None:  # le sien, celui d'un compte qui partage avec lui, ou tous pour l'administrateur
        droits.verifier_suppression(par, ChoixPartie(utilisateur=utilisateur, oeuvre=oeuvre, ensemble=ensemble))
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


def archiver_morceau(utilisateur, ensemble, oeuvre, archive, *, par, via="web"):
    """
    Archive un morceau pour une seule personne, dans une formation (archive=True), ou le remet en cours.
    Le répertoire et les autres personnes ne changent pas. Renvoie le nouvel état.
    """
    with transaction.atomic():
        existant = MorceauArchive.objects.filter(uuid=MorceauArchive.uuid_pour(utilisateur, ensemble, oeuvre)).first()
        if archive == (existant is not None and not existant.supprime):
            return archive
        if not archive:
            corbeille.supprimer_directement(existant)  # une seule ligne d'historique, plus bas
        else:
            if not (
                Ensemble.objets_actifs.filter(pk=ensemble.pk).exists() and Oeuvre.objets_actifs.filter(pk=oeuvre.pk).exists()
            ):
                raise EcritureRefusee("Cette formation ou ce morceau est à la corbeille : restaurez-le d'abord.")
            objet = existant or MorceauArchive(utilisateur=utilisateur, ensemble=ensemble, oeuvre=oeuvre)
            _reactiver(objet)
            objet.save()
        historique.tracer(
            "archiver_morceau",
            oeuvre,
            par=par,
            via=via,
            resume=f"« {oeuvre.titre} » ({ensemble.nom}) {'archivé' if archive else 'remis en cours'} pour {nom_compte(utilisateur)}.",
        )
    return archive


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
    libelle = Repertoire.Statut(statut).label.lower()
    with transaction.atomic():
        # Relues au moment d'écrire : l'autre compte a pu les mettre à la corbeille depuis leur lecture.
        if not (
            Ensemble.objets_actifs.filter(pk=ensemble.pk).exists() and Oeuvre.objets_actifs.filter(pk=oeuvre.pk).exists()
        ):
            raise EcritureRefusee("Cette formation ou ce morceau est à la corbeille : restaurez-le d'abord.")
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
        ligne.cree_par = droits.auteur(par)  # une ligne réactivée est à la personne qui la remet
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


def _setlist_a_ecrire(setlist, par):
    """La setlist relue dans la transaction qui l'écrit : ce qu'une tablette, Claude ou un autre toucher vient d'y changer reste."""
    setlist = Setlist.objets_actifs.filter(pk=setlist.pk).first()
    if setlist is None:
        raise EcritureRefusee("Cette setlist vient d'être mise à la corbeille : choisissez-en une autre.")
    droits.verifier_setlist(par, setlist)
    if setlist.deposee_par_id:  # l'écrire la confirmerait (§4.7), sans que personne l'ait relue
        raise EcritureRefusee(f"« {setlist.titre} » est à confirmer après une restauration du NAS : ouvrez-la d'abord.")
    return setlist


def ajouter_a_la_setlist(setlist, oeuvre, *, par, via="web"):
    """Met ce morceau à la fin de la setlist et renvoie la clé de son élément (de quoi annuler)."""
    with transaction.atomic():
        setlist = _setlist_a_ecrire(setlist, par)
        elements = list(setlist.elements or [])
        if any(element.get("oeuvre") == str(oeuvre.uuid) for element in elements):  # deux touchers, ou ajouté ailleurs
            raise EcritureRefusee(f"« {oeuvre.titre} » est déjà dans « {setlist.titre} ». Pour l'y mettre deux fois, ouvrez la setlist.")
        elements.append({"type": "oeuvre", "oeuvre": str(oeuvre.uuid)})
        setlist = enregistrer_setlist({"uuid": str(setlist.uuid), "elements": elements}, par=par, via=via)
    return setlist.elements[-1]["cle"]


def retirer_de_la_setlist(setlist, oeuvre, cle, *, par, via="web"):
    """Annule un ajout : retire cet élément-là, s'il est encore dans la setlist et si c'est bien ce morceau."""
    with transaction.atomic():
        setlist = _setlist_a_ecrire(setlist, par)
        elements = list(setlist.elements or [])
        restants = [e for e in elements if (e["cle"], e.get("oeuvre")) != (cle, str(oeuvre.uuid))]
        if len(restants) < len(elements):
            enregistrer_setlist({"uuid": str(setlist.uuid), "elements": restants}, par=par, via=via)


def ajouter_pupitre(ensemble, utilisateur, instrument, *, transposition="", cle="", pupitre="", principal=False, par, via="web"):
    """Ajoute un pupitre, et ouvre la formation à la personne qui le reçoit (d'où le contrôle de droit)."""
    if par is not None:
        droits.verifier_pupitre(par, ensemble, utilisateur)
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
        # Relue au moment d'écrire : l'autre compte a pu la mettre à la corbeille depuis sa lecture.
        if not Ensemble.objets_actifs.filter(pk=ensemble.pk).exists():
            raise EcritureRefusee("Cette formation est à la corbeille : restaurez-la d'abord.")
        objet.save()
        droits.ouvrir_formation(utilisateur, ensemble)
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
    """Crée une formation, visible aussitôt par la personne qui la crée (et par les administrateurs)."""
    ensemble = Ensemble(**champs)
    with transaction.atomic():
        creer(ensemble, par=par, via=via, resume=f"Formation « {ensemble.nom} » créée.")
        if ensemble.cree_par_id is not None:
            droits.ouvrir_formation(ensemble.cree_par, ensemble, relever=False)
    return ensemble


# Champs dont dépend le nom d'un fichier de Bibliothèque/ (titre, compositeur, libellé affiché).
CHAMPS_NOM_OEUVRE = {"titre", "compositeur"}
CHAMPS_NOM_PARTIE = {"libelle", "instrument", "type", "transposition", "cle", "pupitre", "tonalite"}


def planifier_rangement(raison):
    """
    Les dossiers de Bibliothèque/ suivent titres et libellés (§3.1) : le worker (seul à écrire dans
    la bibliothèque) remet les fichiers à leur place par la tâche « renommer_fichiers ». Même fonction
    que le connecteur Claude et la validation d'un import : une seule tâche en attente suffit
    (bibliotheque.taches.planifier_rangement).
    """
    taches.planifier_rangement(raison)


def maintenant():
    return timezone.now()
