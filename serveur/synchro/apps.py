"""Application « synchro » : appareils, appairage et API v1 des tablettes."""
from django.apps import AppConfig


class SynchroConfig(AppConfig):
    name = "synchro"
    verbose_name = "Tablettes"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
