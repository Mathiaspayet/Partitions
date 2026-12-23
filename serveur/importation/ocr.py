"""
Reconnaissance de texte (OCR) par Tesseract, en sous-processus (architecture §5.6.2 et §5.6.9).

Tesseract tourne sur le NAS, hors ligne : rien n'est envoyé dehors. Règles :
- appel `tesseract stdin stdout --psm 6 --dpi 300 tsv` (jamais `--psm 11`), langues
  fra+eng+deu+ita+spa (celles qui sont installées) ; un en-tête mal lu (ligne sautée, lignes mêlées)
  est relu une fois avec `--psm 4` ;
- `OMP_THREAD_LIMIT=1` et priorité basse (`nice 10`) : l'appli web reste fluide pendant l'analyse ;
- au plus 30 secondes par appel ; au-delà, l'appel est abandonné (None) et la page est marquée
  « aucun texte » par l'analyse.

Pour gagner du temps, plusieurs bandes (en-têtes, pieds, marges de plusieurs pages) sont envoyées en
un seul appel, sous la forme d'un TIFF de plusieurs pages : Tesseract ne charge ses modèles de
langue qu'une fois (c'est l'essentiel de son temps sur de petites images).
"""
import functools
import io
import os
import shutil
import subprocess

LANGUES_VOULUES = ("fra", "eng", "deu", "ita", "spa")
LANGUES_OBLIGATOIRES = ("fra", "eng", "deu", "ita", "spa", "osd")  # contrôlées au démarrage du worker
DELAI_SECONDES = 30
PPP_OCR = 300


class OcrIndisponible(Exception):
    """Tesseract n'est pas installé (ou ne répond pas)."""


