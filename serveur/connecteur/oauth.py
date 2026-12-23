"""
Connexion de Claude à Partitions (OAuth 2.1), pour le serveur MCP (architecture §14).

Repris de triphotos (coeur/oauth.py), lui-même repris de la gestion locative et de Menus famille :
même parcours, même sécurité.

Le parcours, vu de la personne :
  1. dans Claude, elle ajoute le connecteur https://<domaine>/mcp ;
  2. Claude ouvre la page « Autoriser Claude ? » de Partitions (connexion avec son compte habituel
     si besoin, avec le verrouillage après 5 essais ratés) ;
  3. elle clique sur « Autoriser » : Claude reçoit un jeton et agit ensuite avec ce compte
     (l'historique dit « via Claude »).

Côté technique, Claude suit la spécification d'autorisation MCP :
  - il lit /.well-known/oauth-protected-resource puis /.well-known/oauth-authorization-server ;
  - il s'enregistre tout seul (/oauth/enregistrer/, « Dynamic Client Registration ») ;
  - il obtient un code (/oauth/autoriser/, avec PKCE S256 obligatoire) puis des jetons
    (/oauth/jeton/), qu'il renouvelle avant expiration.

Différences avec triphotos, imposées par les règles de Partitions :
  - les adresses absolues annoncées à Claude viennent de PARTITIONS_ADRESSES (la première en
    https), jamais de l'en-tête Host de la requête (architecture §2.1 et §2.2) ;
  - aucune suppression automatique hors de la liste fermée (§3.6) : un code utilisé n'est pas
    effacé mais rendu expiré (la tâche de nettoyage efface les codes expirés), et les
    enregistrements de Claude ne sont jamais effacés d'office. Seule la personne retire un accès
    ou efface les enregistrements qui n'ont jamais servi (page connecteur:connexions) ;
  - l'enregistrement, ouvert sur Internet sans authentification, est borné (taille, nombre par
    adresse et en tout, réutilisation d'un enregistrement identique) : un robot ne remplit pas la base.

Seules les empreintes SHA-256 des codes et des jetons sont enregistrées.
"""
import base64
import datetime
import hashlib
import json
import secrets
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from bibliotheque import droits, historique
from comptes.reseau import adresse_ip

from .models import ClientOAuth, CodeOAuth, JetonOAuth

PORTEE = "partitions"
NOM_RESSOURCE = "Partitions"
DUREE_CODE = datetime.timedelta(minutes=10)
DUREE_ACCES = datetime.timedelta(hours=1)
# Renouvelé à chaque utilisation : Claude ne redemande la connexion qu'après 90 jours sans usage.
DUREE_RAFRAICHISSEMENT = datetime.timedelta(days=90)

# Adresses de retour acceptées : celle des applis Claude (web, ordinateur, téléphone) et, pour
# Claude Code, une adresse locale de l'ordinateur.
HOTES_CLAUDE = {"claude.ai", "claude.com"}
CHEMIN_RETOUR_CLAUDE = "/api/mcp/auth_callback"
HOTES_LOCAUX = {"localhost", "127.0.0.1"}

# L'enregistrement est ouvert sur Internet sans authentification (RFC 7591) : tailles et nombres
# bornés pour qu'un robot ne puisse pas remplir la base et ses sauvegardes (architecture §4.5).
# Claude n'envoie qu'une ou deux adresses de retour et s'enregistre une fois par connexion.
NOMBRE_MAX_ADRESSES_RETOUR = 5
LONGUEUR_MAX_ADRESSE_RETOUR = 500
LONGUEUR_MAX_NOM = 100
# Enregistrements encore sans jeton (jamais autorisés par une personne) créés récemment :
LIMITE_ENREGISTREMENTS_PAR_ADRESSE = 5  # par heure, depuis une même adresse
LIMITE_ENREGISTREMENTS_PAR_HEURE = 20  # par heure, en tout
LIMITE_ENREGISTREMENTS_PAR_JOUR = 100  # par 24 h, en tout
ATTENTE_ENREGISTREMENT_S = 3600


# --------------------------------------------------------------------------- outils


def empreinte(valeur):
    return hashlib.sha256(valeur.encode()).hexdigest()


