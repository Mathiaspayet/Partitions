"""
Pages « Tablettes » (préfixe /tablettes/, architecture §8.1 et cahier des charges W6).

- synchro:tablettes          les tablettes reliées : dernière synchro réussie, annotations reçues, état
                             des setlists, écart d'horloge ; renommer, déconnecter (révoquer)
- synchro:ajouter_tablette   affiche un QR code qui marche partout et, pour la saisie à la main,
                             l'adresse en https avec le code long (ailleurs) et l'adresse locale avec le
                             code court (à la maison) (POST : aucun code n'est jamais dans une adresse) ;
                             synchro:etat_code suit l'appairage
- synchro:revoquer           confirmation puis révocation (la tablette garde tout, §12.3 règle 9)
- synchro:renommer           nouveau nom (POST)
- synchro:installer_appli    installer l'appli Android ; synchro:telecharger_appli sert l'APK. Sans
                             session, les deux ne répondent qu'à un appareil du réseau de la maison
                             (pas à travers le proxy inversé), ou à celui qui a scanné le QR code de la
                             page (jeton signé de 30 minutes, installation.py) : l'appareil neuf
                             télécharge l'appli sans qu'on s'y connecte au site ; sinon, depuis
                             Internet, la connexion reste exigée.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from bibliotheque import appairage as regles
from bibliotheque import droits
from comptes import reseau
from bibliotheque.models import Historique, Setlist

from . import fichiers, installation, qr, services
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


def _appareils(compte):
    """Ses tablettes ; toutes pour un administrateur (une tablette perdue se déconnecte sans attendre), §4.7."""
    return droits.visibles(compte, Appareil)


@login_required
@require_GET
def tablettes(request):
    maintenant = timezone.now()
    appareils = list(_appareils(request.user).select_related("utilisateur__profil").order_by("-actif", "nom", "id"))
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
            "adresse_distante": services.adresse_distante(),
        },
    )


def _adresse_installation():
    """L'adresse à taper dans le navigateur de la tablette, à la maison, pour télécharger l'appli."""
    adresse = _adresse_maison(services.adresses_tablettes())
    return f"{adresse}{reverse('synchro:installer_appli')}" if adresse else ""


def _adresse_maison(adresses):
    """L'adresse du réseau de la maison (en http), ou « » s'il n'y en a pas."""
    adresse = services.adresse_locale(adresses)
    return adresse if adresse.startswith("http://") else ""


# ---------------------------------------------------------------------------
# Ajouter une tablette
# ---------------------------------------------------------------------------


