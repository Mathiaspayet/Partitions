"""
Import d'un dossier du NAS (besoin I3, architecture §10.1).

Les dossiers partagés ouverts à Partitions à l'installation (PARTITIONS_PARTAGES, par exemple
« /volume1/musique ») sont montés en lecture seule dans le worker sous /nas<chemin>
(« /nas/volume1/musique »). Le conteneur « app » ne les voit pas : il demande au serveur interne du
worker (GET /explorer?chemin=…, en-tête X-Jeton-Interne) la liste des sous-dossiers.

- explorer(chemin) : sous-dossiers et nombre de fichiers importables (dans le worker) ;
- reponse_explorer(chemin) : (statut HTTP, dictionnaire) pour le serveur interne du worker ;
- demander_exploration(chemin) : côté « app », appelle le worker (ou explorer() directement sur un
  poste de développement, sans jeton interne) ;
- planifier_import(chemin, utilisateur=…) : crée la tâche « importer_dossier » ;
- importer(chemin, utilisateur=…, tache=…) : dans le worker, COPIE chaque PDF ou photo dans
  Originaux/ (la source n'est jamais touchée), crée son Import (source « dossier ») puis prépare son
  analyse. Les fichiers déjà connus (même empreinte) sont sautés.

Les chemins échangés sont ceux du NAS, tels que la personne les connaît (« /volume1/musique/Harmonie »).
Ils sont toujours mis sous la forme Unicode NFC (« é » en un seul caractère) : un chemin tapé ou collé
depuis un Mac (forme NFD, « e » suivi de l'accent) désigne le même dossier, et un dossier écrit en NFD
sur le disque est retrouvé à partir de son nom tapé normalement.

Le dossier de Partitions lui-même (la bibliothèque) peut se trouver dans un dossier partagé ouvert :
c'est la disposition du guide (bibliothèque /volume1/musique/Partitions, partage /volume1/musique).
Il n'est jamais importé : l'explorateur le montre « non importable » sans compter ses fichiers,
l'import d'un dossier parent le saute, et le choisir (lui ou l'un de ses dossiers) est refusé. Il est
reconnu à son identité sur le disque (périphérique et inode, les mêmes sous /nas et sous la racine de
la bibliothèque du worker), et par son chemin du NAS (PARTITIONS_BIBLIOTHEQUE_NAS) quand il est connu.
"""
import logging
import os
import time
from pathlib import Path

from django.conf import settings
from django.db import transaction

from bibliotheque import fichiers, historique
from bibliotheque.taches import planifier, point_de_controle

from . import dates, services
from .models import Import

logger = logging.getLogger(__name__)

# Comptage des fichiers d'un sous-dossier : on s'arrête à ce nombre (affiché « plus de 1000 »)…
LIMITE_COMPTAGE = 1000
# …et au bout de ce temps pour toute la page (un dossier de 50 000 photos ne bloque pas l'affichage).
BUDGET_COMPTAGE_S = 3.0
# Noms de fichiers montrés dans l'explorateur.
LIMITE_NOMS = 50


class CheminRefuse(Exception):
    """Le chemin demandé n'est pas dans un dossier partagé ouvert à Partitions, ou n'existe pas."""


class ExplorationImpossible(Exception):
    """Le worker ne répond pas : le message dit quoi faire."""


# ---------------------------------------------------------------------------
# Chemins
# ---------------------------------------------------------------------------


def racine_nas():
    return Path(settings.PARTITIONS_RACINE_NAS)


def partages():
    """Les dossiers partagés ouverts à Partitions (« /volume1/musique »), sans doublon, dans l'ordre."""
    vus = []
    for partage in settings.PARTITIONS_PARTAGES or []:
        propre = "/" + fichiers.nfc(str(partage).strip().strip("/"))
        if propre != "/" and propre not in vus:
            vus.append(propre)
    return vus


def normaliser_chemin(chemin):
    """
    « volume1//musique/ » -> « /volume1/musique » ; « » ou « / » -> « » (la racine). Refuse « .. ».
    Le résultat est en NFC, quelle que soit la forme tapée.
    """
    texte = fichiers.nfc(str(chemin or "")).strip().replace("\\", "/")
    morceaux = [morceau for morceau in texte.split("/") if morceau not in ("", ".")]
    if any(morceau == ".." for morceau in morceaux):
        raise CheminRefuse("Ce chemin n'est pas valide.")
    return _completer("/" + "/".join(morceaux)) if morceaux else ""


