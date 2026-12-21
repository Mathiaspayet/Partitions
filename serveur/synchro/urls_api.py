"""
API v1 des tablettes (préfixe api/v1/, architecture §6.1), espace de noms « api ».

Adresses sans « / » final, comme dans l'architecture. Une adresse inconnue sous api/v1/ répond en JSON
(404), jamais par une page HTML.
"""
from django.urls import path, re_path

from . import vues_api

app_name = "api"

SHA256 = r"(?P<sha256>[0-9a-f]{64})"

urlpatterns = [
    path("appairage", vues_api.appairage, name="appairage"),
    path("identite", vues_api.identite, name="identite"),
    path("moi", vues_api.moi, name="moi"),
    path("synchro", vues_api.synchro, name="synchro"),
    re_path(rf"^fichiers/{SHA256}$", vues_api.fichier, name="fichier"),
    re_path(rf"^fichiers/{SHA256}/pages/(?P<page>[0-9]{{1,5}})\.jpg$", vues_api.miniature, name="miniature"),
    path("imports", vues_api.imports_, name="imports"),
    path("application", vues_api.application, name="application"),
    path("application/partitions.apk", vues_api.application_apk, name="application_apk"),
    path("journal", vues_api.journal_, name="journal"),
    re_path(r"^(?P<chemin>.*)$", vues_api.introuvable, name="introuvable"),
]