@login_required
@never_cache  # la page montre des codes : jamais gardée par le navigateur
@require_http_methods(["GET", "POST"])
def ajouter_tablette(request):
    """
    GET : explications et bouton « Afficher un code ». POST : un nouveau code, son QR code et, pour la
    saisie à la main, chaque code avec l'adresse qui va avec (§6.6).
    """
    adresses = services.adresses_tablettes()
    contexte = {
        "adresses": adresses,
        "adresse_maison": _adresse_maison(adresses),
        "adresse_distante": services.adresse_distante(adresses),
        "apk": fichiers.version_apk(),
    }
    if request.method == "POST":
        codes = services.creer_codes(request.user)
        request.session[CLE_SESSION_CODE] = codes.objet.pk
        lien = regles.lien_qr(codes.maison, adresses, codes.distant)
        contexte.update(
            code=regles.afficher_code(codes.maison),
            code_distant=regles.afficher_code(codes.distant) if codes.distant else None,
            objet_code=codes.objet,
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
    appareil = get_object_or_404(_appareils(request.user).select_related("utilisateur__profil"), uuid=uuid)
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
    appareil = get_object_or_404(_appareils(request.user), uuid=uuid, actif=True)
    try:
        if services.renommer(appareil, request.POST.get("nom", ""), par=request.user):
            messages.success(request, f"La tablette s'appelle maintenant « {appareil.nom} ».")
    except ValueError:
        messages.error(request, "Le nom ne peut pas être vide. Choisissez un nom, puis recommencez.")
    return redirect("synchro:tablettes")


# ---------------------------------------------------------------------------
# Installer l'appli
# ---------------------------------------------------------------------------


CLE_JETON = "jeton"  # paramètre du lien du QR code (masqué dans les journaux, config/journal.py)


def _entree(request):
    """
    Comment cette demande a le droit de voir l'installation (§8.1) : « session », « maison » (sans session,
    en direct sur le réseau de la maison), « lien » (jeton du QR code encore valable), ou None.
    """
    if request.user.is_authenticated:
        return "session"
    if reseau.est_reseau_local(request):
        return "maison"
    if installation.jeton_valable(request.GET.get(CLE_JETON)):
        return "lien"
    return None


def _demander_la_connexion(request):
    """La page de connexion ; un lien d'installation périmé est expliqué, et n'est pas gardé dans l'adresse."""
    if CLE_JETON in request.GET:
        messages.warning(
            request,
            "Ce lien d'installation ne marche plus (il dure 30 minutes). Affichez un nouveau QR code sur la page "
            "« Installer l'appli » du site, ou connectez-vous ici.",
        )
        return redirect_to_login(reverse("synchro:installer_appli"))
    return redirect_to_login(request.get_full_path())


def _avec_jeton(adresse, jeton):
    requete = QueryDict(mutable=True)
    requete[CLE_JETON] = jeton
    return f"{adresse}?{requete.urlencode()}"


@never_cache  # le QR code et le lien de téléchargement portent un jeton
@require_GET
def installer_appli(request):
    entree = _entree(request)
    if entree is None:
        return _demander_la_connexion(request)
    if entree != "session":
        # L'appareil neuf : seulement le téléchargement, sans rien d'autre du site.
        telechargement = reverse("synchro:telecharger_appli")
        if entree == "lien":
            telechargement = _avec_jeton(telechargement, request.GET[CLE_JETON])
        reponse = render(
            request,
            "synchro/installer_public.html",
            {
                "apk": fichiers.version_apk(),
                "sans_navigation": True,
                "par_lien": entree == "lien",
                "telechargement": telechargement,
            },
        )
        if entree == "lien":
            reponse["Referrer-Policy"] = "no-referrer"  # l'adresse de la page porte le jeton
        return reponse
    adresses = services.adresses_tablettes()
    page = reverse("synchro:installer_appli")
    maison, distante = _adresse_maison(adresses), services.adresse_distante(adresses)
    adresse_maison = f"{maison}{page}" if maison else ""
    adresse_distante = f"{distante}{page}" if distante else ""
    # Un QR code qui marche partout : l'adresse en https, avec le droit d'entrer pendant 30 minutes.
    lien = _avec_jeton(adresse_distante, installation.creer_jeton()) if distante else adresse_maison
    return render(
        request,
        "synchro/installer.html",
        {
            "apk": fichiers.version_apk(),
            "adresse_maison": adresse_maison,
            "adresse_distante": adresse_distante,
            "lien_installation": lien,
            "lien_expire_le": timezone.now() + installation.DUREE_JETON if distante else None,
            "qr": qr.svg(lien, titre="QR code qui ouvre la page de téléchargement de l'appli") if lien else "",
            "qr_maison": qr.svg(adresse_maison, titre="QR code de l'adresse de la maison") if distante and maison else "",
        },
    )


@require_http_methods(["GET", "HEAD"])
def telecharger_appli(request):
    """
    L'APK pour la première installation (session web, réseau de la maison sans session, ou lien du QR
    code encore valable) ; les mises à jour passent ensuite par l'API, avec le jeton de la tablette.
    """
    entree = _entree(request)
    if entree is None:
        return _demander_la_connexion(request)
    if fichiers.version_apk() is None:
        page = reverse("synchro:installer_appli")
        if entree == "lien":
            return redirect(_avec_jeton(page, request.GET[CLE_JETON]))  # la page dit déjà ce qui manque
        messages.error(
            request,
            "L'appli n'est pas encore disponible sur ce NAS. Elle arrive avec la prochaine mise à jour du "
            "serveur ; rechargez cette page plus tard.",
        )
        return redirect(page)
    return fichiers.servir_apk(request)