def _completer(chemin):
    """
    File Station de DSM montre les chemins sans le volume (« /musique/Harmonie ») : un chemin tapé
    ainsi est complété par le dossier partagé du même nom (« /volume1/musique/Harmonie »), s'il n'y en
    a qu'un. Un chemin déjà complet, ou ambigu, est rendu tel quel.
    """
    ouverts = partages()
    if any(chemin == partage or chemin.startswith(partage + "/") for partage in ouverts):
        return chemin
    premier, _, reste = chemin.lstrip("/").partition("/")
    candidats = [partage for partage in ouverts if partage.rsplit("/", 1)[-1] == premier]
    if len(candidats) != 1:
        return chemin
    return candidats[0] + ("/" + reste if reste else "")


def _identite(chemin):
    """(périphérique, inode) d'un dossier, ou None s'il ne peut pas être lu."""
    try:
        etat = os.stat(chemin)
    except (OSError, ValueError):
        return None
    return (etat.st_dev, etat.st_ino)


def identites_bibliotheque():
    """
    Les identités sur le disque du dossier de Partitions : sa racine dans le worker et, quand le
    chemin du NAS de la bibliothèque est connu, ce même chemin vu sous /nas. Un montage du même
    dossier (le partage /volume1/musique monté en lecture seule) garde le périphérique et l'inode.
    """
    candidats = [fichiers.racine_bibliotheque()]
    chemin_nas_bibliotheque = str(settings.PARTITIONS_BIBLIOTHEQUE_NAS or "").strip().strip("/")
    if chemin_nas_bibliotheque:
        candidats.append(racine_nas() / chemin_nas_bibliotheque)
    return {identite for identite in map(_identite, candidats) if identite is not None}


def est_la_bibliotheque(dossier, identites=None):
    """Vrai si ce dossier monté est le dossier de Partitions lui-même."""
    identites = identites_bibliotheque() if identites is None else identites
    return bool(identites) and _identite(dossier) in identites


def _dans_la_bibliotheque(reel, base, identites):
    """Vrai si « reel » (sous le partage « base ») est le dossier de Partitions ou l'un de ses dossiers."""
    courant = Path(reel)
    while True:
        if est_la_bibliotheque(courant, identites):
            return True
        if str(courant) == base or courant.parent == courant:
            return False
        courant = courant.parent


def resoudre(chemin):
    """
    Le dossier monté qui correspond au chemin du NAS donné, après résolution des liens symboliques.
    Lève CheminRefuse s'il sort des dossiers partagés ouverts à Partitions, n'existe pas, ou s'il est
    le dossier de Partitions lui-même (ou l'un de ses dossiers).
    """
    chemin = normaliser_chemin(chemin)
    if not chemin:
        raise CheminRefuse("Choisissez d'abord un dossier partagé.")
    racine = racine_nas()
    reel = os.path.realpath(_sur_le_disque(racine, chemin))
    for partage in partages():
        base = os.path.realpath(_sur_le_disque(racine, partage))
        if reel == base or reel.startswith(base + os.sep):
            if not os.path.isdir(reel):
                raise CheminRefuse(f"Le dossier « {chemin} » n'existe pas (ou plus) sur le NAS.")
            if _dans_la_bibliotheque(reel, base, identites_bibliotheque()):
                raise CheminRefuse(
                    f"« {chemin} » fait partie du dossier de Partitions lui-même : ses partitions sont déjà "
                    "dans la bibliothèque (et ses livrets en sont tirés). Choisissez un autre dossier."
                )
            return Path(reel)
    raise CheminRefuse(
        f"Le dossier « {chemin} » n'est pas dans les dossiers partagés ouverts à Partitions. "
        "Choisissez un dossier dans la liste."
    )


