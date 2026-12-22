"""
Les adresses d'envoi temporaires (outil preparer_envoi, architecture §14) : Claude y dépose, avec curl, les
fichiers qu'il a dans son espace de travail (pièces jointes d'un e-mail, dossier téléchargé...).

Ce qu'une adresse d'envoi permet : POST /oauth/envois/, un fichier par demande, et rien d'autre. Aucune
lecture, aucune autre écriture : chaque fichier entre dans Import (connecteur/reception.py), où la personne
vérifie.

Sa sécurité :
  - un secret de 256 bits, montré une seule fois à Claude ; seule son empreinte est gardée ;
  - il voyage dans l'en-tête « Authorization: Bearer », jamais dans l'adresse : le journal d'accès de
    gunicorn, celui du proxy de DSM et l'historique d'un navigateur gardent les adresses ;
  - 30 minutes, NOMBRE_MAX fichiers et TAILLE_MAX octets au plus ; une seule adresse ouverte par connexion ;
  - rattachée au jeton de la connexion Claude : la retirer (page « Connexions de Claude ») efface la ligne ;
    un compte désactivé ferme aussi l'adresse, tout comme le bouton « Fermer » ;
  - secret faux, périmé, fermé : exactement la même réponse, et les essais ratés sont limités par adresse ;
  - secret, taille annoncée et nombre sont contrôlés avant de garder un seul octet du fichier.
"""
import contextlib
import hashlib
import logging
import secrets
import shlex
import socket
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse, RawPostDataException
from django.http.multipartparser import MultiPartParserError
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from bibliotheque import historique, textes
from comptes.reseau import adresse_ip
from importation import indications, services

from . import oauth, reception
from .models import Envoi, EssaiEnvoi

journal = logging.getLogger(__name__)

CHEMIN = "/oauth/envois/"  # l'adresse, sans le secret ; la même que dans connecteur/urls.py (test)
DUREE = timedelta(minutes=30)
NOMBRE_MAX = 100
TAILLE_MAX = 1024 * 1024 * 1024  # 1 Go pour toute l'adresse
MARGE_FORMULAIRE = 1024 * 1024  # ce que le formulaire ajoute au fichier (en-têtes, indications)
ESSAIS_MAX = 10
FENETRE_ESSAIS = timedelta(minutes=10)
LONGUEUR_DOSSIER = 200
# Un envoi refusé avant d'être lu est lu quand même, sans rien garder : si l'appli répondait puis fermait la
# connexion, le proxy de DSM et curl verraient une coupure au lieu du message. Borné, surtout sans bon secret.
A_VIDER = TAILLE_MAX
A_VIDER_SANS_SECRET = 20 * 1024 * 1024
DUREE_VIDAGE_S = 60

MESSAGE_FERMEE = (
    "Cette adresse d'envoi n'est pas valable, ou ne l'est plus (30 minutes) : rien n'a été reçu. Demandez-en une "
    "nouvelle avec preparer_envoi."
)
MESSAGE_ESSAIS = "Trop d'essais refusés depuis cette adresse : rien n'a été reçu. Attendez 10 minutes, puis recommencez."


# ---------------------------------------------------------------------------
# Ouvrir, fermer
# ---------------------------------------------------------------------------


def ouvrir(jeton, *, nombre, ensemble=None):
    """
    Ouvre une adresse d'envoi pour cette connexion Claude (JetonOAuth) et renvoie (Envoi, secret) : le
    secret n'est connu que maintenant. L'adresse encore ouverte de la même connexion est fermée.
    """
    secret = secrets.token_urlsafe(32)
    maintenant = timezone.now()
    with transaction.atomic():
        jeton.envois.filter(ferme_le__isnull=True).update(ferme_le=maintenant)
        envoi = Envoi.objects.create(
            jeton=jeton,
            utilisateur=jeton.utilisateur,
            secret_hash=oauth.empreinte(secret),
            ensemble=ensemble,
            ouvert_le=maintenant,
            expire_le=maintenant + DUREE,
            nombre_max=nombre,
            taille_max=TAILLE_MAX,
        )
        historique.tracer(
            "ouvrir_envoi",
            None,
            par=jeton.utilisateur,
            via="claude",
            resume=f"Adresse d'envoi ouverte pour Claude : {nombre} fichier{'s' if nombre > 1 else ''} au plus, 30 minutes.",
        )
    return envoi, secret


def ouverts():
    """Les adresses d'envoi qui acceptent encore des fichiers (page « Connexions de Claude »)."""
    maintenant = timezone.now()
    return (
        Envoi.objects.filter(
            ferme_le__isnull=True,
            expire_le__gt=maintenant,
            utilisateur__is_active=True,
            jeton__rafraichissement_expire_le__gt=maintenant,
        )
        .select_related("jeton__client", "utilisateur__profil", "ensemble")
        .order_by("-ouvert_le", "-id")
    )


