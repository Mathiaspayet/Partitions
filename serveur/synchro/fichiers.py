"""
Service des fichiers (architecture §6.1 et §8.4) : PDF de la bibliothèque, miniatures et APK.

Écrit à la main parce que Django ne gère pas l'en-tête Range. C'est le SEUL service des fichiers :
l'API des tablettes l'appelle après le contrôle du jeton, le lecteur web (lecteur/views.py, adresses
/fichiers/…) après le contrôle de la session. Fonctions réutilisables :

    servir_fichier(request, sha256, pour=compte)          le PDF d'empreinte sha256 (Range, ETag…)
    servir_miniature(request, sha256, page, pour=compte)  JPEG d'une page, ?largeur=200|400|800|1600, ou de son
                                                          titre, ?cadre=titre[&rotation=90][&zone=0-510]
    servir(request, flux, taille, etag, type)     le cœur : un fichier déjà ouvert, avec Range

Un PDF que ce compte ne voit pas (bibliotheque.droits) répond comme un PDF inconnu : 404 « fichier_introuvable ».

Règles (§6.1) :
- Réponse avec Accept-Ranges: bytes, ETag: "<sha256>", Content-Length.
- Une seule plage « bytes=a- », « bytes=a-b » (ou « bytes=-n », les n derniers octets ; espaces
  tolérés) -> 206 avec
  Content-Range: bytes a-b/taille ; plage impossible (a ≥ taille, b < a, nombre illisible) -> 416 avec
  Content-Range: bytes */taille. If-Range différent de l'ETag -> 200 complet. Un en-tête Range d'une
  autre unité, ou à plusieurs plages, est ignoré (200 complet, comme le permet la RFC 9110).
- If-None-Match égal à l'ETag -> 304 (le lecteur web revalide sans tout retélécharger).
- Le serveur lit Fichier.chemin puis ouvre ; s'il ne trouve pas le fichier, il relit la ligne et
  réessaie une fois (le fichier a pu être déplacé entre-temps par le worker) ; toujours introuvable alors
  que la ligne existe -> 503 « fichier_indisponible » avec Retry-After: 300 et une tâche
  « verification » ; 404 « fichier_introuvable » seulement si aucun Fichier n'a cette empreinte.
- Si os.stat donne une taille ou une date différentes de celles mémorisées, l'empreinte est
  recalculée : différente -> 409 « fichier_altere » (historique, état du Fichier pour le tableau de
  bord, et une tâche « verification » la première fois : elle cherche une copie intacte ailleurs) ;
  identique -> la taille et la date mémorisées sont mises à jour.

Ce module ne fait qu'ouvrir des fichiers en lecture : le conteneur « app » voit la bibliothèque en
lecture seule.
"""
import hashlib
import json
import logging
import os
import re
from collections import OrderedDict
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse, StreamingHttpResponse

from bibliotheque import droits, miniatures
from bibliotheque.historique import tracer
from bibliotheque.models import Fichier, Tache
from bibliotheque.taches import planifier

from .erreurs import reponse_erreur, reponse_sans_code

journal = logging.getLogger("partitions.fichiers")

TAILLE_BLOC = 256 * 1024
RETRY_AFTER_INDISPONIBLE = "300"
PRIORITE_VERIFICATION = 3  # comme le bouton « Vérifier » de la page État (§8.3)
TYPE_PDF = "application/pdf"
TYPE_APK = "application/vnd.android.package-archive"

_PLAGE = re.compile(r"^(\d*)-(\d*)$")
EMPREINTE = re.compile(r"^[0-9a-f]{64}$")


class PlageImpossible(ValueError):
    """La plage demandée ne peut pas être servie : 416."""


# ---------------------------------------------------------------------------
# Plages (Range)
# ---------------------------------------------------------------------------


