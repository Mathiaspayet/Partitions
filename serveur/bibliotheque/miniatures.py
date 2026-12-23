"""
Miniatures des pages (architecture §9) : image JPEG d'une page d'un PDF de la bibliothèque, rendue
par pypdfium2 (même moteur PDFium qu'Android) et gardée en cache :

    <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-<largeur>.jpg              la page entière
    <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-titre[-r90][-z0-510].jpg   le haut de la page, sur toute sa
                                                                                largeur imprimée (bibliotheque.cadrage)

Le cache est jetable (§3.6 b) : on peut l'effacer, il se reconstruit à la demande.
"""
import os
import re
import tempfile
import threading
from pathlib import Path

from django.conf import settings
from PIL import Image

LARGEURS = (200, 400, 800, 1600)
QUALITE_JPEG = 82
ROTATIONS = (0, 90, 180, 270)
ZONE_MIN = 100  # millièmes : une bande plus étroite ne montrerait rien
ZONE_PAS = 10  # et peu de zones différentes par page : chacune est un fichier du cache
_ZONE = re.compile(r"^([0-9]{1,4})-([0-9]{1,4})$")
COTE_MAX = 4000  # px : une page démesurée (partition déroulée, plan) est rendue moins fine

# PDFium n'aime pas être appelé par plusieurs fils d'exécution à la fois (gunicorn « gthread »).
_verrou_pdfium = threading.Lock()


class PageIntrouvable(ValueError):
    """La page demandée n'existe pas dans ce PDF."""


def dossier_cache():
    return Path(settings.PARTITIONS_DONNEES) / "cache" / "miniatures"


def chemin_cache(sha256, page, largeur):
    return dossier_cache() / sha256[:2] / sha256 / f"{int(page)}-{int(largeur)}.jpg"


def nom_titre(page, rotation=0, zone=None):
    """Le nom, sans extension, d'une miniature « titre » : « 0-titre », « 0-titre-r90 », « 2-titre-z0-510 »."""
    nom = f"{int(page)}-titre"
    if rotation:
        nom += f"-r{int(rotation)}"
    if zone is not None:
        nom += "-z{}-{}".format(*zone)
    return nom


def lire_cadre(rotation="", zone=""):
    """
    (rotation, zone) lus dans une adresse : « 90 » et « 0-510 », vides pour une page droite et entière. zone : la partie de
    la page à montrer, en millièmes de sa largeur une fois à l'endroit, depuis l'un de ses bords et de dix en dix ; None
    pour toute la page. Lève ValueError.
    """
    if rotation not in ("", *map(str, ROTATIONS)):
        raise ValueError(f"Rotation {rotation[:20]!r} refusée : choisir parmi {', '.join(map(str, ROTATIONS))}.")
    if not zone:
        return int(rotation or 0), None
    bornes = _ZONE.match(zone)
    debut, fin = map(int, bornes.groups()) if bornes else (0, 0)
    if fin - debut < ZONE_MIN or fin > 1000 or (debut and fin < 1000) or debut % ZONE_PAS or fin % ZONE_PAS:
        raise ValueError(f"Zone {zone[:20]!r} refusée : écrire un côté de la page, comme « 0-510 » ou « 490-1000 ».")
    return int(rotation or 0), None if (debut, fin) == (0, 1000) else (debut, fin)


def premiere_page(pages, ordre_lecture=None):
    """
    (page, rotation) de la première page que montre une partie, d'après Partie.pages et Partie.ordre_lecture (§5.3).
    Une donnée absente ou illisible ne gêne pas : page 0, à l'endroit.
    """
    page = ordre_lecture[0] if isinstance(ordre_lecture, list) and ordre_lecture else 0
    if not isinstance(page, int) or page < 0:
        page = 0
    reglages = pages[page] if isinstance(pages, list) and page < len(pages) else None
    rotation = reglages.get("rotation") if isinstance(reglages, dict) else 0
    return page, int(rotation) if rotation in ROTATIONS else 0


def rendre_page(chemin_pdf, page, largeur):
    """Image PIL (RVB) de la page « page » (0 = première), « largeur » pixels de large."""
    image = _rendre(chemin_pdf, page, lambda large, _haut: largeur / large)
    if image.width != largeur:
        hauteur = max(1, round(image.height * largeur / image.width))
        image = image.resize((largeur, hauteur))
    return image


