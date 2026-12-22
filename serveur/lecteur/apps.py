"""Application « lecteur » : lecteur web et service des PDF."""
from django.apps import AppConfig


class LecteurConfig(AppConfig):
    name = "lecteur"
    verbose_name = "Lecteur web"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