def lire_plage(entete, taille):
    """
    En-tête Range -> (debut, fin) inclus, ou None pour servir le fichier entier.
    Lève PlageImpossible pour une plage d'octets impossible (416).
    """
    if not entete:
        return None
    unite, egal, plages = entete.partition("=")
    if not egal or unite.strip().lower() != "bytes":
        return None  # autre unité : l'en-tête est ignoré
    plages = "".join(plages.split())  # espaces tolérés : « bytes = 1 - 2 »
    if "," in plages:
        return None  # plusieurs plages : on sert le fichier entier
    correspondance = _PLAGE.match(plages)
    if correspondance is None:
        raise PlageImpossible(entete)
    debut_texte, fin_texte = correspondance.groups()
    if not debut_texte:
        # « bytes=-n » : les n derniers octets.
        if not fin_texte or int(fin_texte) == 0 or taille == 0:
            raise PlageImpossible(entete)
        nombre = min(int(fin_texte), taille)
        return taille - nombre, taille - 1
    debut = int(debut_texte)
    fin = int(fin_texte) if fin_texte else taille - 1
    if debut >= taille or fin < debut:
        raise PlageImpossible(entete)
    return debut, min(fin, taille - 1)


def _blocs(flux, debut, longueur):
    """Les octets [debut, debut + longueur[ du fichier, par blocs ; le fichier est fermé à la fin."""
    try:
        flux.seek(debut)
        reste = longueur
        while reste > 0:
            bloc = flux.read(min(TAILLE_BLOC, reste))
            if not bloc:
                break
            reste -= len(bloc)
            yield bloc
    finally:
        flux.close()


def _etag_correspond(entete, etag):
    """If-None-Match : « * », ou une liste d'ETag (faibles acceptés) dont un égale le nôtre."""
    if not entete:
        return False
    if entete.strip() == "*":
        return True
    valeurs = [valeur.strip().removeprefix("W/") for valeur in entete.split(",")]
    return etag in valeurs


def servir(request, flux, taille, etag, type_contenu, *, nom_telechargement=None, cache="private, no-cache"):
    """
    Sert un fichier déjà ouvert (flux binaire) de « taille » octets, avec Range, If-Range,
    If-None-Match et ETag. Le flux est toujours fermé (à la fin de l'envoi, ou tout de suite).
    """
    entetes = {"Accept-Ranges": "bytes", "ETag": etag, "Cache-Control": cache}
    if nom_telechargement:
        entetes["Content-Disposition"] = f'attachment; filename="{nom_telechargement}"'

    if _etag_correspond(request.META.get("HTTP_IF_NONE_MATCH"), etag):
        flux.close()
        reponse = HttpResponse(status=304)
        for nom, valeur in entetes.items():
            reponse[nom] = valeur
        return reponse

    plage = None
    if_range = request.META.get("HTTP_IF_RANGE")
    if if_range is None or if_range.strip() == etag:
        try:
            plage = lire_plage(request.META.get("HTTP_RANGE"), taille)
        except PlageImpossible:
            flux.close()
            reponse = HttpResponse(status=416)
            reponse["Content-Range"] = f"bytes */{taille}"
            for nom, valeur in entetes.items():
                reponse[nom] = valeur
            return reponse

    if plage is None:
        debut, fin, statut = 0, taille - 1, 200
    else:
        debut, fin = plage
        statut = 206
    longueur = max(0, fin - debut + 1)

    if request.method == "HEAD":
        flux.close()
        reponse = HttpResponse(status=statut, content_type=type_contenu)
    else:
        reponse = StreamingHttpResponse(_blocs(flux, debut, longueur), status=statut, content_type=type_contenu)
    reponse["Content-Length"] = str(longueur)
    if statut == 206:
        reponse["Content-Range"] = f"bytes {debut}-{fin}/{taille}"
    for nom, valeur in entetes.items():
        reponse[nom] = valeur
    return reponse


# ---------------------------------------------------------------------------
# PDF de la bibliothèque
# ---------------------------------------------------------------------------


class FichierIntrouvable(Exception):
    """Aucun Fichier n'a cette empreinte (404)."""


class FichierIndisponible(Exception):
    """La ligne existe mais le fichier ne s'ouvre pas (bibliothèque non montée, fichier déplacé) : 503."""


class FichierAltere(Exception):
    """Le fichier sur le disque n'a plus la bonne empreinte (409)."""


