"""
Réponses HTTP partagées par l'API des tablettes (synchro) et le lecteur web (lecteur), architecture §6.1.

- reponse_erreur(code) : la réponse JSON d'une erreur de la liste fermée contrats/erreurs.json,
  {"erreur": "<code>", "message": "<phrase>", "detail": "<n° court>"}, avec son statut HTTP.
- servir_fichier(request, sha256) : le PDF d'empreinte « sha256 », avec les plages d'octets
  (« Range ») que Django ne sait pas servir tout seul.

Écrit par le module lecteur parce que synchro/fichiers.py n'existait pas encore : l'API v1 doit
appeler la même fonction (« même service Range », §8.4).
"""
import functools
import hashlib
import json
import logging
import os
import re
import secrets

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse, JsonResponse

journal = logging.getLogger("partitions.fichiers")

RETRY_AFTER_INDISPONIBLE = 300  # secondes (§6.1)
TAILLE_BLOC = 256 * 1024
EMPREINTE = re.compile(r"^[0-9a-f]{64}$")
# Une seule plage : « bytes=a-b », « bytes=a- » ou « bytes=-n » (les n derniers octets).
PLAGE = re.compile(r"^bytes=(\d*)-(\d*)$")


# ---------------------------------------------------------------------------
# Erreurs de la liste fermée
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def erreurs_contrat():
    """Les erreurs de contrats/erreurs.json, par code : {"statut_http", "message", "action"}."""
    with open(settings.PARTITIONS_CONTRATS / "erreurs.json", encoding="utf-8") as flux:
        contenu = json.load(flux)
    return {entree["code"]: entree for entree in contenu["reponses"] + contenu["par_changement"]}


def numero_detail():
    """Numéro court (4 caractères) affiché à la personne et écrit au journal avec le détail."""
    return secrets.token_hex(2).upper()


def reponse_erreur(code, *, statut=None, message=None, detail=None):
    """
    Réponse JSON d'une erreur de la liste fermée : {"erreur", "message", "detail"}.
    Le statut HTTP et le message viennent de contrats/erreurs.json (sauf s'ils sont donnés).
    """
    entree = erreurs_contrat()[code]  # KeyError : code hors de la liste fermée, c'est une erreur de programmation
    reponse = JsonResponse(
        {
            "erreur": code,
            "message": message or entree["message"],
            "detail": detail or numero_detail(),
        },
        status=statut or entree["statut_http"],
        json_dumps_params={"ensure_ascii": False},
    )
    reponse["Cache-Control"] = "no-store"
    return reponse


# ---------------------------------------------------------------------------
# Service d'un PDF avec plages d'octets (§6.1)
# ---------------------------------------------------------------------------


class _Morceau:
    """Un morceau [debut, debut + longueur[ d'un fichier ouvert, lu par blocs (pour FileResponse)."""

    def __init__(self, fichier, debut, longueur):
        self.fichier = fichier
        self.reste = longueur
        fichier.seek(debut)

    def read(self, taille=-1):
        if self.reste <= 0:
            return b""
        if taille is None or taille < 0 or taille > self.reste:
            taille = self.reste
        bloc = self.fichier.read(taille)
        self.reste -= len(bloc)
        return bloc

    def close(self):
        self.fichier.close()


def lire_plage(entete, taille):
    """
    Lit l'en-tête « Range » pour un fichier de « taille » octets.
    Renvoie None (pas de plage : tout le fichier), (debut, fin) inclusifs, ou lève ValueError
    (plage invalide → 416). Une unité autre que « bytes » est ignorée, comme le veut HTTP.
    """
    if not entete:
        return None
    entete = entete.replace(" ", "").replace("\t", "")
    if not entete.lower().startswith("bytes="):
        return None
    correspondance = PLAGE.match("bytes=" + entete[6:])
    if correspondance is None:
        raise ValueError("plage illisible ou multiple")
    debut, fin = correspondance.groups()
    if debut == "" and fin == "":
        raise ValueError("plage vide")
    if debut == "":
        # Les n derniers octets.
        nombre = int(fin)
        if nombre == 0 or taille == 0:
            raise ValueError("plage vide")
        return max(0, taille - nombre), taille - 1
    debut = int(debut)
    fin = taille - 1 if fin == "" else min(int(fin), taille - 1)
    if debut >= taille or fin < debut:
        raise ValueError("plage hors du fichier")
    return debut, fin


def _planifier_verification():
    """Une tâche « verification » (priorité 3), sans doublon avec une tâche déjà en attente ou en cours."""
    from .models import Tache
    from .taches import planifier

    if not Tache.objects.filter(type="verification", etat__in=(Tache.Etat.ATTENTE, Tache.Etat.EN_COURS)).exists():
        planifier("verification", priorite=3)


def _noter_altere(fichier):
    """Fichier.etat = altere, avec sa ligne d'historique (une seule fois : comme la vérification)."""
    from .historique import tracer
    from .models import Fichier

    with transaction.atomic():
        ligne = Fichier.objects.select_for_update().filter(pk=fichier.pk).first()
        if ligne is None or ligne.etat == Fichier.Etat.ALTERE:
            return
        ligne.etat = Fichier.Etat.ALTERE
        ligne.save(update_fields=["etat"])
        tracer(
            "fichier_altere",
            ligne,
            par=None,
            via="systeme",
            resume=f"Le fichier « {ligne.chemin} » a changé (empreinte différente).",
            details={"chemin": ligne.chemin, "sha256": ligne.sha256},
        )


