"""Petits outils partagés par les vues des pages web."""
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect

from bibliotheque.models import Profil

from ..ecritures import EcritureRefusee, nom_compte  # noqa: F401 - réexportés pour les vues


def est_htmx(request):
    return request.headers.get("HX-Request") == "true"


def compte_du_profil(uuid_profil):
    """Le compte dont le Profil a cet uuid (adresses /livret/<uuid utilisateur>/), sinon 404."""
    profil = get_object_or_404(Profil.objets_actifs.select_related("utilisateur"), uuid=uuid_profil)
    return profil.utilisateur


def comptes():
    return list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))


def retour(request, adresse, message=None, niveau=messages.SUCCESS):
    """Redirige après un POST (avec un message affiché en haut de la page suivante)."""
    if message:
        messages.add_message(request, niveau, message)
    return redirect(adresse)


def erreur(request, adresse, message):
    return retour(request, adresse, message, messages.ERROR)


def objet_ou_404(modele_ou_queryset, valeur, **filtres):
    """L'objet dont l'uuid vaut « valeur » (texte reçu d'un formulaire), sinon 404 (même si l'uuid est illisible)."""
    try:
        identifiant = uuid.UUID(str(valeur))
    except (TypeError, ValueError, AttributeError):
        raise Http404("Cet élément n'existe pas (ou plus).") from None
    return get_object_or_404(modele_ou_queryset, uuid=identifiant, **filtres)