# Fichiers déjà trouvés altérés, par (empreinte, taille, date en ns) : on ne recalcule pas l'empreinte
# d'un gros PDF à chaque demande d'une tablette qui réessaie. Mémoire du processus, bornée.
_alteres = OrderedDict()
_ALTERES_MAX = 256


def _empreinte_du_flux(flux):
    flux.seek(0)
    calcul = hashlib.sha256()
    for bloc in iter(lambda: flux.read(1024 * 1024), b""):
        calcul.update(bloc)
    flux.seek(0)
    return calcul.hexdigest()


def _planifier_verification():
    """Une tâche « verification » (sans doublon si une est déjà prévue ou en cours)."""
    deja = Tache.objects.filter(type="verification", etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS]).exists()
    if not deja:
        planifier(
            "verification",
            {"raison": "fichier introuvable, illisible ou altéré au service des fichiers"},
            priorite=PRIORITE_VERIFICATION,
        )


def _noter_altere(fichier):
    """Comme la vérification quotidienne : état « altéré » et une ligne d'historique (une seule fois)."""
    with transaction.atomic():
        actuel = Fichier.objects.filter(pk=fichier.pk).first()
        if actuel is None or actuel.etat == Fichier.Etat.ALTERE:
            return
        actuel.etat = Fichier.Etat.ALTERE
        actuel.save(update_fields=["etat"])
        tracer(
            "fichier_altere",
            actuel,
            par=None,
            via="systeme",
            resume=f"Le fichier « {actuel.chemin} » a changé (empreinte différente).",
            details={"chemin": actuel.chemin, "sha256": actuel.sha256, "constate_par": "service des fichiers"},
        )
        # Le bon PDF est peut-être ailleurs (base restaurée, puis nom repris par un autre PDF) : la
        # vérification le cherche tout de suite, sans attendre 13 h (§10.4).
        _planifier_verification()


def _noter_intact(fichier, etat_disque):
    """Taille ou date changées mais contenu identique : on mémorise la nouvelle taille et la nouvelle date."""
    with transaction.atomic():
        champs = {"taille": etat_disque.st_size, "mtime": etat_disque.st_mtime}
        actuel = Fichier.objects.filter(pk=fichier.pk).first()
        if actuel is None:
            return
        ancien_etat = actuel.etat
        for cle, valeur in champs.items():
            setattr(actuel, cle, valeur)
        noms = list(champs)
        if ancien_etat in (Fichier.Etat.ALTERE, Fichier.Etat.MANQUANT):
            actuel.etat = Fichier.Etat.OK
            noms.append("etat")
        actuel.save(update_fields=noms)
        if "etat" in noms:
            tracer(
                "fichier_retabli",
                actuel,
                par=None,
                via="systeme",
                resume=f"Le fichier « {actuel.chemin} » est de nouveau présent et intact.",
                details={"chemin": actuel.chemin, "sha256": actuel.sha256, "etat_avant": ancien_etat},
            )


def ouvrir_fichier(sha256):
    """
    Ouvre le PDF d'empreinte sha256 en lecture (§6.1). Renvoie (flux, taille, fichier).
    Lève FichierIntrouvable, FichierIndisponible ou FichierAltere.
    """
    fichier = Fichier.objects.filter(sha256=sha256).first()
    if fichier is None:
        raise FichierIntrouvable(sha256)
    flux = None
    for essai in range(2):
        try:
            flux = open(fichier.chemin_absolu, "rb")
            break
        except (FileNotFoundError, NotADirectoryError):
            if essai == 0:
                # Le worker a pu déplacer le fichier (renommage, corbeille) : on relit la ligne.
                fichier = Fichier.objects.filter(sha256=sha256).first()
                if fichier is None:
                    raise FichierIntrouvable(sha256) from None
                continue
            _planifier_verification()
            raise FichierIndisponible(fichier.chemin) from None
        except OSError as erreur:  # droits, partage démonté, disque en erreur
            raise FichierIndisponible(f"{fichier.chemin} : {erreur}") from None

    try:
        etat_disque = os.fstat(flux.fileno())
        if etat_disque.st_size != fichier.taille or etat_disque.st_mtime != fichier.mtime:
            cle = (sha256, etat_disque.st_size, etat_disque.st_mtime_ns)
            if cle in _alteres:
                raise FichierAltere(fichier.chemin)
            if _empreinte_du_flux(flux) != sha256:
                _alteres[cle] = True
                while len(_alteres) > _ALTERES_MAX:
                    _alteres.popitem(last=False)
                _noter_altere(fichier)
                raise FichierAltere(fichier.chemin)
            _noter_intact(fichier, etat_disque)
    except BaseException:
        flux.close()
        raise
    return flux, etat_disque.st_size, fichier