def _noter_date(fichier, etat_disque):
    """Même contenu, autre date (copie, restauration) : on retient la nouvelle date et la taille."""
    from .models import Fichier

    with transaction.atomic():
        ligne = Fichier.objects.filter(pk=fichier.pk).first()
        if ligne is None:
            return
        ligne.mtime = etat_disque.st_mtime
        ligne.taille = etat_disque.st_size
        ligne.save(update_fields=["mtime", "taille"])


def _empreinte_flux(flux):
    calcul = hashlib.sha256()
    flux.seek(0)
    for bloc in iter(lambda: flux.read(1024 * 1024), b""):
        calcul.update(bloc)
    flux.seek(0)
    return calcul.hexdigest()


def _ouvrir(fichier):
    """Ouvre le PDF d'un Fichier ; sur FileNotFoundError, relit la ligne et réessaie une fois."""
    from .models import Fichier

    for essai in range(2):
        try:
            return fichier, open(fichier.chemin_absolu, "rb")
        except (FileNotFoundError, NotADirectoryError):
            if essai == 1:
                raise
            fichier = Fichier.objects.filter(pk=fichier.pk).first()
            if fichier is None:
                return None, None
    raise AssertionError("inatteignable")


def servir_fichier(request, sha256, *, content_type="application/pdf"):
    """
    Le fichier de la bibliothèque d'empreinte « sha256 » (§6.1) :
    - 200 complet, ou 206 pour une plage unique (« Range »), « If-Range » respecté ;
    - 416 pour une plage invalide (« Content-Range: bytes */taille ») ;
    - 404 « fichier_introuvable » si aucun Fichier n'a cette empreinte ;
    - 503 « fichier_indisponible » (Retry-After: 300, tâche « verification ») si le fichier manque sur le disque ;
    - 409 « fichier_altere » si son contenu a changé (inscrit dans l'historique et au tableau de bord).
    Aucune lecture de fichier n'a lieu dans une transaction (§4.0.2).
    """
    from .models import Fichier

    sha256 = (sha256 or "").lower()
    if not EMPREINTE.match(sha256):
        return reponse_erreur("fichier_introuvable")
    fichier = Fichier.objects.filter(sha256=sha256).first()
    if fichier is None:
        return reponse_erreur("fichier_introuvable")
    try:
        fichier, flux = _ouvrir(fichier)
    except OSError as erreur:
        detail = numero_detail()
        journal.warning("Fichier %s introuvable sur le disque (%s) — détail n° %s", sha256, erreur, detail)
        _planifier_verification()
        reponse = reponse_erreur("fichier_indisponible", detail=detail)
        reponse["Retry-After"] = str(RETRY_AFTER_INDISPONIBLE)
        return reponse
    if fichier is None:  # la ligne a disparu entre-temps
        return reponse_erreur("fichier_introuvable")

    try:
        etat_disque = os.fstat(flux.fileno())
        if etat_disque.st_size != fichier.taille or etat_disque.st_mtime != fichier.mtime:
            # Taille ou date différentes : on recalcule l'empreinte avant de servir quoi que ce soit.
            if _empreinte_flux(flux) != fichier.sha256:
                flux.close()
                _noter_altere(fichier)
                detail = numero_detail()
                journal.error("Fichier altéré : %s (%s) — détail n° %s", fichier.chemin, sha256, detail)
                return reponse_erreur("fichier_altere", detail=detail)
            _noter_date(fichier, etat_disque)
        taille = etat_disque.st_size
    except Exception:
        flux.close()
        raise

    etiquette = f'"{fichier.sha256}"'
    plage_demandee = request.headers.get("Range")
    si_plage = request.headers.get("If-Range")
    if plage_demandee and si_plage is not None and si_plage.strip() != etiquette:
        plage_demandee = None  # le client a une autre version : on renvoie tout le fichier
    if not plage_demandee and _etiquette_connue(request.headers.get("If-None-Match"), etiquette):
        flux.close()
        reponse = HttpResponse(status=304)
        _entetes_communs(reponse, etiquette)
        return reponse
    try:
        plage = lire_plage(plage_demandee, taille)
    except ValueError:
        flux.close()
        reponse = HttpResponse(status=416)
        reponse["Content-Range"] = f"bytes */{taille}"
        _entetes_communs(reponse, etiquette)
        return reponse

    if plage is None:
        debut, fin, statut = 0, taille - 1, 200
    else:
        (debut, fin), statut = plage, 206
    longueur = max(0, fin - debut + 1)
    reponse = FileResponse(_Morceau(flux, debut, longueur), status=statut, content_type=content_type)
    reponse["Content-Length"] = str(longueur)
    if statut == 206:
        reponse["Content-Range"] = f"bytes {debut}-{fin}/{taille}"
    _entetes_communs(reponse, etiquette)
    return reponse


def _etiquette_connue(entete, etiquette):
    if not entete:
        return False
    valeurs = [valeur.strip().removeprefix("W/") for valeur in entete.split(",")]
    return "*" in valeurs or etiquette in valeurs


def _entetes_communs(reponse, etiquette):
    reponse["Accept-Ranges"] = "bytes"
    reponse["ETag"] = etiquette
    # Le contenu ne change jamais pour une empreinte donnée ; « private » : jamais dans un cache partagé.
    reponse["Cache-Control"] = "private, max-age=86400"
