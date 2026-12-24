"""Pages des comptes : connexion, premier compte, page Comptes, mots de passe (architecture §8.2)."""
import logging
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.http import HttpResponseBadRequest, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from bibliotheque import droits, historique
from bibliotheque.models import Ensemble, Profil, Reglage

from . import creation_compte, reseau, verrouillage
from .forms import (
    NOMBRE_MAX_COMPTES,
    TROP_DE_COMPTES,
    FormulaireChangerMotDePasse,
    FormulaireConnexion,
    FormulaireDroits,
    FormulaireMotDePasseProvisoire,
    FormulaireNouveauCompte,
    FormulaireNouveauMotDePasse,
    FormulairePremierCompte,
    comptes_actifs,
)
from .models import EtatCompte
from .services import ChangementRefuse, changer_avec_confirmation, changer_compte, nom_compte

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


def _cartes(request):
    """Ce que montre la carte de chaque compte (actifs d'abord)."""
    formations = list(Ensemble.objets_actifs.order_by("archive", "nom"))
    comptes = list(
        get_user_model().objects.select_related("profil", "etat_compte").order_by("-is_active", "date_joined", "id")
    )
    cartes = []
    for compte in comptes:
        etat = getattr(compte, "etat_compte", None) or EtatCompte.de(compte)
        ouvertes = set(etat.formations.filter(supprime=False).values_list("pk", flat=True))
        partage = set(etat.partage_avec.values_list("utilisateur_id", flat=True))
        autres = [autre for autre in comptes if autre.is_active and autre.pk != compte.pk]
        cartes.append(
            {
                "compte": compte,
                "etat": etat,
                "formations": [(ensemble, ensemble.pk in ouvertes) for ensemble in formations],
                "visibles": [ensemble for ensemble in formations if ensemble.pk in ouvertes],
                "autres": [(autre, autre.pk in partage) for autre in autres],
                "partage": [autre for autre in autres if autre.pk in partage],
                "vu_formations": ",".join(str(pk) for pk in sorted(ouvertes)),
                "vu_partage": ",".join(str(autre.pk) for autre in autres if autre.pk in partage),
                # Un identifiant de champ par carte : l'étiquette d'un formulaire ne mène jamais à celui d'un autre.
                "reinitialiser": FormulaireMotDePasseProvisoire(auto_id=f"id_compte_{compte.pk}_%s"),
            }
        )
    return cartes


@droits.administrateur_requis
def comptes(request):
    """Page Comptes de l'administrateur : ajouter, rôle, groupes visibles, partage, désactiver, réactiver."""
    formulaire = FormulaireNouveauCompte(par=request.user)
    complet = comptes_actifs().count() >= NOMBRE_MAX_COMPTES
    if request.method == "POST":
        action = request.POST.get("action", "ajouter")
        if action == "comptes_verifies":
            Reglage.ecrire(Reglage.COMPTES_A_VERIFIER, None)
            messages.success(request, "C'est noté : les comptes sont vérifiés.")
            return redirect("comptes:comptes")
        if action != "ajouter":
            return _changer(request, action)
        formulaire = FormulaireNouveauCompte(request.POST, par=request.user)
        if formulaire.is_valid():
            return _ajouter(request, formulaire.cleaned_data)
        # Le formulaire est au bas d'une longue page : le message le dit, et l'erreur est amenée à l'écran (partitions.js).
        messages.error(
            request,
            f"Le compte n'est pas créé. {TROP_DE_COMPTES}" if complet
            else "Le compte n'est pas créé : corrigez ce qui est en rouge, puis recommencez.",
        )
    return render(
        request,
        "comptes/comptes.html",
        {
            "cartes": _cartes(request),
            "restauree_le": parse_date(Reglage.lire(Reglage.COMPTES_A_VERIFIER) or ""),
            "formulaire": formulaire,
            "complet": complet,
            "trop_de_comptes": TROP_DE_COMPTES,
            "sujet_aide": "demarrer",
        },
    )


