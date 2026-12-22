"""Tableau de bord (web:accueil) : « Pour bien démarrer », alertes, prochaines setlists."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from bibliotheque import historique
from bibliotheque.models import Reglage

from .. import tableau
from .outils import retour


@login_required
@require_http_methods(["GET", "POST"])
def accueil(request):
    if request.method == "POST" and request.POST.get("action") == "hyper_backup":
        Reglage.ecrire(tableau.REGLAGE_HYPER_BACKUP, True)
        historique.tracer(
            "reglage", None, par=request.user, via="web", resume="Étape « Ajouter le dossier à Hyper Backup » marquée comme faite."
        )
        return retour(request, reverse("web:accueil"), "C'est noté : l'étape Hyper Backup est faite.")
    contexte = tableau.donnees_accueil(request.user)
    contexte["sujet_aide"] = "demarrer"
    return render(request, "web/accueil.html", contexte)
