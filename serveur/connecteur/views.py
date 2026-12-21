"""
Page de réglages « Connexions de Claude » (connecteur:connexions) : les applis Claude autorisées à
utiliser le connecteur, l'adresse à donner à Claude, et le bouton pour retirer un accès.

Retirer un accès est une action humaine explicite : le jeton est effacé (Claude devra se reconnecter)
et l'enregistrement de l'appli aussi quand il ne sert plus à aucun jeton. Rien d'autre n'est touché.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from bibliotheque import historique

from . import oauth
from .models import JetonOAuth


def _nom_compte(utilisateur):
    profil = getattr(utilisateur, "profil", None)
    return (profil.nom_affiche if profil is not None else "") or utilisateur.get_username()


@login_required
def connexions(request):
    maintenant = timezone.now()
    lignes = []
    for jeton in JetonOAuth.objects.select_related("client", "utilisateur__profil").order_by("-cree_le", "-id"):
        lignes.append(
            {
                "jeton": jeton,
                "appli": jeton.client.nom or "Claude",
                "compte": _nom_compte(jeton.utilisateur),
                "active": jeton.rafraichissement_expire_le > maintenant and jeton.utilisateur.is_active,
            }
        )
    adresse_publique = oauth.adresse_publique()
    return render(
        request,
        "connecteur/connexions.html",
        {
            "lignes": lignes,
            "adresse_mcp": f"{adresse_publique}/mcp" if adresse_publique else "",
            "adresse_essai": oauth.url_mcp(request) if not adresse_publique and oauth.connecteur_disponible() else "",
        },
    )


@login_required
@require_POST
def retirer(request, pk):
    jeton = get_object_or_404(JetonOAuth.objects.select_related("client", "utilisateur__profil"), pk=pk)
    client = jeton.client
    appli = client.nom or "Claude"
    with transaction.atomic():
        jeton.delete()
        if not client.jetons.exists():
            client.delete()  # ses codes (usage unique, expirés) partent avec lui
        historique.tracer(
            "retirer_claude",
            None,
            par=request.user,
            via="web",
            resume=f"Accès de Claude ({appli}, au nom de {_nom_compte(jeton.utilisateur)}) retiré.",
        )
    messages.success(
        request,
        f"L'accès de « {appli} » est retiré. Pour utiliser à nouveau Claude, reconnectez le connecteur depuis Claude.",
    )
    return redirect("connecteur:connexions")