def _ajouter(request, donnees):
    with transaction.atomic():
        nouveau = get_user_model().objects.create_user(donnees["identifiant"], password=donnees["mot_de_passe"])
        nouveau.profil = _modifier_profil(nouveau, nom_affiche=donnees.get("nom_affiche"), couleur=donnees["couleur"])
        etat = EtatCompte.de(nouveau)
        etat.mot_de_passe_a_changer = True
        etat.save()
        historique.tracer(
            "creer_compte", nouveau.profil, par=request.user, via="web", resume=f"Compte de {nom_compte(nouveau)} créé."
        )
        administrateur = donnees["role"] == "administrateur"
        changer_compte(
            nouveau, par=request.user, administrateur=administrateur,
            formations=donnees["formations"], partage_avec=donnees["partage_avec"],
        )  # fmt: skip
    nom, partage = nom_compte(nouveau), ", ".join(nom_compte(autre) for autre in donnees["partage_avec"])
    messages.success(
        request,
        f"Le compte « {nouveau.get_username()} » est créé. {f'{nom} est administrateur. ' if administrateur else ''}"
        + (f"{nom} partage ses annotations avec {partage}. " if partage else f"{nom} ne partage ses annotations avec personne. ")
        + "Donnez-lui son mot de passe provisoire : il en choisira un autre à sa première connexion.",
    )
    if administrateur or donnees["formations"]:
        messages.info(
            request,
            f"{nom} choisira son instrument en ouvrant le groupe. Vous pouvez aussi le faire : ouvrez la formation, puis "
            "« Gérer la formation ».",
        )
    return redirect(_adresse_carte(nouveau))


def _adresse_carte(compte):
    """La page Comptes, ouverte à la carte de ce compte : le message la suit (montrerMessages, partitions.js)."""
    return f"{reverse('comptes:comptes')}#compte-{compte.pk}"


def _changer(request, action):
    """Rôle, groupes visibles, partage, activité : tout passe par comptes.services.changer_compte."""
    pk = request.POST.get("compte", "")
    compte = get_object_or_404(get_user_model().objects.select_related("profil"), pk=pk if pk.isdigit() else None)
    adresse = _adresse_carte(compte)
    if action == "droits":
        formulaire = FormulaireDroits(request.POST)
        if not formulaire.is_valid():
            messages.error(
                request,
                "Rien n'est enregistré : un groupe ou un compte de la liste n'existe plus. La page est maintenant à jour : recommencez.",
            )
            return redirect(adresse)
        reglages = formulaire.reglages(EtatCompte.de(compte))
    elif action == "desactiver":
        reglages = {"actif": False}
    elif action == "reactiver":
        if comptes_actifs().count() >= NOMBRE_MAX_COMPTES:
            messages.error(request, TROP_DE_COMPTES)
            return redirect(adresse)
        reglages = {"actif": True}
    else:
        return HttpResponseBadRequest("Action inconnue.")
    # La désactivation a déjà sa propre question sur la page.
    confirme = action == "desactiver" or request.POST.get("confirme") == "1"
    try:
        changements, pertes = changer_avec_confirmation([(compte, reglages)], par=request.user, confirme=confirme)
    except ChangementRefuse as refus:
        messages.error(request, str(refus))
        return redirect(adresse)
    if pertes:
        return demander_confirmation(request, pertes, adresse, **RETIRER_L_ACCES)
    annoncer(request, changements)
    if action == "reactiver" and changements:
        messages.info(
            request, "Son mot de passe est celui d'avant (réinitialisez-le s'il est oublié), et sa tablette est à relier de nouveau."
        )
    return redirect(adresse)


def annoncer(request, changements):
    """Un message par compte changé, ou « Rien n'a changé. »."""
    for compte, phrases in changements:
        messages.success(request, f"{nom_compte(compte)} {', '.join(phrases)}.")
    if not changements:
        messages.info(request, "Rien n'a changé.")


