"""Application « web » : pages web et gabarit de base."""
from django.apps import AppConfig


class WebConfig(AppConfig):
    name = "web"
    verbose_name = "Interface web"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
