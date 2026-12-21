"""
Connecteur Claude (préfixes mcp, oauth/ et .well-known/, architecture §8.1 et §14).

Branché à la racine : chaque route écrit son préfixe. Noms réservés déclarés dès le socle vers
la page provisoire ; le module connecteur les remplace et ajoute mcp, .well-known/… et oauth/….
"""
from django.urls import path

from web.vues_socle import bientot

app_name = "connecteur"

urlpatterns = [
    path("oauth/connexions/", bientot, name="connexions"),
]
