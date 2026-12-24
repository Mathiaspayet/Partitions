"""
Miniatures des pages (architecture §9) : image JPEG d'une page d'un PDF de la bibliothèque, rendue
par pypdfium2 (même moteur PDFium qu'Android) et gardée en cache :

    <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-<largeur>.jpg              la page entière
    <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-titre[-r90][-z0-510].jpg   le haut de la page, sur toute sa
                                                                                largeur imprimée (bibliotheque.cadrage)

Le cache est jetable (§3.6 b) : on peut l'effacer, il se reconstruit à la demande. Le worker fabrique d'avance les
« titres » que montrent les listes (tâche « miniatures », §10.1) : une page de vignettes n'attend pas.
"""
import logging
import os
import re
import tempfile
import threading
import time
from functools import partial
from pathlib import Path

from django.conf import settings
from django.db.models import Max
from PIL import Image

from . import fichiers, taches

journal = logging.getLogger("partitions.miniatures")

LARGEURS = (200, 400, 800, 1600)
QUALITE_JPEG = 82
ROTATIONS = (0, 90, 180, 270)
ZONE_MIN = 100  # millièmes : une bande plus étroite ne montrerait rien
ZONE_PAS = 10  # et peu de zones différentes par page : chacune est un fichier du cache
_ZONE = re.compile(r"^([0-9]{1,4})-([0-9]{1,4})$")
COTE_MAX = 4000  # px : une page démesurée (partition déroulée, plan) est rendue moins fine

# PDFium n'aime pas être appelé par plusieurs fils d'exécution à la fois (gunicorn « gthread »).
_verrou_pdfium = threading.Lock()

# D'avance, par le worker (voir preparer).
PRIORITE = 1  # après tout le reste, nettoyage compris
DUREE_LOT = 20  # s : puis les tâches du jour et le dossier de dépôt ont leur tour
ESSAIS_MAX = 2  # un seul essai condamnerait la page en cours quand le NAS s'est éteint
AGE_A_RAJEUNIR = 7 * 86400  # s : bien avant les 30 jours du nettoyage


class PageIntrouvable(ValueError):
    """La page demandée n'existe pas dans ce PDF."""


def dossier_cache():
    return Path(settings.PARTITIONS_DONNEES) / "cache" / "miniatures"


def chemin_cache(sha256, page, largeur):
    return dossier_cache() / sha256[:2] / sha256 / f"{int(page)}-{int(largeur)}.jpg"


def chemin_titre(sha256, page, rotation=0, zone=None):
    return dossier_cache() / sha256[:2] / sha256 / f"{nom_titre(page, rotation, zone)}.jpg"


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
    return _en_cache(chemin_titre(sha256, page, rotation, zone), sha256, lambda chemin: rendre_titre(chemin, page, rotation, zone))


