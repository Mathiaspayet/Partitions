"""Pages des comptes : connexion, premier compte, page Comptes, mots de passe (architecture §8.2)."""
import logging

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from bibliotheque.models import Profil

from . import creation_compte, reseau, verrouillage
from .forms import (
    NOMBRE_MAX_COMPTES,
    FormulaireChangerMotDePasse,
    FormulaireConnexion,
    FormulaireMotDePasseProvisoire,
    FormulaireNouveauMotDePasse,
    FormulairePremierCompte,
    FormulaireSecondCompte,
)
from .models import EtatCompte
from .services import changer_compte

logger = logging.getLogger(__name__)

# Adresses qui répondent toujours en JSON (jamais de page ni de redirection, §8.2).
PREFIXES_JSON = ("/lecteur/api/", "/fichiers/", "/api/")


def formulaire_refuse(request, reason=""):
    """Formulaire refusé par le contrôle de sécurité de Django (CSRF)."""
    logger.warning("Formulaire refusé (CSRF) : %s", reason)
    if request.path.startswith(PREFIXES_JSON):
        return JsonResponse(
            {
                "erreur": "csrf_invalide",
                "message": "La page a expiré : rechargez-la, puis recommencez.",
            },
            status=403,
        )
    return render(request, "comptes/formulaire_refuse.html", {"raison": reason, "sans_navigation": True}, status=403)


def _modifier_profil(utilisateur, nom_affiche=None, couleur=None):
    profil = Profil.objects.get(utilisateur=utilisateur)
    champs = []
    if nom_affiche:
        profil.nom_affiche = nom_affiche
        champs.append("nom_affiche")
    if couleur:
        profil.couleur = couleur
        champs.append("couleur")
    if champs:
        profil.save(update_fields=champs)
    return profil


class Connexion(LoginView):
    template_name = "comptes/connexion.html"
    authentication_form = FormulaireConnexion
    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        if not get_user_model().objects.exists():
            return redirect("comptes:premiere_connexion")
        return super().dispatch(request, *args, **kwargs)


@never_cache
def deconnexion(request):
    """Déconnexion par un formulaire (POST) ; un simple lien (GET) affiche une confirmation."""
    if request.method == "POST":
        logout(request)
        messages.success(request, "Vous êtes déconnecté. À bientôt !")
        return redirect("comptes:connexion")
    if not request.user.is_authenticated:
        return redirect("comptes:connexion")
    return render(request, "comptes/deconnexion.html")


@never_cache
def premiere_connexion(request):
    """
    Création du premier compte, tant qu'aucun n'existe.
    Depuis l'extérieur, il faut en plus le code écrit dans le journal de l'appli.
    """
    if get_user_model().objects.exists():
        return redirect("comptes:connexion")
    code_requis = not reseau.est_reseau_local(request)
    if code_requis:
        logger.warning(
            "Code pour créer le compte depuis l'extérieur : %s (page ouverte depuis l'adresse %s)",
            creation_compte.code(),
            reseau.adresse_ip(request),
        )
    formulaire = FormulairePremierCompte(request.POST or None, code_requis=code_requis)
    if request.method == "POST" and formulaire.is_valid():
        with transaction.atomic():
            utilisateur = formulaire.save()
            _modifier_profil(utilisateur, nom_affiche=formulaire.cleaned_data.get("nom_affiche"))
            changer_compte(utilisateur, par=None, administrateur=True)  # le premier compte gère les autres
        login(request, utilisateur, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Votre compte est créé. Bienvenue dans Partitions !")
        return redirect("web:accueil")
    return render(
        request,
        "comptes/premiere_connexion.html",
        {"form": formulaire, "code_requis": code_requis, "sans_navigation": True},
    )


@login_required
def comptes(request):
    """Les deux comptes : ajout du second, réinitialisation du mot de passe de l'autre."""
    modele = get_user_model()
    utilisateurs = list(modele.objects.order_by("date_joined", "id").select_related("profil"))
    peut_ajouter = len(utilisateurs) < NOMBRE_MAX_COMPTES
    formulaire = FormulaireSecondCompte(request.POST or None) if peut_ajouter else None
    if request.method == "POST":
        if formulaire is None:
            messages.error(request, "Partitions accepte deux comptes au plus : les deux existent déjà.")
            return redirect("comptes:comptes")
        if formulaire.is_valid():
            donnees = formulaire.cleaned_data
            with transaction.atomic():
                nouveau = modele.objects.create_user(donnees["identifiant"], password=donnees["mot_de_passe"])
                _modifier_profil(nouveau, nom_affiche=donnees.get("nom_affiche"), couleur=donnees["couleur"])
                etat = EtatCompte.de(nouveau)
                etat.mot_de_passe_a_changer = True
                etat.save()
            messages.success(
                request,
                f"Le compte « {nouveau.get_username()} » est créé. Donnez-lui son mot de passe provisoire : "
                "il en choisira un autre à sa première connexion.",
            )
            return redirect("comptes:comptes")
    return render(
        request,
        "comptes/comptes.html",
        {
            "utilisateurs": utilisateurs,
            "formulaire": formulaire,
            "formulaire_reinitialiser": FormulaireMotDePasseProvisoire(),
            "nombre_max": NOMBRE_MAX_COMPTES,
            "sujet_aide": "demarrer",
        },
    )


@login_required
@require_POST
def reinitialiser(request, pk):
    """Mot de passe oublié : l'autre compte lui donne un mot de passe provisoire."""
    autre = get_object_or_404(get_user_model(), pk=pk)
    if autre == request.user:
        messages.error(request, "Pour votre propre compte, utilisez « Changer mon mot de passe ».")
        return redirect("comptes:comptes")
    formulaire = FormulaireMotDePasseProvisoire(request.POST, utilisateur=autre)
    if not formulaire.is_valid():
        for erreur in formulaire.errors.get("mot_de_passe", []):
            messages.error(request, f"Mot de passe refusé : {erreur}")
        return redirect("comptes:comptes")
    with transaction.atomic():
        autre.set_password(formulaire.cleaned_data["mot_de_passe"])
        autre.save(update_fields=["password"])
        etat = EtatCompte.de(autre)
        etat.mot_de_passe_a_changer = True
        etat.save()
        verrouillage.effacer(autre.get_username())
    messages.success(
        request,
        f"Le mot de passe de « {autre.get_username()} » est réinitialisé. Donnez-lui le mot de passe provisoire : "
        "il en choisira un autre à sa prochaine connexion.",
    )
    return redirect("comptes:comptes")


@login_required
@never_cache
def changer_mot_de_passe(request):
    """Choisir son mot de passe : obligatoire après un mot de passe provisoire, possible à tout moment."""
    etat = EtatCompte.de(request.user)
    oblige = etat.mot_de_passe_a_changer
    classe = FormulaireNouveauMotDePasse if oblige else FormulaireChangerMotDePasse
    formulaire = classe(request.user, request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        with transaction.atomic():
            formulaire.save()
            etat.mot_de_passe_a_changer = False
            etat.save()
        update_session_auth_hash(request, formulaire.user)
        messages.success(request, "Votre mot de passe est enregistré.")
        return redirect("web:accueil")
    return render(
        request,
        "comptes/changer_mot_de_passe.html",
        {"form": formulaire, "oblige": oblige, "sans_navigation": oblige},
    )