def _sur_le_disque(racine, chemin):
    """
    Le chemin monté de « chemin » (NFC) : chaque élément est cherché tel quel, puis sous une autre
    forme Unicode (un dossier créé depuis un Mac est souvent écrit en NFD). Un élément introuvable est
    gardé tel quel : resoudre() dira alors que le dossier n'existe pas.
    """
    courant = Path(racine)
    for nom in chemin.strip("/").split("/"):
        courant = _element(courant, nom) or courant / nom
    return courant


def _element(parent, nom):
    """L'entrée « nom » du dossier « parent », quelle que soit sa forme Unicode, ou None."""
    if os.path.lexists(parent / nom):
        return parent / nom
    try:
        entrees = os.listdir(parent)
    except OSError:
        return None
    for entree in entrees:
        if fichiers.nfc(entree) == nom:
            return parent / entree
    return None


def chemin_nas(absolu):
    """Chemin du NAS (« /volume1/musique/Harmonie ») d'un dossier monté sous la racine."""
    relatif = os.path.relpath(absolu, os.path.realpath(racine_nas()))
    return "/" + Path(relatif).as_posix().strip("/") if relatif != "." else ""


def _parent(chemin):
    """Le dossier au-dessus (None pour la racine, « » pour revenir à la liste des dossiers partagés)."""
    if not chemin:
        return None
    if chemin in partages():
        return ""
    parent = chemin.rsplit("/", 1)[0]
    return parent or ""


# ---------------------------------------------------------------------------
# Exploration (dans le worker)
# ---------------------------------------------------------------------------


def _a_importer(dossier, identites):
    """Les fichiers importables sous « dossier », sans jamais entrer dans le dossier de Partitions."""
    return fichiers.parcourir(
        dossier,
        extensions=fichiers.EXTENSIONS_IMPORT,
        ignorer=lambda sous_dossier: est_la_bibliotheque(sous_dossier, identites),
    )


def _compter(dossier, limite, echeance, identites=frozenset()):
    """Nombre de fichiers importables sous « dossier » ; (nombre, complet ?)."""
    nombre = 0
    for _chemin in _a_importer(dossier, identites):
        nombre += 1
        if nombre >= limite or time.monotonic() > echeance:
            return nombre, False
    return nombre, True


def _entree(nom, chemin, monte, echeance, identites):
    """Un dossier de la liste : le dossier de Partitions lui-même porte « bibliotheque » et ne compte pas."""
    if est_la_bibliotheque(monte, identites):
        return {"nom": nom, "chemin": chemin, "nb_fichiers": 0, "complet": True, "bibliotheque": True}
    nombre, complet = _compter(monte, LIMITE_COMPTAGE, echeance, identites)
    return {"nom": nom, "chemin": chemin, "nb_fichiers": nombre, "complet": complet}


def explorer(chemin=""):
    """
    Contenu d'un dossier du NAS pour la page « Importer un dossier » :
    {"chemin", "parent", "dossiers": [{"nom", "chemin", "nb_fichiers", "complet"[, "bibliotheque"]}],
     "fichiers": [{"nom", "taille"}] (au plus 50), "nb_fichiers" (directement dedans),
     "nb_fichiers_total", "complet"}.
    À la racine (chemin vide), les dossiers sont les dossiers partagés ouverts à Partitions.
    Le dossier de Partitions lui-même porte « bibliotheque »: True (non importable, 0 fichier compté).
    Lève CheminRefuse.
    """
    chemin = normaliser_chemin(chemin)
    echeance = time.monotonic() + BUDGET_COMPTAGE_S
    identites = identites_bibliotheque()
    if not chemin:
        dossiers = []
        for partage in partages():
            monte = _sur_le_disque(racine_nas(), partage)
            if not monte.is_dir():
                continue
            dossiers.append(_entree(partage, partage, monte, echeance, identites))
        return {
            "chemin": "",
            "parent": None,
            "dossiers": dossiers,
            "fichiers": [],
            "nb_fichiers": 0,
            "nb_fichiers_total": sum(dossier["nb_fichiers"] for dossier in dossiers),
            "complet": all(dossier["complet"] for dossier in dossiers),
        }

    dossier = resoudre(chemin)
    sous_dossiers, noms = [], []
    try:
        entrees = sorted(os.scandir(dossier), key=lambda entree: services._cle_tri_nom(entree.name))
    except OSError:
        raise CheminRefuse(f"Le dossier « {chemin} » ne peut pas être lu.") from None
    for entree in entrees:
        try:
            if entree.is_symlink():
                continue
            if entree.is_dir():
                if not fichiers.dossier_est_ignore(entree.name):
                    sous_dossiers.append(entree)
            elif entree.is_file() and not fichiers.est_ignore(entree.name):
                if services.extension(entree.name) in fichiers.EXTENSIONS_IMPORT:
                    noms.append({"nom": fichiers.nfc(entree.name), "taille": entree.stat().st_size})
        except OSError:
            continue
    dossiers = []
    complet_total = True
    total = len(noms)
    for entree in sous_dossiers:
        nom = fichiers.nfc(entree.name)
        sous_dossier = _entree(nom, f"{chemin}/{nom}", entree.path, echeance, identites)
        complet_total = complet_total and sous_dossier["complet"]
        total += sous_dossier["nb_fichiers"]
        dossiers.append(sous_dossier)
    return {
        "chemin": chemin,
        "parent": _parent(chemin),
        "dossiers": dossiers,
        "fichiers": noms[:LIMITE_NOMS],
        "nb_fichiers": len(noms),
        "nb_fichiers_total": total,
        "complet": complet_total,
    }