def fermer(envoi, *, par):
    """Ferme une adresse d'envoi (action de la personne). Les fichiers déjà reçus restent dans Import."""
    with transaction.atomic():
        if Envoi.objects.filter(pk=envoi.pk, ferme_le__isnull=True).update(ferme_le=timezone.now()):
            historique.tracer(
                "fermer_envoi",
                None,
                par=par,
                via="web",
                resume=f"Adresse d'envoi de Claude fermée ({envoi.nombre_recus} fichier(s) reçu(s)).",
            )


def commande(adresse, secret):
    """La commande curl à lancer pour chaque fichier (Claude y met le chemin, le dossier et les indications)."""
    return " ".join(
        [
            "curl -sS",
            "-H", shlex.quote(f"Authorization: Bearer {secret}"),
            "-F", shlex.quote('fichier=@"/chemin/du/fichier.pdf"'),
            "--form-string", shlex.quote("dossier=Nom du dossier ou du morceau"),
            "--form-string", shlex.quote('indications={"titre": "…", "compositeur": "…", "instrument": "…", "pupitre": "1"}'),
            shlex.quote(adresse),
        ]
    )  # fmt: skip


# ---------------------------------------------------------------------------
# Recevoir (POST /oauth/envois/)
# ---------------------------------------------------------------------------


class _Refus(Exception):
    def __init__(self, message, statut):
        super().__init__(message)
        self.message = message
        self.statut = statut


@csrf_exempt  # pas de session ni de cookie ici : le secret de l'en-tête est la seule autorisation
def recevoir(request):
    if request.method != "POST":
        reponse = _reponse("refuse", "Cette adresse ne sert qu'à envoyer un fichier (POST).", 405)
        reponse["Allow"] = "POST"
        return reponse
    a_vider = A_VIDER_SANS_SECRET
    try:
        envoi = _envoi_de(request)
        a_vider = A_VIDER
        return _recevoir(request, envoi)
    except _Refus as refus:
        _vider(request, a_vider)
        return _reponse("refuse", refus.message, refus.statut)


def _vider(request, limite):
    """
    Lit et oublie le reste de l'envoi (« limite » octets et DUREE_VIDAGE_S secondes au plus).

    Une lecture attend tout le bloc demandé : un envoi au goutte-à-goutte la bloquerait bien au-delà. Passé la
    durée, la prise de gunicorn est donc fermée en lecture (la lecture en cours rend la main) ; elle reste
    ouverte en écriture, pour la réponse.
    """
    fin = time.monotonic() + DUREE_VIDAGE_S
    prise = request.environ.get("gunicorn.socket")  # absente en développement et dans les tests
    minuteur = threading.Timer(max(DUREE_VIDAGE_S, 0), _fermer_en_lecture, [prise]) if prise is not None else None
    if minuteur is not None:
        minuteur.daemon = True
        minuteur.start()
    try:
        while limite > 0 and time.monotonic() < fin:
            bloc = request.read(min(limite, 256 * 1024))
            if not bloc:
                return
            limite -= len(bloc)
    except (OSError, RawPostDataException):  # envoi coupé (UnreadablePostError), ou corps déjà lu
        pass
    finally:
        if minuteur is not None:
            minuteur.cancel()


def _fermer_en_lecture(prise):
    with contextlib.suppress(OSError):  # connexion déjà fermée par l'autre côté
        prise.shutdown(socket.SHUT_RD)


def _reponse(etat, message, statut, **plus):
    reponse = JsonResponse(
        {"etat": etat, "message": message, **plus}, status=statut, json_dumps_params={"ensure_ascii": False}
    )
    reponse["Cache-Control"] = "no-store"
    return reponse


def _envoi_de(request):
    """L'adresse d'envoi que ce secret ouvre. Lève _Refus, toujours la même quand il n'en ouvre aucune."""
    if not (request.is_secure() or settings.MODE_DEVELOPPEMENT):
        raise _Refus("Un fichier ne s'envoie qu'à l'adresse https donnée par preparer_envoi : rien n'a été reçu.", 403)
    ip = adresse_ip(request)
    maintenant = timezone.now()
    if EssaiEnvoi.objects.filter(ip=ip, quand__gt=maintenant - FENETRE_ESSAIS).count() >= ESSAIS_MAX:
        raise _Refus(MESSAGE_ESSAIS, 429)
    entete = request.headers.get("Authorization", "")
    envoi = None
    if entete[:7].lower() == "bearer ":
        envoi = ouverts().filter(secret_hash=oauth.empreinte(entete[7:].strip())).first()
    if envoi is None:
        EssaiEnvoi.objects.create(ip=ip, quand=maintenant)
        raise _Refus(MESSAGE_FERMEE, 403)
    return envoi


