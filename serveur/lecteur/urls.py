"""
Lecteur web (préfixe lecteur/, architecture §8.1 et §8.4), espace « lecteur ».

Pages : une partie, une setlist enchaînée. API JSON sous lecteur/api/ (session obligatoire, 401
JSON sans session, jamais de redirection). Ressources : dessins des symboles et police des
annotations (lus dans contrats/). Le service des PDF et des miniatures est dans urls_fichiers.py
(préfixe fichiers/).
"""
from django.urls import path

from . import views

app_name = "lecteur"

urlpatterns = [
    path("parties/<uuid:uuid>/", views.partie, name="partie"),
    path("setlists/<uuid:uuid>/", views.setlist, name="setlist"),
    path("api/annotations", views.api_annotations, name="api_annotations"),
    path("api/synchro", views.api_synchro, name="api_synchro"),
    path("ressources/symboles.json", views.symboles, name="symboles"),
    path("ressources/NotoSans-Regular.ttf", views.police, name="police"),
]
