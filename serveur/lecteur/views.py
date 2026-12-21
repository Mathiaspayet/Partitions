"""
Lecteur web (architecture §8.4) : lecture en ligne sur iPad ou ordinateur.

Pages (session obligatoire, sinon redirection vers la connexion) :
- lecteur:partie   /lecteur/parties/<uuid>/   une partie ;
- lecteur:setlist  /lecteur/setlists/<uuid>/  une setlist enchaînée (§12.6).

API JSON (session obligatoire ; jamais de redirection : 401 « session_expiree », §8.2) :
- GET  /lecteur/api/annotations?partie=<uuid>  les annotations d'une partie (format §6.2) ;
- POST /lecteur/api/synchro                     même corps et même réponse que POST /api/v1/synchro
                                                (§6.4), par la même fonction appliquer_changements().

Fichiers (urls_fichiers.py, mêmes règles que l'API) : /fichiers/<sha256>.pdf et
/fichiers/<sha256>/pages/<n>.jpg?largeur=L.

Ressources communes (sans donnée personnelle, comme les fichiers statiques) : les dessins des
symboles (contrats/symboles) et la police des annotations (contrats/polices).
"""
import functools
import json
import logging
import re
import uuid as uuidlib

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import OperationalError
from django.http import FileResponse, Http404, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from bibliotheque import correspondance, echanges, miniatures, revisions
from bibliotheque import http as service
from bibliotheque.models import Annotation, Fichier, Lecture, Oeuvre, Partie, Profil, Setlist

journal = logging.getLogger("partitions.lecteur")

DOSSIER_PDFJS = "lecteur/vendor/pdfjs/"
NOM_SYMBOLE = re.compile(r"^[a-z0-9_]+$")
CHEMIN_SVG = re.compile(r'<path\b[^>]*\bd="([^"]+)"')


# ---------------------------------------------------------------------------
# Réponses JSON et contrôles communs (§8.2)
# ---------------------------------------------------------------------------


def _json(donnees, statut=200):
    reponse = JsonResponse(donnees, status=statut, json_dumps_params={"ensure_ascii": False})
    reponse["Cache-Control"] = "no-store"
    return reponse


def _message(statut, message):
    """Cas hors de la liste fermée (paramètre illisible...) : {"message": "<phrase>"} et le statut."""
    return _json({"message": message}, statut)


def _controle_csrf(request):
    """
    Toute méthode autre que GET exige l'en-tête X-CSRFToken (§8.2), vérifié comme le fait Django.
    Renvoie None si tout va bien, sinon la réponse 403 « csrf_invalide ».
    """
    if getattr(request, "_dont_enforce_csrf_checks", False):
        return None  # client de test de Django sans contrôle CSRF
    if not request.headers.get("X-CSRFToken"):
        return service.reponse_erreur("csrf_invalide")
    refus = CsrfViewMiddleware(lambda requete: None).process_view(request, None, (), {})
    if refus is not None:
        return service.reponse_erreur("csrf_invalide")
    return None


def _occupe(erreur):
    texte = str(erreur).lower()
    return "locked" in texte or "busy" in texte


