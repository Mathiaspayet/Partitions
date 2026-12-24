"""
File de tâches du worker (architecture §9 et §10.1).

- planifier(type, parametres, priorite=5) crée une Tache « en attente » ; le worker la prendra
  (la plus haute priorité d'abord, puis la plus ancienne).
- Chaque application déclare ses gestionnaires dans son propre taches.py, importé par son
  AppConfig.ready() :

      from bibliotheque.taches import gestionnaire

      @gestionnaire("analyser_import")
      def analyser_import(tache):
          ...
          return {"pages": 12}      # rangé dans tache.resultat

- Le worker (exploitation) retrouve la fonction par gestionnaire_de(tache.type).
- Un gestionnaire peut rendre la main avant d'avoir fini, avec {"a_suivre": True, ...} : la même tâche se remet en
  attente, et le retrouve dans tache.resultat (miniatures : un long travail de fond, par petits lots).
- pretes() : les tâches que le worker peut prendre maintenant.
- planifier_rangement(raison) planifie « renommer_fichiers » s'il n'y en a pas déjà une en attente.
- Facultatif : @apres_plantage("analyser_import") déclare fonction(tache, definitif), appelée quand une
  tâche de ce type a fait tomber le worker (processus tué : mémoire dépassée, plantage de PDFium...).
  Le gestionnaire n'a alors pas pu noter l'échec lui-même (son « except » n'a jamais tourné) : cette
  fonction met à jour ce qu'il aurait mis à jour (par exemple l'import « en erreur »). « definitif » est
  vrai quand la tâche ne sera plus réessayée (§10.1).
- point_de_controle() : une tâche longue l'appelle souvent (chaque page analysée, chaque fichier d'un
  import de dossier ou de la vérification, chaque partie d'une validation). Pendant une tâche du
  worker, il y regarde le dossier « À importer » si 10 s sont passées (CO-01 : un fichier déposé
  apparaît en moins de 30 s même pendant une longue analyse). Dans le même fil d'exécution, jamais
  dans une transaction ; sans effet ailleurs (app web, commandes, tests). Une erreur du rappel est
  journalisée et n'interrompt jamais la tâche.
"""
import logging
import threading
from contextlib import contextmanager

from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)

# Types de tâches prévus par l'architecture (§10.1), y compris ceux dont le gestionnaire n'est
# pas encore écrit : on peut déjà les planifier.
TYPES_PREVUS = (
    "recevoir_arrivee",
    "analyser_import",
    "valider_import",
    "importer_dossier",
    "couper_pages_doubles",
    "miniatures",
    "renommer_fichiers",
    "exporter_annote",
    "livret_setlist",
    "feuille_setlist",
    "sauvegarde",
    "verification",
    "nettoyage",
)

PRIORITE_NORMALE = 5

# type -> fonction(tache) ; rempli par le décorateur @gestionnaire au démarrage.
_gestionnaires = {}
# type -> fonction(tache, definitif) ; rempli par le décorateur @apres_plantage.
_apres_plantage = {}
# (fonction, identifiant du fil) enregistré par le worker le temps d'une tâche, ou None.
_point_de_controle = None


class TacheInconnue(KeyError):
    """Aucun gestionnaire n'est enregistré pour ce type de tâche."""


def gestionnaire(type_tache):
    """Décorateur : enregistre la fonction qui exécute les tâches de ce type."""

    def enregistrer(fonction):
        deja = _gestionnaires.get(type_tache)
        if deja is not None and deja is not fonction:
            raise ValueError(
                f"Deux gestionnaires pour la tâche « {type_tache} » : {deja.__module__}.{deja.__name__} "
                f"et {fonction.__module__}.{fonction.__name__}."
            )
        _gestionnaires[type_tache] = fonction
        return fonction

    return enregistrer


def gestionnaire_de(type_tache):
    """La fonction qui exécute ce type de tâche (TacheInconnue s'il n'y en a pas)."""
    try:
        return _gestionnaires[type_tache]
    except KeyError:
        raise TacheInconnue(f"Aucun gestionnaire pour la tâche « {type_tache} ».") from None