def reponse_probleme_fichier(erreur):
    """La réponse d'erreur (liste fermée) d'une exception de ouvrir_fichier()."""
    if isinstance(erreur, FichierIntrouvable):
        return reponse_erreur("fichier_introuvable", cause=f"aucun Fichier {erreur}")
    if isinstance(erreur, FichierAltere):
        return reponse_erreur("fichier_altere", cause=str(erreur), niveau=logging.WARNING)
    return reponse_erreur(
        "fichier_indisponible",
        cause=str(erreur),
        entetes={"Retry-After": RETRY_AFTER_INDISPONIBLE},
        niveau=logging.WARNING,
    )


def _refus(sha256, pour):
    """404 si l'empreinte est mal formée, ou si « pour » ne voit pas ce PDF ; None si tout va bien."""
    if not EMPREINTE.match(sha256):
        return reponse_erreur("fichier_introuvable", cause=f"empreinte mal formée {sha256[:80]!r}")
    if not droits.visibles(pour, Fichier).filter(sha256=sha256).exists():
        return reponse_erreur("fichier_introuvable", cause=f"Fichier {sha256} inconnu, ou caché à « {pour} »")
    return None


def servir_fichier(request, sha256, *, pour):
    """Le PDF d'empreinte sha256 (§6.1) : 200, 206, 304, 416, ou une erreur JSON 404, 409, 503."""
    sha256 = (sha256 or "").lower()  # le lecteur web accepte aussi les majuscules dans l'adresse
    refus = _refus(sha256, pour)
    if refus is not None:
        return refus
    try:
        flux, taille, _fichier = ouvrir_fichier(sha256)
    except (FichierIntrouvable, FichierIndisponible, FichierAltere) as erreur:
        return reponse_probleme_fichier(erreur)
    return servir(request, flux, taille, f'"{sha256}"', TYPE_PDF)


# ---------------------------------------------------------------------------
# Miniatures
# ---------------------------------------------------------------------------


def _miniature_demandee(parametres, page):
    """
    (nom, fonction(sha256) -> chemin) de la miniature que demande l'adresse : la page entière à ?largeur=, ou le haut de
    la page cadré sur son titre, à l'endroit (?cadre=titre&rotation=90&zone=0-510). Lève ValueError, au message affichable.
    """
    cadre = parametres.get("cadre")
    if cadre is None:
        largeur = parametres.get("largeur", "400")
        if largeur not in map(str, miniatures.LARGEURS):
            choix = ", ".join(map(str, miniatures.LARGEURS))
            raise ValueError(f"Largeur de miniature refusée : choisir parmi {choix} pixels.")
        return f"{page}-{largeur}", lambda sha256: miniatures.miniature(sha256, page, int(largeur))
    if cadre != "titre":
        raise ValueError("Cadre de miniature refusé : le seul connu est « titre ».")
    rotation, zone = miniatures.lire_cadre(parametres.get("rotation", ""), parametres.get("zone", ""))
    return miniatures.nom_titre(page, rotation, zone), lambda sha256: miniatures.miniature_titre(sha256, page, rotation, zone)


