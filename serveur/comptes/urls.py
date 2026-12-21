"""Pages des comptes (préfixe comptes/, architecture §8.1 et §8.2)."""
from django.urls import path

from . import views

app_name = "comptes"

urlpatterns = [
    path("", views.comptes, name="comptes"),
    path("connexion/", views.Connexion.as_view(), name="connexion"),
    path("deconnexion/", views.deconnexion, name="deconnexion"),
    path("premiere-connexion/", views.premiere_connexion, name="premiere_connexion"),
    path("mot-de-passe/", views.changer_mot_de_passe, name="changer_mot_de_passe"),
    path("<int:pk>/reinitialiser/", views.reinitialiser, name="reinitialiser"),
]