def _en_cache(cible, sha256, rendre):
    """Le JPEG « cible », fabriqué par rendre(chemin du PDF) s'il n'est pas déjà dans le cache."""
    from .models import Fichier

    if _faite_le(cible) is not None:
        return cible
    image = rendre(Fichier.objects.get(sha256=sha256).chemin_absolu)
    cible.parent.mkdir(parents=True, exist_ok=True)
    # Écrit à côté puis mis en place d'un coup : une lecture simultanée ne voit jamais un JPEG à moitié écrit, et l'app et
    # le worker peuvent fabriquer la même en même temps (la seconde remplace la première, identique). Chacun relit ce que
    # l'autre a écrit : les deux conteneurs tournent sous le même compte (§11.2).
    descripteur, temporaire = tempfile.mkstemp(dir=cible.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(descripteur, "wb") as flux:
            image.save(flux, "JPEG", quality=QUALITE_JPEG, optimize=True, progressive=True)
        os.replace(temporaire, cible)  # cache (pas la bibliothèque) : remplacement permis
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
    return cible


def _faite_le(cible):
    """La date de l'image (os.stat), ou None si elle n'est pas là, ou vide (coupure de courant juste après l'écriture)."""
    try:
        etat = os.stat(cible)
    except FileNotFoundError:
        return None
    return etat.st_mtime if etat.st_size else None


# ---------------------------------------------------------------------------
# D'avance, par le worker (§10.1)
# ---------------------------------------------------------------------------


def _montrees(depuis=0):
    """
    {chemin dans le cache: fonction qui la fabrique} de chaque miniature que montrent les listes du site et de l'appli :
    le « titre » de chaque partie changée après cette révision, les dernières d'abord (l'import qu'on vient de valider).
    Les pages entières ({% vignette %}) ne servent plus qu'une à la fois : à la demande.
    """
    from .models import Fichier, Partie

    parties = Partie.objets_actifs.filter(
        revision__gt=depuis, remplacee_par=None, oeuvre__supprime=False, fichier__etat=Fichier.Etat.OK
    ).order_by("-revision")
    montrees = {}
    for sha256, pages, ordre in parties.values_list("fichier__sha256", "pages", "ordre_lecture"):
        page, rotation = premiere_page(pages, ordre)
        montrees[chemin_titre(sha256, page, rotation)] = partial(miniature_titre, sha256, page, rotation)
    return montrees


def _temoin(chemin):
    """Le fichier qui compte les essais ratés de cette miniature : un octet par essai. Le nettoyage l'oublie après 30 jours."""
    return chemin.with_name(f".{chemin.stem}.essais")


def _manquantes(depuis=0):
    """
    [(chemin, fonction)] des miniatures à fabriquer, sans celles qui ont déjà échoué ESSAIS_MAX fois ; un second essai
    passe après toutes les autres. Rajeunit en passant celles qui servent encore : le nettoyage (§3.6 b) efface ce qui n'a
    ni été lu ni écrit depuis 30 jours, et un volume du NAS ne note pas toujours les lectures.
    """
    vieilles = time.time() - AGE_A_RAJEUNIR
    jamais_essayees, deja_essayees = [], []
    for chemin, fabriquer in _montrees(depuis).items():
        date = _faite_le(chemin)
        if date is not None:
            if date < vieilles:
                os.utime(chemin)
            continue
        temoin = _temoin(chemin)
        essais = os.stat(temoin).st_size if temoin.exists() else 0
        if essais < ESSAIS_MAX:
            (deja_essayees if essais else jamais_essayees).append((chemin, fabriquer))
    return jamais_essayees + deja_essayees


def _essayer(chemin, fabriquer):
    """
    Fabrique cette miniature. Vrai si elle est là ; une page impossible est notée et n'arrête rien. Une erreur du disque
    (plein, en panne) n'est la faute d'aucun PDF : elle fait échouer la tâche, qui sera retentée (§10.1).
    """
    temoin = _temoin(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with open(temoin, "ab") as essais:  # compté AVANT : un PDF qui fait tomber le worker ne lève aucune exception
        essais.write(b".")
    try:
        fabriquer()
    except OSError as erreur:
        fichiers.supprimer_technique(temoin)
        if not isinstance(erreur, FileNotFoundError):  # PDF pas là (fichier déplacé, bibliothèque pas montée) : au suivant
            raise
        return False
    except Exception as erreur:  # noqa: BLE001 - une page impossible ne prive pas les autres de leur image
        journal.warning("Miniature %s du PDF %s impossible : %s", chemin.name, chemin.parent.name, erreur)
        return False
    fichiers.supprimer_technique(temoin)
    return True


@taches.gestionnaire("miniatures")
def preparer(tache):
    """
    Fabrique les miniatures manquantes, par lots de DUREE_LOT secondes. Entre deux images, laisse passer l'arrêt du NAS,
    toute tâche plus urgente et tout fichier déposé : la suite reprend ensuite (« a_suivre »), là où elle en était.
    """
    avant = tache.resultat or {}
    bilan = {"faites": avant.get("faites", 0), "ratees": avant.get("ratees", 0)}
    manquantes = _manquantes()
    fin = time.monotonic() + DUREE_LOT
    for rang, (chemin, fabriquer) in enumerate(manquantes):
        arret = taches.point_de_controle()
        if arret or time.monotonic() > fin or taches.pretes().filter(priorite__gt=tache.priorite).exists():
            restent = len(manquantes) - rang
            return {**bilan, "a_suivre": True, "resume": f"{bilan['faites']} miniature(s) faite(s), encore {restent}."}
        bilan["faites" if _essayer(chemin, fabriquer) else "ratees"] += 1
    ratees = f", {bilan['ratees']} impossible(s)" if bilan["ratees"] else ""
    return {**bilan, "resume": f"{bilan['faites']} miniature(s) faite(s) d'avance{ratees}."}


def planifier_manquantes(depuis=None):
    """
    Appelée par le worker quand il n'a rien d'autre à faire (à son démarrage, à chaque changement de jour, puis à chaque
    partie changée) : planifie la tâche s'il manque une image à une partie changée après la révision « depuis », ou sans
    regarder si « depuis » est None (elle rajeunit aussi celles qui servent). Toute écriture d'une partie reçoit une
    révision (§4.0) : import, page tournée sur une tablette, ordre de lecture changé par Claude, feuille coupée, retour de
    la corbeille... Renvoie (révision vue, tâche créée ou None).
    """
    from .models import Partie, Tache

    vue = Partie.objects.aggregate(vue=Max("revision"))["vue"] or 0
    if not vue or (depuis is not None and (vue <= depuis or not _manquantes(depuis))):
        return vue, None
    if Tache.objects.filter(type="miniatures", etat=Tache.Etat.ATTENTE).exists():
        return vue, None  # elle fera tout, quand son tour viendra
    return vue, taches.planifier("miniatures", priorite=PRIORITE)
