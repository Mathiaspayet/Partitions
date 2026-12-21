"""
Pages de l'import (préfixe import/, architecture §8.1 et §8.2).

Noms réservés : liste, deposer, explorer, verifier (uuid). Les autres adresses servent le
JavaScript des pages (dépôt fichier par fichier, groupe de photos, vérification).
"""
from django.urls import path

from . import views

app_name = "importation"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("sections/", views.sections, name="sections"),
    path("deposer/", views.deposer, name="deposer"),
    path("groupe/", views.groupe, name="groupe"),
    path("groupe/<uuid:uuid>/terminer", views.groupe_terminer, name="groupe_terminer"),
    path("etats/", views.etats, name="etats"),
    path("explorer/", views.explorer, name="explorer"),
    path("valider-sures/", views.valider_sures, name="valider_sures"),
    path("chercher-oeuvres/", views.chercher_oeuvres, name="chercher_oeuvres"),
    path("oeuvres/<uuid:uuid>/parties", views.parties_oeuvre, name="parties_oeuvre"),
    path("<uuid:uuid>/", views.verifier, name="verifier"),
    path("<uuid:uuid>/pages/<int:page>.jpg", views.page, name="page"),
    path("<uuid:uuid>/pdf", views.pdf, name="pdf"),
    path("<uuid:uuid>/enregistrer", views.enregistrer, name="enregistrer"),
    path("<uuid:uuid>/valider", views.valider, name="valider"),
    path("<uuid:uuid>/ecarter", views.ecarter, name="ecarter"),
    path("<uuid:uuid>/reprendre", views.reprendre, name="reprendre"),
]
