"""
Lecteur web (préfixe lecteur/, architecture §8.1 et §8.4).

Noms réservés déclarés dès le socle vers la page provisoire ; le module lecteur les remplace
et ajoute son API JSON sous lecteur/api/ (session obligatoire, 401 JSON sans session).
Le service des PDF et des miniatures est dans urls_fichiers.py (préfixe fichiers/).
"""
from django.urls import path

from web.vues_socle import bientot

app_name = "lecteur"

urlpatterns = [
    path("parties/<uuid:uuid>/", bientot, name="partie"),
    path("setlists/<uuid:uuid>/", bientot, name="setlist"),
]
