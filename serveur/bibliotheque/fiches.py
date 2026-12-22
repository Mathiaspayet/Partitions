"""
Fiches ouvertes depuis un moment (architecture §8.2 et §9) : la façon commune d'écrire les champs
qu'une personne a corrigés sur une fiche (œuvre, formation, partie, profil...) qui est peut-être restée
ouverte pendant qu'une tablette, Claude ou l'autre compte changeait la même ligne.

    champs = fiches.modifier(oeuvre, {"titre": "Libertango", "compositeur": "Piazzolla"},
                             base={"titre": "Libertango (2)", "compositeur": "Piazzolla"},
                             par=compte, via="web", resume="Fiche de « Libertango » modifiée ({champs}).")

Règles (les mêmes que la synchro des tablettes, §6.4.3) :
- la ligne est relue DANS la transaction : on compare à l'état du NAS au moment d'écrire ;
- « base » : les valeurs que la personne avait sous les yeux (une page web : celles du formulaire à son
  chargement). Un champ envoyé avec sa valeur de base n'a pas été touché : il n'est pas écrit, même si
  quelqu'un l'a changé entre-temps (sinon la page remettrait l'ancienne valeur) ;
- un champ changé par la personne ET changé entre-temps ailleurs, à une autre valeur, est un conflit :
  la valeur de la personne, la plus récente, est écrite ; l'ancienne est notée dans l'historique
  (« conflit », les deux valeurs dans le détail) ;
- seuls les champs modifiés sont enregistrés (save(update_fields=...)) : le reste de la ligne n'est
  jamais remis à une ancienne valeur. Sans « base » (outil de Claude qui n'envoie que ce qui change,
  page ancienne), chaque champ envoyé qui diffère du NAS est écrit.

parties.modifier_partie suit les mêmes règles (trier, tracer_conflit) ; une setlist, elle, garde en plus
la version remplacée dans une copie (setlists.enregistrer_setlist, §6.4.3).
"""
import copy
import datetime

from django.db import transaction

from . import historique


class ModificationImpossible(ValueError):
    """L'écriture demandée est impossible ; le message, en français, dit pourquoi et quoi faire."""


class ChampsModifies(list):
    """Les noms des champs écrits ; « conflits » : ceux qui avaient aussi changé ailleurs entre-temps."""

    def __init__(self, champs=(), conflits=()):
        super().__init__(champs)
        self.conflits = list(conflits)


def comparable(valeur):
    """Une valeur de champ sous la forme où on la compare et où on la note dans l'historique (JSON)."""
    if valeur is None or isinstance(valeur, (str, int, float, bool, list, dict)):
        return valeur
    if isinstance(valeur, (datetime.date, datetime.time)):
        return valeur.isoformat()
    if hasattr(valeur, "uuid"):
        return str(valeur.uuid)
    return str(valeur)


def trier(champs, actuels, base=None):
    """
    Décide, champ par champ, ce qui s'écrit. « champs » : {nom: valeur voulue} ; « actuels » : {nom:
    valeur actuelle sur le NAS} ; « base » : {nom: valeur que la personne avait sous les yeux}.
    Renvoie (champs à écrire, noms des champs en conflit).
    """
    a_ecrire, conflits = {}, []
    for nom, valeur in champs.items():
        voulu, actuel = comparable(valeur), comparable(actuels[nom])
        if base is not None and nom in base:
            vu = comparable(base[nom])
            if voulu == vu:
                continue  # pas touché par la personne : la valeur actuelle du NAS reste
            if actuel not in (vu, voulu):
                conflits.append(nom)
        if voulu != actuel:
            a_ecrire[nom] = valeur
    return a_ecrire, conflits


