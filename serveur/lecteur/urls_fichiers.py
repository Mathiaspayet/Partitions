"""
PDF et miniatures pour le lecteur web (préfixe fichiers/, architecture §8.4), espace « fichiers ».

- <sha256>.pdf : le PDF, même service Range que l'API des tablettes (synchro/fichiers.py) ;
- <sha256>/pages/<n>.jpg?largeur=L : miniature de la page n (0 = première), L ∈ {200, 400, 800, 1600},
  ou ?cadre=titre[&rotation=90][&zone=0-510] : le haut de cette page, cadré sur son titre ;
- imports/<uuid>.pdf : le PDF d'une partition reçue sur une tablette, pas encore rangée (setlist).
Session obligatoire : 401 JSON « session_expiree » sans session (jamais de redirection, §8.2).
"""
from django.urls import path, re_path

from . import views

app_name = "fichiers"

urlpatterns = [
    re_path(r"^(?P<sha256>[0-9a-fA-F]{64})\.pdf$", views.fichier_pdf, name="pdf"),
    re_path(r"^(?P<sha256>[0-9a-fA-F]{64})/pages/(?P<page>\d{1,6})\.jpg$", views.miniature_page, name="miniature"),
    path("imports/<uuid:uuid>.pdf", views.import_pdf, name="import_pdf"),
]
