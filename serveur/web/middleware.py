"""
Un refus de droit (bibliotheque.droits.ActionInterdite) se traduit ici, et seulement ici : aucune vue n'a à
l'attraper (architecture §4.7).

- page ouverte (GET) ou page réservée à l'administrateur : une page « Accès refusé » (403) qui dit pourquoi ;
- formulaire envoyé : retour à la page d'où il vient, avec le message ;
- htmx et API du site : 403 en JSON, {"message": ...}, que partitions.js affiche en haut de la page.
"""
from urllib.parse import urlsplit

from django.contrib import messages
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from bibliotheque.droits import AccesReserve, ActionInterdite

PREFIXES_JSON = ("/api/", "/lecteur/api/", "/fichiers/")


def _veut_du_json(request):
    return (
        request.path.startswith(PREFIXES_JSON)
        or bool(request.headers.get("HX-Request"))
        or "application/json" in request.headers.get("Accept", "")
        or request.content_type == "application/json"
    )


def _page_d_origine(request):
    """La page du site qui portait le formulaire, ou l'accueil."""
    origine = request.headers.get("Referer", "")
    if origine and url_has_allowed_host_and_scheme(origine, {request.get_host()}, require_https=request.is_secure()):
        morceaux = urlsplit(origine)
        return morceaux.path + (f"?{morceaux.query}" if morceaux.query else "")
    return reverse("web:accueil")


class RefusMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, ActionInterdite):
            return None
        if _veut_du_json(request):
            return JsonResponse({"message": str(exception)}, status=403)
        if request.method in ("GET", "HEAD") or isinstance(exception, AccesReserve):
            return render(request, "403.html", {"motif": str(exception)}, status=403)
        messages.error(request, str(exception))
        return HttpResponseRedirect(_page_d_origine(request))
