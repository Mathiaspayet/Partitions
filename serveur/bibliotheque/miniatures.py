"""
Miniatures des pages (architecture §9) : image JPEG d'une page d'un PDF de la bibliothèque, rendue
par pypdfium2 (même moteur PDFium qu'Android) et gardée en cache :

    <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-<largeur>.jpg

Le cache est jetable (§3.6 b) : on peut l'effacer, il se reconstruit à la demande.
"""
import os
import tempfile
import threading
from pathlib import Path

from django.conf import settings

LARGEURS = (200, 400, 800, 1600)
QUALITE_JPEG = 82

# PDFium n'aime pas être appelé par plusieurs fils d'exécution à la fois (gunicorn « gthread »).
_verrou_pdfium = threading.Lock()


class PageIntrouvable(ValueError):
    """La page demandée n'existe pas dans ce PDF."""


def dossier_cache():
    return Path(settings.PARTITIONS_DONNEES) / "cache" / "miniatures"


def chemin_cache(sha256, page, largeur):
    return dossier_cache() / sha256[:2] / sha256 / f"{int(page)}-{int(largeur)}.jpg"


def rendre_page(chemin_pdf, page, largeur):
    """Image PIL (RVB) de la page « page » (0 = première), « largeur » pixels de large."""
    import pypdfium2 as pdfium

    with _verrou_pdfium:
        document = pdfium.PdfDocument(str(chemin_pdf))
        try:
            if not 0 <= page < len(document):
                raise PageIntrouvable(f"Ce PDF a {len(document)} page(s) : la page {page + 1} n'existe pas.")
            objet_page = document[page]
            try:
                largeur_points, _hauteur_points = objet_page.get_size()
                echelle = largeur / largeur_points if largeur_points else 1
                bitmap = objet_page.render(scale=echelle, fill_color=(255, 255, 255, 255))
                image = bitmap.to_pil().convert("RGB")
            finally:
                objet_page.close()
        finally:
            document.close()
    if image.width != largeur:
        hauteur = max(1, round(image.height * largeur / image.width))
        image = image.resize((largeur, hauteur))
    return image


def miniature(sha256, page, largeur):
    """
    Chemin du JPEG de la page « page » (0 = première) du Fichier d'empreinte « sha256 », à la
    largeur demandée (200, 400, 800 ou 1600). Calculé une fois, puis lu dans le cache.
    Lève Fichier.DoesNotExist (empreinte inconnue), PageIntrouvable, ValueError (largeur).
    """
    from .models import Fichier

    largeur = int(largeur)
    page = int(page)
    if largeur not in LARGEURS:
        raise ValueError(f"Largeur {largeur} refusée : choisir parmi {', '.join(map(str, LARGEURS))}.")
    if page < 0:
        raise PageIntrouvable("Les pages sont numérotées à partir de 0.")
    cible = chemin_cache(sha256, page, largeur)
    if cible.exists():
        return cible
    fichier = Fichier.objects.get(sha256=sha256)
    image = rendre_page(fichier.chemin_absolu, page, largeur)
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
