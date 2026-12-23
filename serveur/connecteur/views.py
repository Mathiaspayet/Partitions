"""
Page de réglages « Connexions de Claude » (connecteur:connexions) : les applis Claude autorisées à
utiliser le connecteur, l'adresse à donner à Claude, et le bouton pour retirer un accès. Réservée à
l'administrateur, comme le connecteur (§4.7).

Retirer un accès est une action humaine explicite : le jeton est effacé (Claude devra se reconnecter)
et l'enregistrement de l'appli aussi quand il ne sert plus à aucun jeton. Rien d'autre n'est touché.

Les enregistrements anonymes qui n'ont jamais servi (/oauth/enregistrer/ est ouvert sur Internet,
borné par oauth._trop_d_enregistrements) ne sont jamais effacés d'office (§3.6) : la page les compte
et un bouton les efface, sur demande de la personne (§4.5).
"""
import datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from bibliotheque import droits, historique

from . import envois, oauth
from .models import ClientOAuth, Envoi, JetonOAuth

# Un enregistrement plus récent peut servir à une connexion en cours (code valable 10 minutes).
AGE_MIN_INUTILISE = datetime.timedelta(hours=1)


def _nom_compte(utilisateur):
    profil = getattr(utilisateur, "profil", None)
    return (profil.nom_affiche if profil is not None else "") or utilisateur.get_username()


@droits.administrateur_requis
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
            "nb_inutilises": _inutilises().count(),
            "envois": [
                {"envoi": envoi, "appli": envoi.jeton.client.nom or "Claude", "compte": _nom_compte(envoi.utilisateur)}
                for envoi in envois.ouverts()
            ],
        },
    )


def _inutilises():
    """Enregistrements sans aucun jeton, assez vieux pour qu'aucune connexion ne soit en cours."""
    return ClientOAuth.objects.filter(jetons__isnull=True, cree_le__lt=timezone.now() - AGE_MIN_INUTILISE)


@droits.administrateur_requis
@require_POST
def effacer_inutilises(request):
    with transaction.atomic():
        nombre = ClientOAuth.objects.filter(pk__in=list(_inutilises().values_list("pk", flat=True))).delete()[1].get(
            ClientOAuth._meta.label, 0
        )
        texte = f"{nombre} enregistrements inutilisés effacés" if nombre > 1 else "1 enregistrement inutilisé effacé"
        if nombre:
            historique.tracer(
                "effacer_enregistrements_claude",
                None,
                par=request.user,
                via="web",
                resume=f"Connexions de Claude : {texte} (jamais autorisés).",
            )
    if nombre:
        messages.success(request, f"{texte}. Les applis Claude autorisées restent connectées.")
    else:
        messages.info(request, "Aucun enregistrement inutilisé à effacer.")
    return redirect("connecteur:connexions")


@droits.administrateur_requis
@require_POST
def fermer_envoi(request, pk):
    """Ferme une adresse d'envoi ouverte par Claude (connecteur/envois.py) : plus aucun fichier n'y entre."""
    envois.fermer(get_object_or_404(Envoi, pk=pk), par=request.user)
    messages.success(
        request, "L'adresse d'envoi est fermée : Claude ne peut plus y déposer de fichier. Ceux déjà reçus restent dans Import."
    )
    return redirect("connecteur:connexions")


@droits.administrateur_requis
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
