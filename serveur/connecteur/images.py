"""
Images et texte des pages montrés à Claude (architecture §14 : voir_entetes, voir_page,
lire_texte_page).

Tout est calculé dans le conteneur « app », qui lit la bibliothèque sans jamais y écrire : les
résultats vont dans le cache jetable <DONNEES>/cache/ (§3.6 b), écrits à côté puis mis en place par
un lien (jamais de remplacement d'un fichier existant) :

    cache/entetes/<sha256>/<page>-r<rotation>-h<hauteur>.jpg   bande d'en-tête (1000 px, 60 Ko au plus)
    cache/textes/<sha256>/<page>-r<rotation>.json             texte d'une page lu par OCR pleine page

« sha256 » est l'empreinte du PDF lu : le PDF analysé d'un import (l'original, ou sa conversion
rangée à côté), ou le Fichier d'une partie. Les tailles sont bornées pour ne pas encombrer la
conversation : Claude n'a besoin que de lire l'en-tête et de reconnaître la page.
"""
import io
import json
import os
import secrets
from pathlib import Path

from django.conf import settings

from bibliotheque import fichiers, miniatures

LARGEUR_ENTETE = 1000
QUALITE_ENTETE = 70
OCTETS_MAX_ENTETE = 60 * 1024
LARGEURS_PAGE = (200, 400, 800, 1600)
OCTETS_MAX_PAGE = 300 * 1024
# 150 ppp suffisent pour lire titres, étiquettes et paroles ; au-delà, Tesseract passe surtout son
# temps sur les portées (deux à quatre fois plus long, au risque de dépasser son délai de 30 s).
PPP_OCR_PAGE = 150
PIXELS_MAX_OCR = 3_000_000
LONGUEUR_MAX_TEXTE = 8000


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


def dossier_cache(nom):
    return Path(settings.PARTITIONS_DONNEES) / "cache" / nom


def _mettre_en_place(cible, contenu):
    """Écrit « contenu » (octets) dans « cible » sans jamais remplacer un fichier déjà là."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    temporaire = cible.parent / f".{cible.stem}.{secrets.token_hex(4)}.tmp"
    try:
        with open(temporaire, "xb") as flux:
            flux.write(contenu)
        try:
            os.link(temporaire, cible)
        except FileExistsError:
            pass  # calculé en même temps par une autre requête : même contenu
    finally:
        if temporaire.exists():
            fichiers.supprimer_technique(temporaire)


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------


def _image_tournee(chemin_pdf, page, largeur, rotation):
    """La page rendue (RVB), tournée dans le sens horaire de « rotation » pour se lire à l'endroit."""
    image = miniatures.rendre_page(chemin_pdf, page, largeur)
    if rotation in (90, 180, 270):
        image = image.rotate(-rotation, expand=True)
        if image.width != largeur:
            image = image.resize((largeur, max(1, round(image.height * largeur / image.width))))
    return image


def jpeg_borne(image, *, qualite, octets_max, largeur_min=400):
    """
    JPEG en niveaux de gris (les partitions sont en noir et blanc) d'au plus « octets_max » octets :
    la qualité baisse d'abord, puis la largeur, jusqu'à tenir.
    """
    image = image.convert("L")
    qualites = [q for q in (qualite, 60, 50, 40, 30) if q <= qualite]
    while True:
        for q in qualites:
            tampon = io.BytesIO()
            image.save(tampon, "JPEG", quality=q, optimize=True)
            if tampon.tell() <= octets_max:
                return tampon.getvalue()
        if image.width <= largeur_min:
            return tampon.getvalue()  # dernier recours : la plus petite obtenue
        nouvelle = max(largeur_min, int(image.width * 0.8))
        image = image.resize((nouvelle, max(1, round(image.height * nouvelle / image.width))))


def bande_entete(chemin_pdf, sha256, page, *, rotation=0, hauteur=0.2):
    """
    JPEG (octets) de la bande d'en-tête de la page « page » (0 = première) : le haut de la page
    tournée à l'endroit, sur « hauteur » (fraction de la page). Calculé une fois, puis lu dans le cache.
    """
    hauteur = max(0.05, min(1.0, float(hauteur)))
    cible = dossier_cache("entetes") / sha256 / f"{int(page)}-r{int(rotation)}-h{round(hauteur * 100)}.jpg"
    if cible.exists():
        return cible.read_bytes()
    image = _image_tournee(chemin_pdf, page, LARGEUR_ENTETE, rotation)
    bande = image.crop((0, 0, image.width, max(1, round(image.height * hauteur))))
    contenu = jpeg_borne(bande, qualite=QUALITE_ENTETE, octets_max=OCTETS_MAX_ENTETE)
    _mettre_en_place(cible, contenu)
    return contenu


