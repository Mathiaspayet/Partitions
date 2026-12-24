"""Application « bibliotheque » : modèles partagés, révisions, fichiers du NAS, historique, tâches."""
from django.apps import AppConfig


class BibliothequeConfig(AppConfig):
    name = "bibliotheque"
    verbose_name = "Bibliothèque"

    def ready(self):
        # Chaque application déclare ses gestionnaires de tâches dans son taches.py
        # (décorateur bibliotheque.taches.gestionnaire) : on l'importe ici pour les enregistrer.
        from . import taches  # noqa: F401
        from . import signaux  # noqa: F401  (crée le Profil de chaque nouveau compte)
        from . import corbeille  # noqa: F401  (gestionnaire de la tâche « vider_corbeille », §4.0.5)
        from . import miniatures  # noqa: F401  (gestionnaire de la tâche « miniatures », §10.1)