def servir_miniature(request, sha256, page, *, pour):
    """
    JPEG de la page « page » (0 = première), calculé une fois puis lu dans le cache (bibliotheque.miniatures) : entière,
    à la largeur ?largeur= (200, 400, 800 ou 1600 ; 400 par défaut), ou son titre, ?cadre=titre (560 × 728).
    """
    sha256, page = (sha256 or "").lower(), int(page)
    refus = _refus(sha256, pour)
    if refus is not None:
        return refus
    try:
        nom, fabriquer = _miniature_demandee(request.GET, page)
    except ValueError as erreur:
        return reponse_sans_code(str(erreur), 400, cause=f"miniature demandée avec {request.GET.urlencode()[:200]!r}")
    try:
        chemin = fabriquer(sha256)
    except Fichier.DoesNotExist:
        return reponse_erreur("fichier_introuvable", cause=f"aucun Fichier {sha256}")
    except miniatures.PageIntrouvable as erreur:
        return reponse_sans_code(str(erreur), 404, cause=f"{sha256} page {page}")
    except (OSError, RuntimeError) as erreur:
        # PDF introuvable ou illisible par PDFium (RuntimeError) : la vérification de la bibliothèque
        # dira s'il a été déplacé ou altéré ; la tablette réessaiera plus tard.
        _planifier_verification()
        return reponse_erreur(
            "fichier_indisponible",
            cause=f"miniature {sha256} page {page} : {type(erreur).__name__} {erreur}",
            entetes={"Retry-After": RETRY_AFTER_INDISPONIBLE},
            niveau=logging.WARNING,
        )
    etag = f'"{sha256}-{nom}"'
    if _etag_correspond(request.META.get("HTTP_IF_NONE_MATCH"), etag):
        reponse = HttpResponse(status=304)
    else:
        reponse = FileResponse(open(chemin, "rb"), content_type="image/jpeg")
    reponse["ETag"] = etag
    # Une miniature ne change jamais pour une empreinte et un nom (page, largeur ou cadre, rotation, zone) donnés.
    reponse["Cache-Control"] = "private, max-age=604800"
    return reponse


# ---------------------------------------------------------------------------
# Application Android (APK produit par la CI, copié dans l'image sous /app/apk)
# ---------------------------------------------------------------------------

NOM_APK = "partitions.apk"
NOM_VERSION = "version.json"
CHAMPS_VERSION = ("version_code", "version_nom", "sha256", "taille")


def dossier_apk():
    """Le dossier de l'APK : réglage PARTITIONS_APK, variable d'environnement, sinon <BASE_DIR>/apk (/app/apk)."""
    reglage = getattr(settings, "PARTITIONS_APK", None) or os.environ.get("PARTITIONS_APK", "").strip()
    return Path(reglage) if reglage else Path(settings.BASE_DIR) / "apk"


def version_apk():
    """
    Le contenu de version.json ({"version_code", "version_nom", "sha256", "taille"}) si l'APK et sa
    description sont là et cohérents, sinon None.
    """
    dossier = dossier_apk()
    try:
        with open(dossier / NOM_VERSION, encoding="utf-8") as flux:
            version = json.load(flux)
        taille = (dossier / NOM_APK).stat().st_size
    except (OSError, ValueError):
        return None
    if not isinstance(version, dict) or any(champ not in version for champ in CHAMPS_VERSION):
        journal.warning("version.json de l'APK incomplet : %s", sorted(version) if isinstance(version, dict) else version)
        return None
    if not isinstance(version["version_code"], int) or not re.fullmatch(r"[0-9a-f]{64}", str(version["sha256"])):
        journal.warning("version.json de l'APK mal formé")
        return None
    if version["taille"] != taille:
        journal.warning("L'APK ne fait pas la taille annoncée par version.json (%s au lieu de %s)", taille, version["taille"])
    return {champ: version[champ] for champ in CHAMPS_VERSION}


def servir_apk(request):
    """L'APK, avec Range (reprise d'un téléchargement coupé) ; ETag = son SHA-256 annoncé."""
    version = version_apk()
    if version is None:
        return reponse_erreur("fichier_introuvable", cause="pas d'APK sur ce serveur")
    try:
        flux = open(dossier_apk() / NOM_APK, "rb")
    except OSError as erreur:
        return reponse_erreur("fichier_introuvable", cause=f"APK illisible : {erreur}")
    taille = os.fstat(flux.fileno()).st_size
    return servir(request, flux, taille, f'"{version["sha256"]}"', TYPE_APK, nom_telechargement=NOM_APK)
