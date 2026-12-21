"""Application « web » : pages web, gabarit de base, livrets et exports annotés."""
from django.apps import AppConfig


class WebConfig(AppConfig):
    name = "web"
    verbose_name = "Interface web"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import remplacements, taches  # noqa: F401

        # « Remplacer le PDF » : la demande avance quand l'import correspondant change d'état.
        remplacements.brancher()
