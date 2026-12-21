"""
Mot de passe provisoire : tant que la personne n'a pas choisi le sien, toutes les pages la
renvoient vers « Choisir mon mot de passe » (sauf la déconnexion et les adresses techniques).
"""
from django.shortcuts import redirect
from django.urls import reverse

# Adresses jamais redirigées : API (jeton ou JSON), fichiers statiques, santé, connecteur.
PREFIXES_LIBRES = ("/api/", "/lecteur/api/", "/fichiers/", "/static/", "/sante/", "/mcp", "/oauth/", "/.well-known/")


class MotDePasseProvisoireMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        utilisateur = getattr(request, "user", None)
        if utilisateur is not None and utilisateur.is_authenticated and not request.path.startswith(PREFIXES_LIBRES):
            libres = (reverse("comptes:changer_mot_de_passe"), reverse("comptes:deconnexion"))
            if request.path not in libres and self._doit_changer(utilisateur):
                return redirect("comptes:changer_mot_de_passe")
        return self.get_response(request)

    @staticmethod
    def _doit_changer(utilisateur):
        from .models import EtatCompte

        return EtatCompte.objects.filter(utilisateur=utilisateur, mot_de_passe_a_changer=True).exists()
