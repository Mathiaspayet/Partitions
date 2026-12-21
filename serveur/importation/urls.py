"""
Pages de l'import (préfixe import/, architecture §8.1).

Noms réservés déclarés dès le socle vers la page provisoire ; le module importation les
remplace par ses vues (et ajoute groupe/, groupe/<uuid>/terminer, etc.).
"""
from django.urls import path

from web.vues_socle import bientot

app_name = "importation"

urlpatterns = [
    path("", bientot, name="liste"),
    path("deposer/", bientot, name="deposer"),
    path("explorer/", bientot, name="explorer"),
    path("<uuid:uuid>/", bientot, name="verifier"),
]
