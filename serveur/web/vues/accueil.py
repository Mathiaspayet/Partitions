"""Tableau de bord (web:accueil) : alertes, prochaines setlists, tablettes, derniers ajouts."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_safe

from .. import tableau


@login_required
@require_safe
def accueil(request):
    contexte = tableau.donnees_accueil(request.user)
    contexte["sujet_aide"] = "demarrer"
    return render(request, "web/accueil.html", contexte)