RETIRER_L_ACCES = {
    "question": "Retirer l'accès avant un concert ?",
    "bouton": "Retirer l'accès",
    "remede": (
        "Pour que tout le monde garde un morceau, annulez, puis mettez-le au répertoire d'une formation que ces personnes "
        "continueront de voir : ouvrez la page de cette formation, puis « Gérer la formation »."
    ),
    "suite": (
        "Si vous continuez, les morceaux quittent leurs tablettes à la prochaine synchronisation. Les annotations sont "
        "gardées : tout revient si vous redonnez l'accès. Une tablette qui a une ancienne version de l'appli, et doit "
        "retirer plus de la moitié de ses partitions, demande d'abord : il faut y toucher « Retirer quand même »."
    ),
    "sujet_aide": "demarrer",
}


def demander_confirmation(request, pertes, adresse, *, question, bouton, remede, suite, sujet_aide):
    """
    Le même formulaire, renvoyé avec « confirme », après ce que chacun ne verrait plus dans une setlist à venir
    (bibliotheque.pertes). remede : comment faire autrement ; suite : ce qui arrive si l'on continue ; adresse : où
    revenir en annulant.
    """
    champs = [
        (nom, valeur)
        for nom, valeurs in request.POST.lists()
        if nom not in ("csrfmiddlewaretoken", "confirme")
        for valeur in valeurs
    ]
    chemin, _diese, ancre = adresse.partition("#")
    # Cette page répond à l'adresse où l'on revient : sans rien de plus, un lien vers une ancre ne la quitterait pas. Et si
    # l'on a déjà annulé une fois, cette adresse finit par « annuler=1 » : il en faut une autre.
    affichee = request.headers.get("HX-Current-URL") or request.get_full_path()
    fois = 2 if QueryDict(urlsplit(affichee).query).get("annuler") == "1" else 1
    contexte = {
        # L'adresse qui a reçu le formulaire : après un envoi htmx, ce n'est pas celle de la page affichée.
        "action": request.get_full_path(),
        "pertes": pertes, "champs": champs, "annuler": f"{chemin}{'&' if '?' in chemin else '?'}annuler={fois}#{ancre}",
        "question": question, "bouton": bouton, "remede": remede,
        "suite": suite, "sujet_aide": sujet_aide,
    }  # fmt: skip
    return render(request, "comptes/confirmer.html", contexte)


@droits.administrateur_requis
@require_POST
def reinitialiser(request, pk):
    """Mot de passe oublié : l'administrateur en donne un provisoire."""
    autre = get_object_or_404(get_user_model(), pk=pk)
    if autre == request.user:
        messages.error(request, "Pour votre propre compte, utilisez « Changer mon mot de passe ».")
        return redirect(_adresse_carte(autre))
    formulaire = FormulaireMotDePasseProvisoire(request.POST, utilisateur=autre)
    if not formulaire.is_valid():
        raisons = " ".join(formulaire.errors.get("mot_de_passe", []))
        messages.error(request, f"Le mot de passe de « {autre.get_username()} » n'est pas changé. {raisons} Donnez-en un autre.")
        return redirect(_adresse_carte(autre))
    with transaction.atomic():
        autre.set_password(formulaire.cleaned_data["mot_de_passe"])
        autre.save(update_fields=["password"])
        etat = EtatCompte.de(autre)
        etat.mot_de_passe_a_changer = True
        etat.save()
        verrouillage.effacer(autre.get_username())
        historique.tracer(
            "reinitialiser_mot_de_passe", autre.profil, par=request.user, via="web",
            resume=f"Mot de passe de {nom_compte(autre)} réinitialisé.",
        )  # fmt: skip
    messages.success(
        request,
        f"Le mot de passe de « {autre.get_username()} » est réinitialisé. Donnez-lui le mot de passe provisoire : "
        "il en choisira un autre à sa prochaine connexion.",
    )
    return redirect(_adresse_carte(autre))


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