def adresse_publique():
    """
    La première adresse https de PARTITIONS_ADRESSES (« https://partitions.exemple.fr »), sans « / »
    final, ou None si aucune n'est déclarée. C'est l'adresse que Claude utilise : il n'accepte que
    le HTTPS, assuré par le proxy inversé de DSM.
    """
    for adresse in settings.PARTITIONS_ADRESSES:
        if adresse.lower().startswith("https://"):
            return adresse.rstrip("/")
    return None


def url_base(request):
    """
    Adresse absolue de Partitions telle que Claude la voit. En production, toujours celle de
    PARTITIONS_ADRESSES. Sur un poste de développement ou pendant les tests (aucune adresse https
    déclarée), l'adresse de la requête sert à essayer le parcours en local.
    """
    publique = adresse_publique()
    if publique:
        return publique
    schema = "https" if request.is_secure() else request.scheme
    return f"{schema}://{request.get_host()}"


def connecteur_disponible():
    """Faux en production si aucune adresse https n'est déclarée : Claude ne pourrait pas se connecter."""
    return bool(adresse_publique()) or settings.MODE_DEVELOPPEMENT or settings.DEBUG


def url_mcp(request):
    return url_base(request) + "/mcp"


def _redirection_autorisee(uri):
    if not isinstance(uri, str) or len(uri) > LONGUEUR_MAX_ADRESSE_RETOUR:
        return False
    try:
        p = urlsplit(uri)
        hote = p.hostname
    except ValueError:
        return False
    if p.fragment or not hote:
        return False
    if p.scheme == "https" and hote in HOTES_CLAUDE and p.path == CHEMIN_RETOUR_CLAUDE:
        return True
    return p.scheme == "http" and hote in HOTES_LOCAUX


def _meme_redirection(demandee, enregistree):
    """Comparaison exacte, sauf pour les adresses locales (Claude Code) dont le port change à chaque
    session (RFC 8252, §7.3)."""
    if demandee == enregistree:
        return True
    try:
        a, b = urlsplit(demandee), urlsplit(enregistree)
        hote_a, hote_b = a.hostname, b.hostname
    except ValueError:
        return False
    return (
        a.scheme == b.scheme == "http"
        and hote_a in HOTES_LOCAUX
        and hote_a == hote_b
        and a.path == b.path
        and a.query == b.query
    )


def _avec_parametres(uri, **params):
    p = urlsplit(uri)
    requete = parse_qsl(p.query, keep_blank_values=True) + [(k, v) for k, v in params.items() if v is not None]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(requete), ""))


def _sans_cache(reponse):
    reponse["Cache-Control"] = "no-store"
    reponse["Pragma"] = "no-cache"
    return reponse


def _erreur(code, description, statut=400):
    return _sans_cache(JsonResponse({"error": code, "error_description": description}, status=statut))


def _pkce(verificateur):
    condense = hashlib.sha256(verificateur.encode("ascii")).digest()
    return base64.urlsafe_b64encode(condense).rstrip(b"=").decode("ascii")


def _verificateur_valable(verificateur):
    """RFC 7636 : 43 à 128 caractères parmi A-Z a-z 0-9 - . _ ~."""
    if not isinstance(verificateur, str) or not 43 <= len(verificateur) <= 128:
        return False
    return all(c.isascii() and (c.isalnum() or c in "-._~") for c in verificateur)


def _indisponible():
    return _erreur(
        "temporarily_unavailable",
        "Partitions n'a pas d'adresse https déclarée (PARTITIONS_ADRESSES) : le connecteur Claude ne peut pas "
        "fonctionner. Voir le guide d'installation, étape du proxy inversé.",
        503,
    )


# --------------------------------------------------------------------------- découverte


@require_GET
def metadonnees_ressource(request):
    """RFC 9728 : « pour utiliser /mcp, adressez-vous à ce serveur d'autorisation »."""
    if not connecteur_disponible():
        return _indisponible()
    base = url_base(request)
    return JsonResponse(
        {
            "resource": base + "/mcp",
            "authorization_servers": [base],
            "scopes_supported": [PORTEE],
            "bearer_methods_supported": ["header"],
            "resource_name": NOM_RESSOURCE,
        }
    )


