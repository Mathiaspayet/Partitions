"""
PDF et miniatures pour le lecteur web (préfixe fichiers/, architecture §8.4), espace « fichiers ».

- <sha256>.pdf : le PDF, même service Range que l'API des tablettes (bibliotheque/http.py) ;
- <sha256>/pages/<n>.jpg?largeur=L : miniature de la page n (0 = première), L ∈ {200, 400, 800, 1600}.
Session obligatoire : 401 JSON « session_expiree » sans session (jamais de redirection, §8.2).
"""
from django.urls import re_path

from . import views

app_name = "fichiers"

urlpatterns = [
    re_path(r"^(?P<sha256>[0-9a-fA-F]{64})\.pdf$", views.fichier_pdf, name="pdf"),
    re_path(r"^(?P<sha256>[0-9a-fA-F]{64})/pages/(?P<page>\d{1,6})\.jpg$", views.miniature_page, name="miniature"),
]
