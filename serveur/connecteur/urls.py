"""
Adresses du connecteur Claude (architecture §8.1, §14), branchées à la racine du site :

    mcp                                        le serveur MCP (jeton OAuth seulement)
    .well-known/oauth-protected-resource[/mcp] découverte (RFC 9728)
    .well-known/oauth-authorization-server     découverte (RFC 8414)
    oauth/enregistrer/, oauth/autoriser/, oauth/jeton/   étapes de la connexion OAuth 2.1
    oauth/connexions/                          page de réglages « Connexions de Claude »
    oauth/connexions/effacer-inutilises/       effacer les enregistrements qui n'ont jamais servi
    oauth/connexions/envois/<id>/fermer/       fermer une adresse d'envoi ouverte
    oauth/envois/                              dépôt d'un fichier par Claude (secret temporaire, envois.py)
"""
from django.urls import path

from . import envois, mcp, oauth, views

app_name = "connecteur"

urlpatterns = [
    path("mcp", mcp.point_mcp, name="mcp"),
    path("mcp/", mcp.point_mcp),
    path(".well-known/oauth-protected-resource", oauth.metadonnees_ressource),
    path(".well-known/oauth-protected-resource/mcp", oauth.metadonnees_ressource, name="ressource"),
    path(".well-known/oauth-authorization-server", oauth.metadonnees_serveur, name="serveur"),
    path("oauth/enregistrer/", oauth.enregistrer, name="enregistrer"),
    path("oauth/autoriser/", oauth.autoriser, name="autoriser"),
    path("oauth/jeton/", oauth.jeton, name="jeton"),
    path("oauth/connexions/", views.connexions, name="connexions"),
    path("oauth/connexions/<int:pk>/retirer/", views.retirer, name="retirer"),
    path("oauth/connexions/effacer-inutilises/", views.effacer_inutilises, name="effacer_inutilises"),
    path("oauth/connexions/envois/<int:pk>/fermer/", views.fermer_envoi, name="fermer_envoi"),
    path("oauth/envois/", envois.recevoir, name="envois"),
]