@require_GET
def metadonnees_serveur(request):
    """RFC 8414 : adresses des étapes de connexion."""
    if not connecteur_disponible():
        return _indisponible()
    base = url_base(request)
    return JsonResponse(
        {
            "issuer": base,
            "authorization_endpoint": base + "/oauth/autoriser/",
            "token_endpoint": base + "/oauth/jeton/",
            "registration_endpoint": base + "/oauth/enregistrer/",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [PORTEE],
        }
    )


# --------------------------------------------------------------------------- enregistrement


@csrf_exempt
@require_POST
def enregistrer(request):
    """RFC 7591 : Claude s'enregistre tout seul à chaque nouvelle connexion."""
    if not connecteur_disponible():
        return _indisponible()
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _erreur("invalid_client_metadata", "Corps JSON illisible.")
    if not isinstance(data, dict):
        return _erreur("invalid_client_metadata", "Un objet JSON est attendu.")
    uris = data.get("redirect_uris")
    if (
        not isinstance(uris, list)
        or not uris
        or len(uris) > NOMBRE_MAX_ADRESSES_RETOUR
        or not all(_redirection_autorisee(u) for u in uris)
    ):
        return _erreur("invalid_redirect_uri", "Seules les adresses de retour de Claude sont acceptées.")

    nom = str(data.get("client_name") or "")[:LONGUEUR_MAX_NOM]
    client = _client_inutilise(nom, uris)
    if client is None:
        ip = adresse_ip(request)
        if _trop_d_enregistrements(ip):
            reponse = _erreur(
                "temporarily_unavailable",
                "Trop d'enregistrements récents : réessayer dans une heure.",
                statut=429,
            )
            reponse["Retry-After"] = str(ATTENTE_ENREGISTREMENT_S)
            return reponse
        client = ClientOAuth.objects.create(client_id=secrets.token_urlsafe(24), nom=nom, redirect_uris=uris, ip=ip)
    return _sans_cache(
        JsonResponse(
            {
                "client_id": client.client_id,
                "client_id_issued_at": int(client.cree_le.timestamp()),
                "client_name": client.nom,
                "redirect_uris": client.redirect_uris,
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
            status=201,
        )
    )


def _sans_jeton():
    return ClientOAuth.objects.filter(jetons__isnull=True)


def _client_inutilise(nom, uris):
    """
    Un enregistrement identique (même nom, mêmes adresses de retour) encore sans jeton : Claude qui
    s'enregistre de nouveau le retrouve, sans créer de ligne ni entamer les limites.
    """
    for client in _sans_jeton().filter(nom=nom).order_by("-cree_le")[:20]:
        if client.redirect_uris == uris:
            return client
    return None


def _trop_d_enregistrements(ip):
    """
    Vrai si un nouvel enregistrement dépasserait les limites : seuls comptent les clients encore sans
    jeton, c'est-à-dire qu'aucune personne n'a autorisés (un robot n'en obtient jamais).
    """
    maintenant = timezone.now()
    derniere_heure = _sans_jeton().filter(cree_le__gte=maintenant - datetime.timedelta(hours=1))
    if ip is not None and derniere_heure.filter(ip=ip).count() >= LIMITE_ENREGISTREMENTS_PAR_ADRESSE:
        return True
    if derniere_heure.count() >= LIMITE_ENREGISTREMENTS_PAR_HEURE:
        return True
    dernier_jour = _sans_jeton().filter(cree_le__gte=maintenant - datetime.timedelta(hours=24))
    return dernier_jour.count() >= LIMITE_ENREGISTREMENTS_PAR_JOUR


# --------------------------------------------------------------------------- autorisation

CHAMPS_AUTORISATION = (
    "client_id", "redirect_uri", "response_type", "state", "code_challenge", "code_challenge_method", "scope", "resource",
)  # fmt: skip


def _page_erreur(request, message, statut=400):
    return render(
        request, "connecteur/oauth/erreur.html", {"message": message, "sans_navigation": True}, status=statut
    )


@never_cache
@require_http_methods(["GET", "POST"])
def autoriser(request):
    """Page « Autoriser Claude ? » (GET), puis décision de la personne (POST)."""
    if not connecteur_disponible():
        return _page_erreur(
            request,
            "Partitions n'a pas encore d'adresse https : le connecteur Claude ne peut pas fonctionner. "
            "Suivez l'étape du proxy inversé dans le guide d'installation, puis recommencez.",
            503,
        )
    p = request.GET if request.method == "GET" else request.POST
    client = ClientOAuth.objects.filter(client_id=p.get("client_id", "")).first()
    redirect_uri = p.get("redirect_uri", "")
    if not client:
        return _page_erreur(
            request,
            "Cette connexion de Claude n'est pas enregistrée. Dans Claude, retirez le connecteur Partitions "
            "puis ajoutez-le à nouveau.",
        )
    if not redirect_uri or not any(_meme_redirection(redirect_uri, u) for u in client.redirect_uris):
        return _page_erreur(
            request,
            "L'adresse de retour demandée n'est pas celle de Claude. Recommencez la connexion depuis Claude.",
        )

    # À partir d'ici, les erreurs sont renvoyées à Claude par l'adresse de retour.
    etat = p.get("state")
    if p.get("response_type") != "code":
        return HttpResponseRedirect(_avec_parametres(redirect_uri, error="unsupported_response_type", state=etat))
    challenge = p.get("code_challenge", "")
    if not 43 <= len(challenge) <= 128 or p.get("code_challenge_method") != "S256":
        return HttpResponseRedirect(
            _avec_parametres(redirect_uri, error="invalid_request", error_description="PKCE (S256) obligatoire.", state=etat)
        )

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not droits.est_administrateur(request.user):  # Claude voit et change toute la bibliothèque (§4.7)
        return _page_erreur(
            request,
            "Relier Claude à Partitions est réservé à l'administrateur. Demandez-lui de le faire depuis son compte.",
            403,
        )

    if request.method == "POST":
        if p.get("decision") != "autoriser":
            return HttpResponseRedirect(_avec_parametres(redirect_uri, error="access_denied", state=etat))
        code = secrets.token_urlsafe(32)
        with transaction.atomic():
            CodeOAuth.objects.create(
                code_hash=empreinte(code),
                client=client,
                utilisateur=request.user,
                redirect_uri=redirect_uri,
                code_challenge=challenge,
                scope=PORTEE,
                expire_le=timezone.now() + DUREE_CODE,
            )
            historique.tracer(
                "autoriser_claude",
                None,
                par=request.user,
                via="web",
                resume=f"Claude ({client.nom or 'appli sans nom'}) autorisé à utiliser Partitions (retour vers {urlsplit(redirect_uri).hostname}).",
            )
        return HttpResponseRedirect(_avec_parametres(redirect_uri, code=code, state=etat))

    hote = urlsplit(redirect_uri).hostname
    return render(
        request,
        "connecteur/oauth/autoriser.html",
        {
            "client": client,
            "hote": hote,
            "local": hote in HOTES_LOCAUX,
            "sans_navigation": True,
            "champs": {k: p.get(k, "") for k in CHAMPS_AUTORISATION},
        },
    )


# --------------------------------------------------------------------------- jetons


def _emettre(jeton, client, utilisateur):
    """Crée (ou renouvelle, en remplaçant les anciens) un couple de jetons."""
    acces, rafraichissement = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    maintenant = timezone.now()
    if jeton is None:
        jeton = JetonOAuth(client=client, utilisateur=utilisateur, scope=PORTEE)
    jeton.acces_hash = empreinte(acces)
    jeton.acces_expire_le = maintenant + DUREE_ACCES
    jeton.rafraichissement_hash = empreinte(rafraichissement)
    jeton.rafraichissement_expire_le = maintenant + DUREE_RAFRAICHISSEMENT
    jeton.save()
    return _sans_cache(
        JsonResponse(
            {
                "access_token": acces,
                "token_type": "Bearer",
                "expires_in": int(DUREE_ACCES.total_seconds()),
                "refresh_token": rafraichissement,
                "scope": PORTEE,
            }
        )
    )


def _consommer_code(valeur, client, maintenant):
    """
    Le code (usage unique) correspondant, encore valable, ou None. Il est rendu expiré dans la même
    transaction (il ne resservira jamais) ; la tâche de nettoyage l'effacera (§3.6 e).
    """
    with transaction.atomic():
        code = CodeOAuth.objects.select_related("utilisateur").filter(code_hash=empreinte(valeur or "")).first()
        if code is None or code.client_id != client.id or code.expire_le <= maintenant:
            return None
        CodeOAuth.objects.filter(pk=code.pk).update(expire_le=maintenant - datetime.timedelta(seconds=1))
    return code


@csrf_exempt
@require_POST
def jeton(request):
    """Échange d'un code (première connexion) ou renouvellement des jetons."""
    p = request.POST
    if request.content_type == "application/json":  # tolérance : la norme demande un formulaire
        try:
            p = json.loads(request.body or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _erreur("invalid_request", "Corps illisible.")
        if not isinstance(p, dict):
            return _erreur("invalid_request", "Un objet JSON est attendu.")
    client_id = str(p.get("client_id") or "")
    client = ClientOAuth.objects.filter(client_id=client_id).first() if client_id else None
    if client_id and not client:
        return _erreur("invalid_client", "Application inconnue.", 401)
    maintenant = timezone.now()
    grant = p.get("grant_type")

    if grant == "authorization_code":
        if not client:
            return _erreur("invalid_request", "client_id manquant.")
        code = _consommer_code(str(p.get("code") or ""), client, maintenant)
        if code is None:
            return _erreur("invalid_grant", "Code inconnu, expiré ou déjà utilisé.")
        verificateur = str(p.get("code_verifier") or "")
        if (
            str(p.get("redirect_uri") or "") != code.redirect_uri
            or not _verificateur_valable(verificateur)
            or not secrets.compare_digest(_pkce(verificateur), code.code_challenge)
            or not droits.est_administrateur(code.utilisateur)
        ):
            return _erreur("invalid_grant", "Code expiré ou invalide.")
        return _emettre(None, client, code.utilisateur)

    if grant == "refresh_token":
        with transaction.atomic():
            j = (
                JetonOAuth.objects.select_related("client", "utilisateur")
                .filter(rafraichissement_hash=empreinte(str(p.get("refresh_token") or "")))
                .first()
            )
            if (
                not j
                or (client and j.client_id != client.id)
                or j.rafraichissement_expire_le < maintenant
                or not droits.est_administrateur(j.utilisateur)
            ):
                return _erreur("invalid_grant", "Jeton de renouvellement invalide : reconnectez le connecteur.")
            return _emettre(j, j.client, j.utilisateur)

    return _erreur("unsupported_grant_type", "Types acceptés : authorization_code, refresh_token.")


# --------------------------------------------------------------------------- contrôle des appels /mcp


def utilisateur_du_jeton(request):
    """(utilisateur, jeton_fourni) : utilisateur None si l'accès est refusé."""
    entete = request.headers.get("Authorization", "")
    if not entete[:7].lower() == "bearer ":
        return None, False
    j = JetonOAuth.objects.select_related("utilisateur").filter(acces_hash=empreinte(entete[7:].strip())).first()
    maintenant = timezone.now()
    # Rôle relu à chaque appel : un compte désactivé ou qui n'est plus administrateur perd l'accès aussitôt.
    if not j or j.acces_expire_le < maintenant or not droits.est_administrateur(j.utilisateur):
        return None, True
    if not j.utilise_le or maintenant - j.utilise_le > datetime.timedelta(minutes=5):
        # JetonOAuth n'est pas un modèle synchronisable : une mise à jour directe est permise.
        JetonOAuth.objects.filter(pk=j.pk).update(utilise_le=maintenant)
    # La connexion qui parle : preparer_envoi y rattache l'adresse d'envoi (connecteur/envois.py).
    j.utilisateur.jeton_claude = j
    return j.utilisateur, True


def refus(request, jeton_fourni):
    """401 qui indique à Claude où se connecter (et, si le jeton a expiré, qu'il doit le renouveler)."""
    r = JsonResponse(
        {
            "error": "invalid_token" if jeton_fourni else "unauthorized",
            "error_description": "Connexion à Partitions nécessaire.",
        },
        status=401,
    )
    entete = f'Bearer resource_metadata="{url_base(request)}/.well-known/oauth-protected-resource/mcp", scope="{PORTEE}"'
    if jeton_fourni:
        entete += ', error="invalid_token"'
    r["WWW-Authenticate"] = entete
    return _sans_cache(r)