@functools.lru_cache(maxsize=1)
def langues_installees():
    """Langues que Tesseract connaît sur cette machine (liste vide s'il n'est pas installé)."""
    if not shutil.which("tesseract"):
        return ()
    try:
        resultat = subprocess.run(
            ["tesseract", "--list-langs"], capture_output=True, text=True, timeout=DELAI_SECONDES
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    langues = []
    for ligne in (resultat.stdout + resultat.stderr).splitlines():
        ligne = ligne.strip()
        if ligne and " " not in ligne and not ligne.endswith(":"):
            langues.append(ligne)
    return tuple(langues)


def tesseract_disponible():
    return bool(langues_installees())


def langues_manquantes():
    """Langues obligatoires absentes (le worker le signale au démarrage, §10.1)."""
    installees = set(langues_installees())
    return [langue for langue in LANGUES_OBLIGATOIRES if langue not in installees]


def _langues():
    installees = langues_installees()
    choisies = [langue for langue in LANGUES_VOULUES if langue in installees]
    if not choisies:
        raise OcrIndisponible("Tesseract n'est pas installé ou n'a aucune des langues attendues.")
    return "+".join(choisies)


def _environnement():
    env = dict(os.environ)
    env["OMP_THREAD_LIMIT"] = "1"
    return env


def _commande(arguments):
    """Commande précédée de « nice -n 10 » quand c'est possible (priorité basse)."""
    if shutil.which("nice"):
        return ["nice", "-n", "10", *arguments]
    return list(arguments)


def _executer(arguments, donnees):
    """Lance Tesseract ; renvoie sa sortie texte, ou None si l'appel a échoué ou dépassé le délai."""
    try:
        resultat = subprocess.run(
            _commande(arguments), input=donnees, capture_output=True, timeout=DELAI_SECONDES, env=_environnement()
        )
    except subprocess.TimeoutExpired:
        return None
    except OSError as erreur:
        raise OcrIndisponible(str(erreur)) from erreur
    if resultat.returncode != 0:
        return None
    return resultat.stdout.decode("utf-8", errors="replace")


def _tiff(images):
    """Images Pillow (niveaux de gris) -> octets d'un TIFF de plusieurs pages, à 300 ppp."""
    tampon = io.BytesIO()
    premiere = images[0]
    premiere.save(
        tampon, "TIFF", save_all=True, append_images=list(images[1:]), compression="tiff_lzw", dpi=(PPP_OCR, PPP_OCR)
    )
    return tampon.getvalue()


def _lire_tsv(texte, nb_images):
    """
    Sortie TSV de Tesseract -> pour chaque image, la liste de ses lignes :
    {"mots": [{"texte", "boite": [x0, y0, x1, y1] (pixels), "confiance": 0..1}], "boite", "confiance"}.
    """
    lignes_par_image = [dict() for _ in range(nb_images)]
    for rang, ligne in enumerate(texte.splitlines()):
        if rang == 0:
            continue
        colonnes = ligne.split("\t")
        if len(colonnes) < 12 or colonnes[0] != "5":
            continue
        mot = colonnes[11].strip()
        if not mot:
            continue
        try:
            page = int(colonnes[1]) - 1
            cle = (int(colonnes[2]), int(colonnes[3]), int(colonnes[4]))
            gauche, haut, largeur, hauteur = (int(colonnes[i]) for i in range(6, 10))
            confiance = max(0.0, float(colonnes[10])) / 100
        except ValueError:
            continue
        if not 0 <= page < nb_images:
            continue
        lignes_par_image[page].setdefault(cle, []).append(
            {"texte": mot, "boite": [gauche, haut, gauche + largeur, haut + hauteur], "confiance": confiance}
        )
    resultat = []
    for lignes in lignes_par_image:
        sortie = []
        for cle in sorted(lignes):
            mots = lignes[cle]
            boite = [
                min(m["boite"][0] for m in mots),
                min(m["boite"][1] for m in mots),
                max(m["boite"][2] for m in mots),
                max(m["boite"][3] for m in mots),
            ]
            confiance = sum(m["confiance"] for m in mots) / len(mots)
            sortie.append({"mots": mots, "boite": boite, "confiance": confiance})
        resultat.append(sortie)
    return resultat


def lire_images(images, *, colonne=False):
    """
    OCR de plusieurs images (bandes à 300 ppp, niveaux de gris) en un seul appel.
    colonne : lire des lignes de tailles différentes (`--psm 4`) au lieu d'un bloc uniforme (`--psm 6`) ;
    sert à relire un en-tête dont une ligne a été sautée.
    Renvoie une liste (une entrée par image) de listes de lignes, ou None pour toutes les images si
    l'appel a échoué ou dépassé le délai.
    """
    if not images:
        return []
    arguments = ["tesseract", "stdin", "stdout", "--psm", "4" if colonne else "6", "--dpi", str(PPP_OCR), "-l", _langues(), "tsv"]
    sortie = _executer(arguments, _tiff(images))
    if sortie is None:
        return None
    return _lire_tsv(sortie, len(images))


def lire_image(image):
    """OCR d'une seule image ; liste de lignes, ou None (échec, délai dépassé)."""
    resultat = lire_images([image])
    return None if resultat is None else resultat[0]


def orientation(image, ppp=150):
    """
    Orientation d'une page de texte par l'OSD de Tesseract (pages sans portée seulement, §5.6.1).
    Renvoie (rotation horaire à appliquer pour lire, confiance) ou None si Tesseract n'a pas pu dire.
    """
    if "osd" not in langues_installees():
        return None
    tampon = io.BytesIO()
    image.save(tampon, "PNG", dpi=(ppp, ppp))
    sortie = _executer(["tesseract", "stdin", "stdout", "--psm", "0", "--dpi", str(ppp)], tampon.getvalue())
    if not sortie:
        return None
    rotation = None
    confiance = 0.0
    for ligne in sortie.splitlines():
        if ligne.startswith("Rotate:"):
            try:
                rotation = int(ligne.split(":")[1]) % 360
            except ValueError:
                return None
        elif ligne.startswith("Orientation confidence:"):
            try:
                confiance = float(ligne.split(":")[1])
            except ValueError:
                confiance = 0.0
    if rotation is None:
        return None
    return rotation, confiance