def page_entiere(chemin_pdf, page, largeur, *, rotation=0, chemin_cache=None):
    """
    JPEG (octets) d'une page entière, réduite à « largeur » pixels et bornée à OCTETS_MAX_PAGE.
    chemin_cache : JPEG déjà calculé (miniatures de la bibliothèque ou de la page de vérification).
    """
    if largeur not in LARGEURS_PAGE:
        raise ValueError(f"Largeur {largeur} refusée : choisir parmi {', '.join(map(str, LARGEURS_PAGE))}.")
    if chemin_cache is not None and Path(chemin_cache).exists():
        contenu = Path(chemin_cache).read_bytes()
        if len(contenu) <= OCTETS_MAX_PAGE:
            return contenu
        from PIL import Image

        image = Image.open(io.BytesIO(contenu))
        image.load()
    else:
        image = _image_tournee(chemin_pdf, page, largeur, rotation)
    return jpeg_borne(image, qualite=75, octets_max=OCTETS_MAX_PAGE, largeur_min=min(400, largeur))


# ---------------------------------------------------------------------------
# Texte d'une page (OCR pleine page, à la demande)
# ---------------------------------------------------------------------------


class TexteIndisponible(Exception):
    """L'OCR n'a pas pu lire la page (Tesseract absent, délai dépassé)."""


def texte_ocr(chemin_pdf, sha256, page, *, rotation=0):
    """
    Texte d'une page entière lu par Tesseract (« source_texte » : « ocr_page »), ligne par ligne, avec
    la confiance moyenne. Calculé une fois puis lu dans le cache. Lève TexteIndisponible.
    """
    cible = dossier_cache("textes") / sha256 / f"{int(page)}-r{int(rotation)}.json"
    if cible.exists():
        try:
            return json.loads(cible.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass  # cache abîmé : on relit la page
    from importation import ocr

    if not ocr.tesseract_disponible():
        raise TexteIndisponible("Tesseract (lecture du texte des scans) n'est pas installé sur ce serveur.")
    largeur = _largeur_ocr(chemin_pdf, page)
    image = _image_tournee(chemin_pdf, page, largeur, rotation).convert("L")
    try:
        lignes = ocr.lire_image(image)
    except ocr.OcrIndisponible as erreur:
        raise TexteIndisponible(str(erreur)) from erreur
    if lignes is None:
        raise TexteIndisponible("La lecture de la page a pris trop de temps ou a échoué : réessayer plus tard.")
    textes = [" ".join(mot["texte"] for mot in ligne["mots"]) for ligne in lignes]
    confiances = [ligne["confiance"] for ligne in lignes]
    resultat = {
        "source_texte": "ocr_page",
        "texte": "\n".join(textes)[:LONGUEUR_MAX_TEXTE],
        "lignes": len(textes),
        "confiance_moyenne": round(sum(confiances) / len(confiances), 2) if confiances else None,
    }
    _mettre_en_place(cible, json.dumps(resultat, ensure_ascii=False).encode("utf-8"))
    return resultat


def _largeur_ocr(chemin_pdf, page):
    """Largeur en pixels qui donne environ PPP_OCR_PAGE (plafonnée pour les très grandes pages)."""
    import pypdfium2 as pdfium

    with miniatures._verrou_pdfium:  # PDFium n'aime pas les appels simultanés (gunicorn « gthread »)
        document = pdfium.PdfDocument(str(chemin_pdf))
        try:
            if not 0 <= page < len(document):
                raise miniatures.PageIntrouvable(f"Ce PDF a {len(document)} page(s) : la page {page + 1} n'existe pas.")
            objet_page = document[page]
            try:
                largeur_points, hauteur_points = objet_page.get_size()
            finally:
                objet_page.close()
        finally:
            document.close()
    largeur = round(largeur_points / 72 * PPP_OCR_PAGE)
    # Au plus PIXELS_MAX_OCR pixels (une page A3 est réduite) : l'OCR reste sous son délai.
    if largeur_points and hauteur_points and largeur * largeur * hauteur_points / largeur_points > PIXELS_MAX_OCR:
        largeur = int((PIXELS_MAX_OCR * largeur_points / hauteur_points) ** 0.5)
    return max(200, largeur)
