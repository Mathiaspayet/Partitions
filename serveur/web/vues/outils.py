"""Petits outils partagés par les vues des pages web."""
import time
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from bibliotheque import droits
from bibliotheque.models import Profil

from ..ecritures import EcritureRefusee, nom_compte  # noqa: F401 - réexportés pour les vues


def est_htmx(request):
    """Un morceau de page suffit. Pas pour un « Retour » que htmx n'a plus en mémoire : il redemande la page entière."""
    return request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"


def maintenant_lu():
    """L'heure (en microsecondes) à prendre JUSTE AVANT de lire ce qu'un fragment htmx affiche : voir fragment()."""
    return time.time_ns() // 1000


def fragment(request, gabarit, contexte, *, lu_a):
    """
    Le contenu d'une zone (hx-target) qui, elle, reste dans la page. Deux touchers rapprochés :
    - HX-Reswap, et non hx-swap dans la page : quand la seconde réponse arrive, la première a déjà retiré le bouton
      touché ; htmx ne trouverait plus la consigne et remplacerait la zone elle-même ;
    - l'heure de lecture : si les réponses arrivent dans le désordre, morceaux.js garde la plus récente.
    """
    reponse = render(request, gabarit, contexte)
    reponse["HX-Reswap"] = "innerHTML"
    reponse["Partitions-Lu-A"] = str(lu_a)
    return reponse


def compte_du_profil(uuid_profil, *, pour):
    """Le compte dont le Profil a cet uuid (adresses /livret/<uuid utilisateur>/), si « pour » le voit, sinon 404."""
    profil = get_object_or_404(Profil.objets_actifs.select_related("utilisateur"), uuid=uuid_profil)
    if not droits.comptes_visibles(pour).filter(pk=profil.utilisateur_id).exists():
        raise Http404("Ce compte n'existe pas (ou plus).")
    return profil.utilisateur


def visibles(request, modele):
    """Ce que la personne connectée voit de ce modèle, hors corbeille : le point de départ de toutes les pages (§4.7)."""
    return droits.visibles(request.user, modele).filter(supprime=False)


def comptes(pour=None):
    """Tous les comptes actifs, ou ceux que « pour » voit : son cercle, ou tous pour un administrateur."""
    actifs = droits.comptes_visibles(pour) if pour is not None else get_user_model().objects.filter(is_active=True)
    return list(actifs.select_related("profil").order_by("pk"))


def retour(request, adresse, message=None, niveau=messages.SUCCESS):
    """Redirige après un POST (avec un message affiché en haut de la page suivante)."""
    if message:
        messages.add_message(request, niveau, message)
    return redirect(adresse)


def erreur(request, adresse, message):
    return retour(request, adresse, message, messages.ERROR)


def retour_fiche(request, adresse, formulaire, champs, *, enregistree):
    """
    Après l'enregistrement d'une fiche (fonction partagée bibliotheque.fiches) : « enregistree »
    (« Fiche enregistrée. »), « Rien n'a changé. », ou, si un champ changé ici l'avait aussi été
    ailleurs pendant que la page était ouverte, ce qui s'est passé et où retrouver l'ancienne valeur.
    """
    if not champs:
        return retour(request, adresse, "Rien n'a changé.")
    conflits = getattr(champs, "conflits", [])
    if not conflits:
        return retour(request, adresse, enregistree)
    noms = []
    for nom in conflits:
        champ = formulaire.fields.get(nom) or formulaire.fields.get(f"{nom}_texte")
        noms.append(f"« {champ.label if champ is not None else nom} »")
    if len(noms) == 1:
        quoi = f"{noms[0]} avait aussi été changé"
    else:
        quoi = f"{', '.join(noms[:-1])} et {noms[-1]} avaient aussi été changés"
    return retour(
        request,
        adresse,
        f"{enregistree} Pendant que la page était ouverte, {quoi} ailleurs (tablette, Claude ou une autre "
        "page) : c'est votre saisie qui est gardée ; l'ancienne valeur est notée dans l'Historique.",
        messages.WARNING,
    )


def objet_ou_404(modele_ou_queryset, valeur, **filtres):
    """L'objet dont l'uuid vaut « valeur » (texte reçu d'un formulaire), sinon 404 (même si l'uuid est illisible)."""
    try:
        identifiant = uuid.UUID(str(valeur))
    except (TypeError, ValueError, AttributeError):
        raise Http404("Cet élément n'existe pas (ou plus).") from None
    return get_object_or_404(modele_ou_queryset, uuid=identifiant, **filtres)