def reponse_explorer(chemin):
    """Pour le serveur interne du worker (GET /explorer?chemin=) : (statut HTTP, dictionnaire JSON)."""
    try:
        return 200, explorer(chemin)
    except CheminRefuse as erreur:
        return 404, {"erreur": "introuvable", "message": str(erreur)}


def demander_exploration(chemin):
    """
    Côté « app » : demande au worker le contenu d'un dossier du NAS. Sur un poste de développement
    (pas de jeton interne), explore directement. Lève CheminRefuse ou ExplorationImpossible.
    """
    jeton = settings.PARTITIONS_JETON_INTERNE
    if not jeton:
        if settings.MODE_DEVELOPPEMENT:
            return explorer(chemin)
        raise ExplorationImpossible(
            "Le jeton interne manque dans la configuration : relancez l'installation (guide d'installation, "
            "« Changer une adresse ou un dossier partagé »)."
        )
    from exploitation import client_worker  # connexion directe au worker, jamais par un proxy

    try:
        return client_worker.explorer(chemin or "")
    except client_worker.RefusDuWorker as erreur:
        raise CheminRefuse(str(erreur)) from None
    except client_worker.WorkerInjoignable as erreur:
        if erreur.statut is not None:  # le worker a répondu, mais par un refus ou une erreur
            raise ExplorationImpossible(
                "Le service d'import a refusé la demande. Réessayez dans une minute ; si cela recommence, "
                "regardez la page « État »."
            ) from None
        raise ExplorationImpossible(
            "Le service d'import (worker) ne répond pas : il démarre peut-être. Réessayez dans une minute."
        ) from None


# ---------------------------------------------------------------------------
# Import (tâche « importer_dossier », dans le worker)
# ---------------------------------------------------------------------------


def planifier_import(chemin, *, utilisateur):
    """Crée la tâche « importer_dossier » (le chemin est vérifié par le worker). Renvoie la Tache."""
    chemin = normaliser_chemin(chemin)
    if not chemin:
        raise CheminRefuse("Choisissez d'abord un dossier.")
    with transaction.atomic():
        tache = planifier(
            "importer_dossier",
            {"chemin": chemin, "utilisateur": getattr(utilisateur, "pk", None)},
            priorite=services.PRIORITE_ANALYSE,
        )
        historique.tracer(
            "importer_dossier",
            None,
            par=utilisateur,
            via="web",
            resume=f"Import du dossier « {chemin} » demandé.",
            details={"chemin": chemin, "tache": tache.pk},
        )
    return tache


def _ecrire_progression(tache, resultats, dernier, force=False):
    if tache is None:
        return
    maintenant = time.monotonic()
    if not force and maintenant - dernier[0] < 1:
        return
    dernier[0] = maintenant
    tache.resultat = dict(resultats)
    tache.save(update_fields=["resultat"])