def _recevoir(request, envoi):
    longueur = int(request.META.get("CONTENT_LENGTH") or 0)
    taille_max = settings.PARTITIONS_TAILLE_MAX_FICHIER
    if longueur > taille_max + MARGE_FORMULAIRE:
        raise _Refus(
            f"Ce fichier est trop gros pour être reçu (plus de {taille_max // (1024 * 1024)} Mo). Découpez-le en "
            "plusieurs fichiers, puis recommencez.",
            413,
        )
    if envoi.nombre_recus >= envoi.nombre_max:
        raise _Refus(_complet(envoi), 409)
    try:
        envoyes = request.FILES.getlist("fichier")
        dossier = " ".join(request.POST.get("dossier", "").split())
        texte = request.POST.get("indications", "").strip()
    except (MultiPartParserError, RequestDataTooBig, SuspiciousOperation):
        raise _Refus("L'envoi n'est pas lisible : reprenez la commande donnée par preparer_envoi.", 400) from None
    if not envoyes:
        raise _Refus("Aucun fichier reçu : il s'envoie dans le champ « fichier » (-F \"fichier=@/chemin/du/fichier.pdf\").", 400)
    if len(envoyes) > 1:
        raise _Refus("Un seul fichier par envoi : relancez la commande pour chacun, avec ses propres indications.", 400)
    fichier = envoyes[0]
    if len(dossier) > LONGUEUR_DOSSIER:
        raise _Refus(f"« dossier » a au plus {LONGUEUR_DOSSIER} caractères : donnez seulement le nom du dossier.", 422)
    try:
        valeurs = textes.lire_json(texte) if texte else None
    except ValueError:
        raise _Refus('« indications » n\'est pas du JSON lisible (exemple : {"titre": "Africa", "pupitre": "1"}).', 422) from None
    try:
        a_garder = indications.a_garder(valeurs, envoi.ensemble if envoi.ensemble and not envoi.ensemble.supprime else None)
    except indications.IndicationRefusee as erreur:
        raise _Refus(str(erreur), 422) from None

    _compter(envoi, fichier.size)
    try:
        empreinte = hashlib.sha256()
        for bloc in fichier.chunks():
            empreinte.update(bloc)
        recu = reception.recevoir(
            fichier, fichier.name, empreinte=empreinte.hexdigest(), utilisateur=envoi.utilisateur, dossier=dossier, indications=a_garder
        )
    except services.ImportRefuse as erreur:
        _decompter(envoi, fichier.size)
        raise _Refus(erreur.message, erreur.statut) from None
    except Exception:
        _decompter(envoi, fichier.size)
        detail = services.numero_detail()
        journal.exception("Fichier envoyé par Claude non enregistré (détail n° %s)", detail)
        raise _Refus(f"L'appli n'a pas pu enregistrer ce fichier (détail n° {detail}). Réessayez dans une minute.", 500) from None
    if recu.etat == "deja_recu":
        _decompter(envoi, fichier.size)
    envoi.refresh_from_db(fields=["nombre_recus"])
    return _reponse(
        recu.etat,
        recu.message,
        201 if recu.etat == "recu" else 200,
        fichier=services.nom_affiche(recu.imp) if recu.imp is not None else fichier.name,
        **({"import": str(recu.imp.uuid)} if recu.imp is not None else {}),
        encore_possibles=envoi.nombre_max - envoi.nombre_recus,
    )


def _compter(envoi, taille):
    """
    Réserve la place du fichier, d'un seul coup (deux envois en même temps ne dépassent jamais la limite), et
    relit au passage que l'adresse n'a pas été fermée pendant que le fichier arrivait.
    """
    encore = Envoi.objects.filter(pk=envoi.pk, ferme_le__isnull=True, utilisateur__is_active=True)
    if not encore.exists():
        raise _Refus(MESSAGE_FERMEE, 403)
    place = encore.filter(nombre_recus__lt=F("nombre_max"), taille_recue__lte=F("taille_max") - taille)
    if not place.update(nombre_recus=F("nombre_recus") + 1, taille_recue=F("taille_recue") + taille):
        raise _Refus(_complet(envoi), 409)


def _decompter(envoi, taille):
    Envoi.objects.filter(pk=envoi.pk).update(nombre_recus=F("nombre_recus") - 1, taille_recue=F("taille_recue") - taille)


def _complet(envoi):
    return (
        f"Cette adresse d'envoi a reçu tout ce qu'elle pouvait ({envoi.nombre_max} fichier(s), "
        f"{envoi.taille_max // (1024 * 1024)} Mo en tout). Demandez-en une autre avec preparer_envoi."
    )
