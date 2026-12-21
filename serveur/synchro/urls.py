"""
Pages « Tablettes » (préfixe tablettes/, architecture §8.1).

Noms réservés : tablettes, ajouter_tablette, revoquer (uuid), installer_appli. Ajoutés par le module :
etat_code (suivi de l'appairage, htmx), renommer (uuid, POST), telecharger_appli (l'APK, session).
L'API des tablettes est dans urls_api.py (préfixe api/v1/).
"""
from django.urls import path

from . import views

app_name = "synchro"

urlpatterns = [
    path("", views.tablettes, name="tablettes"),
    path("ajouter/", views.ajouter_tablette, name="ajouter_tablette"),
    path("ajouter/etat/", views.etat_code, name="etat_code"),
    path("installer/", views.installer_appli, name="installer_appli"),
    path("installer/partitions.apk", views.telecharger_appli, name="telecharger_appli"),
    path("<uuid:uuid>/revoquer/", views.revoquer, name="revoquer"),
    path("<uuid:uuid>/renommer/", views.renommer, name="renommer"),
]