def api_session(*methodes):
    """
    Décorateur des adresses JSON du lecteur : session (401 « session_expiree », jamais de
    redirection), méthode, puis jeton CSRF (403 « csrf_invalide »). Dans cet ordre : une session
    expirée se signale comme telle même si le jeton CSRF a changé entre-temps.
    Base SQLite occupée trop longtemps → 503 « serveur_occupe ».
    """

    def decorateur(vue):
        @functools.wraps(vue)
        def enveloppe(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return service.reponse_erreur("session_expiree")
            if request.method not in methodes:
                reponse = _message(405, "Cette adresse n'accepte pas cette méthode.")
                reponse["Allow"] = ", ".join(methodes)
                return reponse
            if request.method not in ("GET", "HEAD"):
                refus = _controle_csrf(request)
                if refus is not None:
                    return refus
            try:
                return vue(request, *args, **kwargs)
            except OperationalError as erreur:
                if not _occupe(erreur):
                    raise
                detail = service.numero_detail()
                journal.warning("Base occupée (%s) — détail n° %s", erreur, detail)
                reponse = service.reponse_erreur("serveur_occupe", detail=detail)
                reponse["Retry-After"] = "5"
                return reponse

        # Le contrôle CSRF est fait par l'enveloppe, APRÈS celui de la session.
        return csrf_exempt(enveloppe)

    return decorateur


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


@api_session("GET")
def api_annotations(request):
    """Les annotations (non supprimées) d'une partie, des deux comptes, au format §6.2."""
    try:
        valeur = uuidlib.UUID(request.GET.get("partie", ""))
    except ValueError:
        return _message(400, "Indiquez la partie : ?partie=<uuid>.")
    partie = Partie.objects.filter(uuid=valeur).first()
    if partie is None:
        return _message(404, "Cette partie n'existe pas (ou plus) sur le serveur.")
    # La révision est lue AVANT les objets : tout objet de révision inférieure est déjà visible (§4.0.1).
    revision = revisions.valeur_actuelle()
    annotations = (
        Annotation.objects.select_related(*echanges.LIENS["annotation"])
        .filter(partie=partie, supprime=False)
        .order_by("revision", "id")
    )
    return _json(
        {
            "partie": str(partie.uuid),
            "revision": revision,
            "objets": [echanges.serialiser(annotation) for annotation in annotations],
        }
    )


@api_session("POST")
def api_synchro(request):
    """Exactement POST /api/v1/synchro (§6.4) pour le compte connecté, via « web » (§8.4)."""
    try:
        longueur = int(request.headers.get("Content-Length") or 0)
    except ValueError:
        longueur = 0
    if longueur > echanges.TAILLE_MAX_ENVOI:
        return service.reponse_erreur("requete_trop_grosse")
    corps = request.body
    if len(corps) > echanges.TAILLE_MAX_ENVOI:
        return service.reponse_erreur("requete_trop_grosse")
    try:
        contenu = json.loads(corps.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _message(400, "Le corps de la requête n'est pas du JSON lisible.")
    if not isinstance(contenu, dict) or not isinstance(contenu.get("changements"), list):
        return _message(400, "Le corps doit être {\"horloge_envoi\": …, \"changements\": [...]}.")
    try:
        resultat = echanges.appliquer_changements(
            contenu["changements"],
            utilisateur=request.user,
            appareil=None,
            via="web",
            horloge_envoi=contenu.get("horloge_envoi"),
        )
    except echanges.RequeteTropGrosse:
        return service.reponse_erreur("requete_trop_grosse")
    except ValueError as erreur:
        return _message(400, str(erreur))
    return _json(resultat)


@api_session("GET", "HEAD")
def fichier_pdf(request, sha256):
    """Le PDF (même service Range que l'API des tablettes, §6.1)."""
    return service.servir_fichier(request, sha256)


@api_session("GET", "HEAD")
def miniature_page(request, sha256, page):
    """Miniature JPEG d'une page (0 = première), ?largeur= 200, 400, 800 ou 1600 (400 par défaut)."""
    try:
        largeur = int(request.GET.get("largeur", "400"))
    except ValueError:
        largeur = 0
    if largeur not in miniatures.LARGEURS:
        return _message(400, f"Largeur refusée : choisissez parmi {', '.join(map(str, miniatures.LARGEURS))}.")
    sha256 = sha256.lower()
    if not service.EMPREINTE.match(sha256):
        return service.reponse_erreur("fichier_introuvable")
    try:
        chemin = miniatures.miniature(sha256, int(page), largeur)
    except Fichier.DoesNotExist:
        return service.reponse_erreur("fichier_introuvable")
    except miniatures.PageIntrouvable as erreur:
        return _message(404, str(erreur))
    except Exception:
        fichier = Fichier.objects.filter(sha256=sha256).first()
        if fichier is not None and not fichier.chemin_absolu.exists():
            detail = service.numero_detail()
            journal.warning("Miniature impossible : %s introuvable — détail n° %s", fichier.chemin, detail)
            service._planifier_verification()
            reponse = service.reponse_erreur("fichier_indisponible", detail=detail)
            reponse["Retry-After"] = str(service.RETRY_AFTER_INDISPONIBLE)
            return reponse
        raise
    reponse = FileResponse(open(chemin, "rb"), content_type="image/jpeg")
    reponse["Cache-Control"] = "private, max-age=86400"
    return reponse


# ---------------------------------------------------------------------------
# Ressources communes : symboles et police des annotations (contrats/)
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def dessins_symboles():
    """{nom: [chemins SVG « d »]} lu dans contrats/symboles/*.svg (seule source des dessins, §5.5)."""
    dossier = settings.PARTITIONS_CONTRATS / "symboles"
    dessins = {}
    for chemin in sorted(dossier.glob("*.svg")):
        if NOM_SYMBOLE.match(chemin.stem):
            dessins[chemin.stem] = CHEMIN_SVG.findall(chemin.read_text(encoding="utf-8"))
    return dessins


@require_GET
def symboles(request):
    reponse = JsonResponse({"symboles": dessins_symboles()})
    reponse["Cache-Control"] = "public, max-age=86400"
    return reponse


@require_GET
def police(request):
    reponse = FileResponse(
        open(settings.PARTITIONS_CONTRATS / "polices" / "NotoSans-Regular.ttf", "rb"), content_type="font/ttf"
    )
    reponse["Cache-Control"] = "public, max-age=604800"
    return reponse


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def _profil(utilisateur):
    return Profil.objects.filter(utilisateur=utilisateur).first()


def _comptes():
    return {
        str(profil.uuid): {"nom": profil.nom_affiche, "couleur": profil.couleur}
        for profil in Profil.objects.filter(supprime=False).order_by("id")
    }


def _erreurs():
    """Messages et actions de contrats/erreurs.json, affichés par le lecteur."""
    return {
        code: {"message": entree["message"], "action": entree.get("action", "")}
        for code, entree in service.erreurs_contrat().items()
    }


def partie_lecteur(partie):
    """Ce que le lecteur doit savoir d'une partie (champs de §6.2 utiles à l'affichage)."""
    fichier = partie.fichier
    return {
        "uuid": str(partie.uuid),
        "revision": partie.revision,
        "oeuvre": str(partie.oeuvre.uuid),
        "titre": partie.oeuvre.titre,
        "compositeur": partie.oeuvre.compositeur,
        "libelle": partie.libelle_affiche,
        "sha256": fichier.sha256,
        "taille": fichier.taille,
        "nb_pages": fichier.nb_pages,
        "disponible": fichier.etat == Fichier.Etat.OK,
        "etat_fichier": fichier.etat,
        "pages": partie.pages,
        "ordre_lecture": partie.ordre_lecture,
        "rognage_independant": partie.rognage_independant,
    }


def _lecture(utilisateur, partie):
    """La position de lecture mémorisée (L11), avec l'uuid déterministe de l'objet Lecture."""
    identifiant = Lecture.uuid_pour(utilisateur, partie)
    ligne = Lecture.objects.filter(uuid=identifiant).first()
    return {
        "uuid": str(identifiant),
        "existe": ligne is not None,
        "supprime": bool(ligne and ligne.supprime),
        "revision": ligne.revision if ligne else 0,
        "derniere_position": ligne.derniere_position if ligne else 0,
        "minutage": ligne.minutage if ligne else None,
    }


def _config_commune(request):
    profil = _profil(request.user)
    return {
        "moi": {
            "uuid": str(profil.uuid) if profil else None,
            "nom": profil.nom_affiche if profil else request.user.get_username(),
            "couleur": profil.couleur if profil else "#1F3A5F",
        },
        "comptes": _comptes(),
        "erreurs": _erreurs(),
        "adresses": {
            "annotations": reverse("lecteur:api_annotations"),
            "synchro": reverse("lecteur:api_synchro"),
            "fichier": reverse("fichiers:pdf", args=["0" * 64]).replace("0" * 64, "__SHA__"),
            "symboles": reverse("lecteur:symboles"),
            "police": reverse("lecteur:police"),
            "accueil": reverse("web:accueil"),
            "connexion": reverse("comptes:connexion"),
        },
        "pdfjs": {
            "module": static(DOSSIER_PDFJS + "pdf.min.mjs"),
            "worker": static(DOSSIER_PDFJS + "pdf.worker.min.mjs"),
            "cmaps": static(DOSSIER_PDFJS + "cmaps/"),
            "polices": static(DOSSIER_PDFJS + "standard_fonts/"),
            "wasm": static(DOSSIER_PDFJS + "wasm/"),
            "iccs": static(DOSSIER_PDFJS + "iccs/"),
        },
    }


@login_required
def partie(request, uuid):
    ligne = Partie.objects.select_related("oeuvre", "fichier", "instrument").filter(uuid=uuid, supprime=False).first()
    if ligne is None:
        raise Http404("Cette partie n'existe pas ou est à la corbeille.")
    config = _config_commune(request)
    config.update(
        {
            "mode": "partie",
            "partie": partie_lecteur(ligne),
            "lecture": _lecture(request.user, ligne),
            "retour": reverse("web:oeuvre", args=[ligne.oeuvre.uuid]),
        }
    )
    titre = f"{ligne.oeuvre.titre} – {ligne.libelle_affiche}"
    return render(request, "lecteur/lecteur.html", {"config": config, "titre": titre})


def preparation_setlist(utilisateur, setlist):
    """
    Données de preparerSetlist() (navigation.mjs) : les œuvres citées (absente = purgée), « ma
    partie » de chacune dans le contexte de la formation de la setlist (§7.2), les parties trouvées.
    Les partitions reçues sur une tablette et pas encore rangées ne sont pas lisibles ici.
    """
    elements = setlist.elements if isinstance(setlist.elements, list) else []
    identifiants = set()
    for element in elements:
        if isinstance(element, dict) and element.get("type") == "oeuvre":
            try:
                identifiants.add(uuidlib.UUID(str(element.get("oeuvre"))))
            except ValueError:
                continue
    oeuvres = {}
    ma_partie = {}
    parties = {}
    for oeuvre in Oeuvre.objects.filter(uuid__in=identifiants):
        cle = str(oeuvre.uuid)
        oeuvres[cle] = {"titre": oeuvre.titre, "supprime": oeuvre.supprime}
        if oeuvre.supprime:
            continue
        trouvee = correspondance.ma_partie(utilisateur, oeuvre, setlist.ensemble)
        if trouvee is None:
            ma_partie[cle] = None
        elif trouvee == correspondance.TACET:
            ma_partie[cle] = "tacet"
        else:
            trouvee = Partie.objects.select_related("oeuvre", "fichier", "instrument").get(pk=trouvee.pk)
            ma_partie[cle] = str(trouvee.uuid)
            parties[str(trouvee.uuid)] = partie_lecteur(trouvee)
    return {"oeuvres": oeuvres, "maPartie": ma_partie, "parties": parties, "recues": {}}


@login_required
def setlist(request, uuid):
    ligne = Setlist.objects.select_related("ensemble").filter(uuid=uuid, supprime=False).first()
    if ligne is None:
        raise Http404("Cette setlist n'existe pas ou est à la corbeille.")
    config = _config_commune(request)
    config.update(
        {
            "mode": "setlist",
            "setlist": {
                "uuid": str(ligne.uuid),
                "titre": ligne.titre,
                "date": ligne.date.isoformat() if ligne.date else None,
                "lieu": ligne.lieu,
                "elements": ligne.elements if isinstance(ligne.elements, list) else [],
            },
            "preparation": preparation_setlist(request.user, ligne),
            "retour": reverse("web:setlist", args=[ligne.uuid]),
        }
    )
    return render(request, "lecteur/lecteur.html", {"config": config, "titre": ligne.titre})
