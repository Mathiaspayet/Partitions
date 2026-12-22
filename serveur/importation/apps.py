"""Application « importation » : réception, analyse et validation des imports."""
from django.apps import AppConfig


class ImportationConfig(AppConfig):
    name = "importation"
    verbose_name = "Import"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
