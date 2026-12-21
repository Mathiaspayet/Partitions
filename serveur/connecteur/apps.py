"""Application « connecteur » : OAuth 2.1 et serveur MCP."""
from django.apps import AppConfig


class ConnecteurConfig(AppConfig):
    name = "connecteur"
    verbose_name = "Connecteur Claude"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
