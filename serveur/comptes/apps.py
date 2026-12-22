"""Application « comptes » : connexion, comptes, verrouillage."""
from django.apps import AppConfig


class ComptesConfig(AppConfig):
    name = "comptes"
    verbose_name = "Comptes"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