def gestionnaires():
    """Copie du registre (type -> fonction)."""
    return dict(_gestionnaires)


def apres_plantage(type_tache):
    """Décorateur : enregistre la fonction(tache, definitif) appelée quand ce type de tâche a fait tomber le worker."""

    def enregistrer(fonction):
        deja = _apres_plantage.get(type_tache)
        if deja is not None and deja is not fonction:
            raise ValueError(f"Deux fonctions « après plantage » pour la tâche « {type_tache} ».")
        _apres_plantage[type_tache] = fonction
        return fonction

    return enregistrer


def apres_plantage_de(type_tache):
    """La fonction « après plantage » de ce type de tâche, ou None."""
    return _apres_plantage.get(type_tache)


def planifier(type, parametres=None, priorite=PRIORITE_NORMALE):  # noqa: A002 - nom imposé (§9)
    """Ajoute une tâche à la file du worker et la renvoie."""
    from .models import Tache

    if type not in TYPES_PREVUS and type not in _gestionnaires:
        raise ValueError(
            f"Type de tâche inconnu : « {type} ». Ajoutez-le à TYPES_PREVUS ou déclarez son gestionnaire."
        )
    return Tache.objects.create(
        type=type,
        parametres=parametres or {},
        priorite=priorite,
        etat=Tache.Etat.ATTENTE,
        cree_le=timezone.now(),
    )


def pretes(maintenant=None):
    """Les tâches en attente dont l'heure de nouvel essai est passée."""
    from .models import Tache

    return Tache.objects.filter(etat=Tache.Etat.ATTENTE).filter(
        Q(pas_avant__isnull=True) | Q(pas_avant__lte=maintenant or timezone.now())
    )


def planifier_rangement(raison):
    """
    Les dossiers et noms de Bibliothèque/ suivent titres, compositeurs et libellés (§3.1) : le worker
    (seul à écrire dans la bibliothèque) remet les fichiers à leur place par la tâche
    « renommer_fichiers ». Une seule tâche en attente suffit : elle range tout ce qui n'est pas à sa
    place, et 30 corrections de Claude ne font pas 30 passages sur toute la bibliothèque. Une tâche déjà
    EN COURS ne compte pas : elle a pu passer ce fichier avant la correction. Appelée par la page web,
    par le connecteur Claude, par la validation d'un import (nouvelle version, compositeur complété, ordre), par
    la corbeille vidée (ancienne version redevenue courante) ; peut l'être dans une transaction. Renvoie la tâche créée, ou None si une attendait déjà.
    """
    from .models import Tache

    if Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE).exists():
        return None
    return planifier("renommer_fichiers", {"raison": raison})


@contextmanager
def points_de_controle(rappel):
    """
    Le temps du bloc, point_de_controle() appelle « rappel() » (sans argument), seulement depuis le fil
    d'exécution qui a ouvert le bloc. Utilisé par le worker autour de chaque tâche.
    """
    global _point_de_controle
    precedent = _point_de_controle
    _point_de_controle = (rappel, threading.get_ident())
    try:
        yield
    finally:
        _point_de_controle = precedent


def point_de_controle():
    """
    À appeler souvent pendant un long travail (voir l'en-tête). Ne lève jamais d'exception et ne fait
    rien hors d'une tâche du worker, ni depuis un autre fil d'exécution (PDFium n'y est pas sûr).
    Renvoie True si l'arrêt du worker est demandé : un travail qui sait reprendre plus tard s'arrête là.
    """
    enregistre = _point_de_controle
    if enregistre is None:
        return False
    rappel, fil = enregistre
    if fil != threading.get_ident():
        return False
    try:
        return bool(rappel())
    except Exception:  # noqa: BLE001 - le point de contrôle ne fait jamais échouer la tâche hôte
        logger.exception("Point de contrôle : erreur (la tâche continue)")
        return False
