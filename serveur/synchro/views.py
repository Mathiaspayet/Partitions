"""
Pages « Tablettes » (préfixe /tablettes/, architecture §8.1 et cahier des charges W6).

- synchro:tablettes          les tablettes reliées : dernière synchro réussie, annotations reçues, état
                             des setlists, écart d'horloge ; renommer, déconnecter (révoquer)
- synchro:ajouter_tablette   affiche un code de 8 caractères, l'adresse locale et le QR code (POST :
                             le code n'est jamais dans une adresse) ; synchro:etat_code suit l'appairage
- synchro:revoquer           confirmation puis révocation (la tablette garde tout, §12.3 règle 9)
- synchro:renommer           nouveau nom (POST)
- synchro:installer_appli    installer l'appli Android ; synchro:telecharger_appli sert l'APK. Sans
                             session, les deux ne répondent qu'à un appareil du réseau de la maison
                             (pas à travers le proxy inversé) : la tablette télécharge l'appli sans
                             qu'on s'y connecte au site ; depuis Internet, la connexion reste exigée.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from bibliotheque import appairage as regles
from comptes import reseau
from bibliotheque.models import Historique, Setlist

from . import fichiers, qr, services
from .models import Appareil, CodeAppairage

CLE_SESSION_CODE = "synchro_code_appairage"  # pk du dernier code affiché (jamais le code lui-même)
ECART_HORLOGE_MAX_S = 120  # au-delà, la page avertit (§6.4.4)
JOURS_ACTIVITE = 30  # « annotations reçues » : sur les 30 derniers jours


# ---------------------------------------------------------------------------
# Liste des tablettes
# ---------------------------------------------------------------------------


def _activite(appareils, depuis):
    """{pk de l'appareil: {"annotations", "changements", "refus", "conflits"}} sur la période."""
    activite = {appareil.pk: {"annotations": 0, "changements": 0, "refus": 0, "conflits": 0} for appareil in appareils}
    lignes = Historique.objects.filter(
        appareil__in=appareils, action__in=("synchro", "rejet", "conflit"), quand__gte=depuis
    ).values_list("appareil_id", "action", "details")
    for appareil_id, action, details in lignes:
        compte = activite.get(appareil_id)
        if compte is None:
            continue
        if action == "synchro":
            ecrits = (details or {}).get("ecrits") or {}
            compte["annotations"] += int(ecrits.get("annotation", 0) or 0)
            compte["changements"] += sum(int(nombre or 0) for nombre in ecrits.values())
        elif action == "rejet":
            compte["refus"] += 1
        else:
            compte["conflits"] += 1
    return activite


def _setlists_de(etat, setlists_a_venir):
    """L'état des setlists à venir d'après Appareil.etat : [{"setlist", "manquants"}], dans l'ordre des dates."""
    manquants = {}
    for element in (etat or {}).get("setlists") or []:
        if isinstance(element, dict) and element.get("uuid"):
            try:
                manquants[str(element["uuid"])] = int(element.get("manquants") or 0)
            except (TypeError, ValueError):
                continue
    return [
        {"setlist": setlist, "manquants": manquants[str(setlist.uuid)]}
        for setlist in setlists_a_venir
        if str(setlist.uuid) in manquants
    ]


def _entier(valeur):
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return None


def resume_appareil(appareil, activite, setlists_a_venir, minimum):
    etat = appareil.etat if isinstance(appareil.etat, dict) else {}
    numero = services.numero_de_version(appareil.version_app)
    return {
        "appareil": appareil,
        "profil": appareil.utilisateur.profil,
        "activite": activite.get(appareil.pk, {}),
        "setlists": _setlists_de(etat, setlists_a_venir),
        "fichiers_manquants": _entier(etat.get("fichiers_manquants")),
        "place_libre": _entier(etat.get("place_libre")),
        "en_attente": _entier(etat.get("en_attente")),
        "rejets": _entier(etat.get("rejets")),
        "ecart_horloge": appareil.decalage_horloge_s if abs(appareil.decalage_horloge_s) > ECART_HORLOGE_MAX_S else 0,
        "trop_ancienne": bool(minimum) and numero is not None and numero < minimum,
    }


def _texte_ecart(secondes):
    """« 5 min d'avance », « 2 h 03 de retard »."""
    duree = abs(int(secondes))
    heures, reste = divmod(duree, 3600)
    minutes = reste // 60
    if heures:
        texte = f"{heures} h {minutes:02d}"
    elif minutes:
        texte = f"{minutes} min"
    else:
        texte = f"{duree} s"
    # decalage = heure du serveur - heure de la tablette : négatif, la tablette avance.
    return f"{texte} d'avance" if secondes < 0 else f"{texte} de retard"


@login_required
@require_GET
def tablettes(request):
    maintenant = timezone.now()
    appareils = list(Appareil.objects.select_related("utilisateur__profil").order_by("-actif", "nom", "id"))
    actifs = [appareil for appareil in appareils if appareil.actif]
    revoques = [appareil for appareil in appareils if not appareil.actif]
    aujourdhui = timezone.localdate()
    setlists_a_venir = list(
        Setlist.objets_actifs.filter(date__gte=aujourdhui).order_by("date", "heure", "titre")
    ) + list(Setlist.objets_actifs.filter(date__isnull=True).order_by("titre"))
    activite = _activite(actifs, maintenant - timedelta(days=JOURS_ACTIVITE))
    minimum = services.version_minimale()
    resumes = [resume_appareil(appareil, activite, setlists_a_venir, minimum) for appareil in actifs]
    for resume in resumes:
        if resume["ecart_horloge"]:
            resume["texte_ecart"] = _texte_ecart(resume["ecart_horloge"])
    return render(
        request,
        "synchro/tablettes.html",
        {
            "resumes": resumes,
            "revoques": revoques,
            "jours_activite": JOURS_ACTIVITE,
            "apk": fichiers.version_apk(),
            "adresse_installation": _adresse_installation(),
        },
    )


def _adresse_installation():
    """L'adresse à taper dans le navigateur de la tablette, à la maison, pour télécharger l'appli."""
    adresse = services.adresse_locale()
    return f"{adresse}{reverse('synchro:installer_appli')}" if adresse.startswith("http://") else ""


# ---------------------------------------------------------------------------
# Ajouter une tablette
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def ajouter_tablette(request):
    """GET : explications et bouton « Afficher un code » ; POST : un nouveau code, l'adresse et le QR."""
    adresses = services.adresses_tablettes()
    contexte = {
        "adresses": adresses,
        "adresse_locale": services.adresse_locale(adresses),
        "apk": fichiers.version_apk(),
        # Le NAS ne relie une tablette que depuis la maison (§6.6) : rappel si la page vient du proxy.
        "hors_maison": not reseau.est_reseau_local(request),
    }
    if request.method == "POST":
        code, objet = services.creer_code(request.user)
        request.session[CLE_SESSION_CODE] = objet.pk
        lien = regles.lien_qr(code, adresses)
        contexte.update(
            code=regles.afficher_code(code),
            objet_code=objet,
            lien=lien,
            qr=qr.svg(lien, titre="QR code à scanner avec l'appli Partitions"),
        )
    return render(request, "synchro/ajouter.html", contexte)


@login_required
@require_GET
def etat_code(request):
    """Fragment rechargé toutes les 3 s (htmx) : la tablette a-t-elle utilisé le code affiché ?"""
    objet = None
    pk = request.session.get(CLE_SESSION_CODE)
    if pk is not None:
        objet = CodeAppairage.objects.filter(pk=pk, utilisateur=request.user).first()
    etat = services.etat_code(objet) if objet is not None else "aucun"
    appareil = None
    if etat == "utilise":
        appareil = (
            Appareil.objects.filter(utilisateur=request.user, cree_le__gte=objet.expire_le - services.DUREE_CODE)
            .order_by("-cree_le")
            .first()
        )
    # 286 : htmx cesse de recharger le fragment (le code a servi ou n'est plus valable).
    statut = 200 if etat == "valable" else 286
    return render(
        request, "synchro/_etat_code.html", {"etat": etat, "objet_code": objet, "appareil": appareil}, status=statut
    )


# ---------------------------------------------------------------------------
# Révoquer, renommer
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def revoquer(request, uuid):
    appareil = get_object_or_404(Appareil.objects.select_related("utilisateur__profil"), uuid=uuid)
    if request.method == "POST":
        if services.revoquer(appareil, par=request.user):
            messages.success(
                request,
                f"La tablette « {appareil.nom} » est déconnectée du NAS. Elle garde ses partitions et ses "
                "annotations ; pour la relier de nouveau, ajoutez-la avec un nouveau code.",
            )
        else:
            messages.info(request, f"La tablette « {appareil.nom} » était déjà déconnectée.")
        return redirect("synchro:tablettes")
    return render(request, "synchro/revoquer.html", {"appareil": appareil})


@login_required
@require_POST
def renommer(request, uuid):
    appareil = get_object_or_404(Appareil, uuid=uuid, actif=True)
    try:
        if services.renommer(appareil, request.POST.get("nom", ""), par=request.user):
            messages.success(request, f"La tablette s'appelle maintenant « {appareil.nom} ».")
    except ValueError:
        messages.error(request, "Le nom ne peut pas être vide. Choisissez un nom, puis recommencez.")
    return redirect("synchro:tablettes")


# ---------------------------------------------------------------------------
# Installer l'appli
# ---------------------------------------------------------------------------


def _appli_ouverte(request):
    """L'APK se télécharge avec une session, ou sans depuis le réseau de la maison (§6.6, §8.1)."""
    return request.user.is_authenticated or reseau.est_reseau_local(request)


@require_GET
def installer_appli(request):
    if not _appli_ouverte(request):
        return redirect_to_login(request.get_full_path())
    if not request.user.is_authenticated:
        # Sur la tablette, à la maison : seulement le téléchargement, sans rien d'autre du site.
        return render(request, "synchro/installer_public.html", {"apk": fichiers.version_apk(), "sans_navigation": True})
    adresse = services.adresse_locale()
    adresse_page = f"{adresse}{reverse('synchro:installer_appli')}" if adresse else ""
    return render(
        request,
        "synchro/installer.html",
        {
            "apk": fichiers.version_apk(),
            "adresse_page": adresse_page,
            "qr": qr.svg(adresse_page, titre="QR code de cette page") if adresse_page else "",
        },
    )


@require_http_methods(["GET", "HEAD"])
def telecharger_appli(request):
    """
    L'APK pour la première installation (session web, ou réseau de la maison sans session) ; les
    mises à jour passent ensuite par l'API, avec le jeton de la tablette.
    """
    if not _appli_ouverte(request):
        return redirect_to_login(request.get_full_path())
    if fichiers.version_apk() is None:
        messages.error(
            request,
            "L'appli n'est pas encore disponible sur ce NAS. Elle arrive avec la prochaine mise à jour du "
            "serveur ; rechargez cette page plus tard.",
        )
        return redirect("synchro:installer_appli")
    return fichiers.servir_apk(request)
