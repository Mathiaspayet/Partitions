"""
Pages « Tablettes » (préfixe tablettes/, architecture §8.1).

Noms réservés déclarés dès le socle vers la page provisoire ; le module synchro les remplace.
L'API des tablettes est dans urls_api.py (préfixe api/v1/).
"""
from django.urls import path

from web.vues_socle import bientot

app_name = "synchro"

urlpatterns = [
    path("", bientot, name="tablettes"),
    path("ajouter/", bientot, name="ajouter_tablette"),
    path("installer/", bientot, name="installer_appli"),
    path("<uuid:uuid>/revoquer/", bientot, name="revoquer"),
]
