"""
Accueil (web:accueil) : le tableau de bord de l'administrateur (alertes, prochaines setlists, tablettes, derniers
ajouts), ou l'accueil court du mode jeu (§8.2) : ses setlists à venir et ses formations.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_safe

from .. import mode, tableau


@login_required
@require_safe
def accueil(request):
    if mode.est_en_mode_jeu(request):
        contexte = tableau.donnees_accueil_jeu(request.user)
        return render(request, "web/accueil_jeu.html", contexte | {"sujet_aide": "ipad"})
    contexte = tableau.donnees_accueil(request.user)
    contexte["sujet_aide"] = "demarrer"
    return render(request, "web/accueil.html", contexte)
