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
"""
from django.utils import timezone

# Types de tâches prévus par l'architecture (§10.1), y compris ceux dont le gestionnaire n'est
# pas encore écrit : on peut déjà les planifier.
TYPES_PREVUS = (
    "recevoir_arrivee",
    "analyser_import",
    "valider_import",
    "importer_dossier",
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