def _rendre(chemin_pdf, page, echelle):
    """Image PIL (RVB) de la page ; echelle(largeur, hauteur de la page en points) -> pixels par point."""
    import pypdfium2 as pdfium

    with _verrou_pdfium:
        document = pdfium.PdfDocument(str(chemin_pdf))
        try:
            if not 0 <= page < len(document):
                raise PageIntrouvable(f"Ce PDF a {len(document)} page(s) : la page {page + 1} n'existe pas.")
            objet_page = document[page]
            try:
                large, haut = objet_page.get_size()
                bitmap = objet_page.render(scale=echelle(large, haut) if large and haut else 1, fill_color=(255, 255, 255, 255))
                return bitmap.to_pil().convert("RGB")
            finally:
                objet_page.close()
        finally:
            document.close()


def rendre_titre(chemin_pdf, page, rotation=0, zone=None):
    """Image PIL (niveaux de gris, cadrage.TAILLE) : le haut de la page tournée, du titre aux premières portées."""
    from . import cadrage  # chargé au premier usage : numpy et scipy ne servent pas aux autres pages du site

    image = _rendre(chemin_pdf, page, lambda *cotes: min(cadrage.PETIT_COTE_RENDU / min(cotes), COTE_MAX / max(cotes)))
    if rotation:  # dans le sens horaire (§5.3) ; Pillow tourne dans l'autre
        image = image.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[rotation])
    if zone is not None:
        image = image.crop((round(image.width * zone[0] / 1000), 0, max(1, round(image.width * zone[1] / 1000)), image.height))
    return cadrage.image_titre(image)


def miniature(sha256, page, largeur):
    """
    Chemin du JPEG de la page « page » (0 = première) du Fichier d'empreinte « sha256 », à la
    largeur demandée (200, 400, 800 ou 1600). Calculé une fois, puis lu dans le cache.
    Lève Fichier.DoesNotExist (empreinte inconnue), PageIntrouvable, ValueError (largeur).
    """
    largeur = int(largeur)
    page = int(page)
    if largeur not in LARGEURS:
        raise ValueError(f"Largeur {largeur} refusée : choisir parmi {', '.join(map(str, LARGEURS))}.")
    if page < 0:
        raise PageIntrouvable("Les pages sont numérotées à partir de 0.")
    return _en_cache(chemin_cache(sha256, page, largeur), sha256, lambda chemin: rendre_page(chemin, page, largeur))


def miniature_titre(sha256, page, rotation=0, zone=None):
    """
    Chemin du JPEG « titre » (560 × 728) de cette page à l'endroit : toute sa largeur imprimée, à partir de son titre.
    rotation et zone : voir lire_cadre(). Calculé une fois, puis lu dans le cache. Lève Fichier.DoesNotExist et PageIntrouvable.
    """
    page = int(page)
    if page < 0:
        raise PageIntrouvable("Les pages sont numérotées à partir de 0.")
    cible = dossier_cache() / sha256[:2] / sha256 / f"{nom_titre(page, rotation, zone)}.jpg"
    return _en_cache(cible, sha256, lambda chemin: rendre_titre(chemin, page, rotation, zone))


def _en_cache(cible, sha256, rendre):
    """Le JPEG « cible », fabriqué par rendre(chemin du PDF) s'il n'est pas déjà dans le cache."""
    from .models import Fichier

    if cible.exists():
        return cible
    image = rendre(Fichier.objects.get(sha256=sha256).chemin_absolu)
    cible.parent.mkdir(parents=True, exist_ok=True)
    # Écrit à côté puis mis en place d'un coup : une lecture simultanée ne voit jamais un JPEG à moitié écrit.
    descripteur, temporaire = tempfile.mkstemp(dir=cible.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(descripteur, "wb") as flux:
            image.save(flux, "JPEG", quality=QUALITE_JPEG, optimize=True, progressive=True)
        os.replace(temporaire, cible)  # cache (pas la bibliothèque) : remplacement permis
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
    return cible