def lisible(valeur, longueur=120):
    """Une ancienne valeur telle qu'on la montre dans la phrase de l'historique (la page n'affiche que la phrase)."""
    if valeur is None or valeur == "" or valeur == []:
        texte = "(vide)"
    elif isinstance(valeur, (list, tuple)):
        texte = ", ".join(str(v) for v in valeur)
    elif isinstance(valeur, (datetime.date, datetime.time)):
        texte = valeur.isoformat()
    else:
        texte = str(valeur)
    texte = " ".join(texte.split())
    return texte if len(texte) <= longueur else texte[: longueur - 1] + "…"


def tracer_conflit(objet, conflits, avant, apres, *, par, via, quoi, appareil=None, anciennes=None):
    """
    Note dans l'historique les valeurs remplacées d'un conflit (§6.4.3) : rien n'est perdu. La phrase
    (seule montrée par la page Historique) cite l'ancienne valeur de chaque champ ; le détail garde les
    deux versions. « anciennes » : {champ: ancienne valeur lisible}, par défaut celles d'« avant ».
    """
    anciennes = anciennes or {nom: lisible(avant[nom]) for nom in conflits}
    valeurs = " ; ".join(f"{nom} « {anciennes[nom]} »" for nom in conflits)
    historique.tracer(
        "conflit",
        objet,
        par=par,
        via=via,
        appareil=appareil,
        resume=(
            f"Conflit sur {quoi} ({', '.join(conflits)}) : modifiée entre-temps ailleurs ; la nouvelle valeur "
            f"a été gardée. Valeur{'s' if len(conflits) > 1 else ''} remplacée{'s' if len(conflits) > 1 else ''} : {valeurs}."
        ),
        details={
            "champs": list(conflits),
            "gagnant": "recu",
            "serveur": {nom: avant[nom] for nom in conflits},
            "recu": {nom: apres[nom] for nom in conflits},
        },
    )


def modifier(objet, champs, *, par, via, resume, base=None, action="modifier", appareil=None, quoi=None):
    """
    Écrit les champs voulus ({nom: valeur du modèle}) d'un objet synchronisable selon les règles du
    module, et trace ce qui a changé (« resume » peut contenir « {champs} »). Renvoie ChampsModifies
    (vide : rien n'a changé, aucune écriture). L'objet reçu est remis à l'état écrit sur le NAS.
    Lève ModificationImpossible si la ligne est à la corbeille. « quoi » : comment nommer l'objet dans
    la ligne de conflit (par défaut « « <objet> » »).
    """
    modele = type(objet)
    with transaction.atomic():
        ligne = modele.objects.get(pk=objet.pk)  # relue : l'état du NAS au moment d'écrire
        if getattr(ligne, "supprime", False):
            raise ModificationImpossible(
                f"« {ligne} » est à la corbeille : restaurez-le depuis la corbeille avant de le modifier."
            )
        a_ecrire, conflits = trier(champs, {nom: getattr(ligne, nom) for nom in champs}, base)
        if a_ecrire:
            avant = {nom: comparable(getattr(ligne, nom)) for nom in a_ecrire}
            anciennes = {nom: lisible(getattr(ligne, nom)) for nom in conflits}
            for nom, valeur in a_ecrire.items():
                setattr(ligne, nom, copy.deepcopy(valeur) if isinstance(valeur, (list, dict)) else valeur)
            ligne.save(update_fields=list(a_ecrire))
            apres = {nom: comparable(getattr(ligne, nom)) for nom in a_ecrire}
            if conflits:
                tracer_conflit(
                    ligne, conflits, avant, apres, par=par, via=via, appareil=appareil, quoi=quoi or f"« {ligne} »",
                    anciennes=anciennes,
                )
            historique.tracer(
                action,
                ligne,
                par=par,
                via=via,
                appareil=appareil,
                resume=resume.replace("{champs}", ", ".join(a_ecrire)),
                details={"avant": avant, "apres": apres},
            )
    for champ in modele._meta.concrete_fields:
        setattr(objet, champ.attname, getattr(ligne, champ.attname))
    return ChampsModifies(a_ecrire, conflits)