def importer(chemin, *, utilisateur=None, tache=None):
    """
    Copie dans Originaux/ chaque PDF ou photo du dossier (sous-dossiers compris, sauf le dossier de
    Partitions lui-même) et crée un Import par fichier. Renvoie {"total", "fait", "importes", "deja_connus", "erreurs", "chemin"}.
    Lève CheminRefuse si le dossier n'est pas accessible.
    """
    chemin = normaliser_chemin(chemin)
    dossier = resoudre(chemin)
    # Le dossier de Partitions (s'il est dans le dossier choisi) n'est jamais parcouru : sa corbeille,
    # ses livrets et ses originaux écartés reviendraient comme de nouveaux imports.
    a_importer = list(_a_importer(dossier, identites_bibliotheque()))
    resultats = {"chemin": chemin, "total": len(a_importer), "fait": 0, "importes": 0, "deja_connus": 0, "erreurs": 0}
    dernier = [0.0]
    _ecrire_progression(tache, resultats, dernier, force=True)
    for source in a_importer:
        # Le chemin à partir du dossier choisi : « Marche/scan.pdf » propose « Marche » comme titre.
        # « source » reste le chemin réel (peut-être en NFD) ; le nom gardé en base est en NFC.
        relatif = fichiers.nfc(source.relative_to(dossier).as_posix())
        try:
            empreinte = fichiers.sha256_fichier(source)
            if services.doublon_par_empreintes({empreinte}) is not None:
                resultats["deja_connus"] += 1
            else:
                _importer_fichier(source, relatif, empreinte, chemin, utilisateur)
                resultats["importes"] += 1
        except Exception:  # noqa: BLE001 - un fichier illisible sur le NAS ne bloque pas les autres
            logger.exception("Import du dossier %s : « %s » n'a pas pu être copié", chemin, relatif)
            resultats["erreurs"] += 1
        resultats["fait"] += 1
        _ecrire_progression(tache, resultats, dernier)
        point_de_controle()  # le worker regarde aussi « À importer » pendant un long import (CO-01)
    _ecrire_progression(tache, resultats, dernier, force=True)
    with transaction.atomic():
        historique.tracer(
            "importer_dossier",
            None,
            par=utilisateur,
            via="web",
            resume=(
                f"Dossier « {chemin} » importé : {resultats['importes']} fichier(s) copié(s), "
                f"{resultats['deja_connus']} déjà connu(s), {resultats['erreurs']} illisible(s)."
            ),
            details=resultats,
        )
    return resultats


def _importer_fichier(source, relatif, empreinte, chemin, utilisateur):
    etat_disque = source.stat()
    taille = etat_disque.st_size
    chemin_rel = fichiers.copier(source, fichiers.chemin_original(source.name))
    copie = fichiers.chemin_absolu(chemin_rel)
    if fichiers.sha256_fichier(copie) != empreinte:  # pragma: no cover - fichier modifié pendant la copie
        raise OSError(f"« {relatif} » a changé pendant sa copie : il sera repris au prochain import du dossier.")
    with transaction.atomic():
        imp = Import.objects.create(
            utilisateur=utilisateur if getattr(utilisateur, "is_authenticated", False) else None,
            source=Import.Source.DOSSIER,
            nom_origine=relatif[:500],
            originaux=[{"chemin": chemin_rel, "sha256": empreinte, "taille": taille, **dates.noter(etat_disque.st_mtime)}],
            etat=Import.Etat.RECU,
        )
        historique.tracer(
            "recevoir_import",
            imp,
            par=utilisateur,
            via="web",
            resume=f"Fichier « {relatif} » copié depuis le dossier « {chemin} » : il va être analysé.",
        )
        # Planifiée avec l'Import : un arrêt brutal avant la fin de preparer() ne le laisse pas « reçu »
        # pour toujours (à la reprise de l'import du dossier, ce fichier est « déjà connu »).
        reception = services.planifier_reception(imp)
    try:
        services.preparer(imp)
    except Exception:  # noqa: BLE001 - la copie est faite : la tâche « recevoir_arrivee » reprend la suite
        logger.exception("Import du dossier %s : préparation de « %s » confiée au worker", chemin, relatif)
    else:
        services.clore_reception(reception)
    return imp
