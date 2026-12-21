"""
Dessin des annotations (§5.5) dans un PDF produit par reportlab (export annoté, livret).

On dessine dans le **repère des annotations exprimé en points PDF** : une page de largeur L et de
hauteur H (taille du repère, /Rotate du PDF déjà appliqué), origine en bas à gauche, y vers le haut.
Un point normalisé (u, v) du §5.5 (origine en haut à gauche) y vaut (u × L, (1 − v) × H). L'appelant
place ensuite ce repère sur la page finale (rotation d'affichage, échelle) par une matrice : les
annotations tournent avec la page, comme à l'écran (bibliotheque.geometrie, « matrice »).

Règles (les mêmes sur la tablette et dans le lecteur web) :
- trait et surligneur : largeur = épaisseur × (0,5 + 0,5 × pression) × L (geometrie.largeur_trait),
  bouts et jonctions arrondis ; le surligneur a une opacité (0,35 par défaut) ;
- texte : police unique contrats/polices/NotoSans-Regular.ttf ; « taille » × L est la hauteur d'une
  ligne (interligne) ; corps = interligne / 1,2 ; la ligne de base de la ligne n (0 = première) est
  à y + (n + 0,8) × interligne sous le coin haut gauche (x, y) ;
- symbole : dessin contrats/symboles/<nom>.svg (viewBox 0 0 100 100, centré sur (50, 50)), la hauteur
  100 valant taille × L, centré sur (x, y), rempli de la couleur de l'annotation ;
- lien : jamais dessiné (c'est un outil de navigation, pas de l'encre).
"""
import functools
import itertools
import re
from pathlib import Path

from django.conf import settings
from reportlab.lib.colors import HexColor, black
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from bibliotheque import geometrie

POLICE = "NotoSans"
OPACITE_SURLIGNEUR = 0.35
INTERLIGNE_SUR_CORPS = 1.2
LIGNE_DE_BASE = 0.8  # en interlignes, sous le haut de chaque ligne

_COMMANDE = re.compile(r"([MLQCZmlqcz])|(-?\d*\.?\d+(?:[eE][-+]?\d+)?)")


class SymboleInconnu(ValueError):
    pass


def enregistrer_police():
    """Charge NotoSans (une seule fois) et renvoie son nom pour reportlab."""
    if POLICE not in pdfmetrics.getRegisteredFontNames():
        chemin = Path(settings.PARTITIONS_CONTRATS) / "polices" / "NotoSans-Regular.ttf"
        pdfmetrics.registerFont(TTFont(POLICE, str(chemin)))
    return POLICE


def couleur(texte, defaut=black):
    """« #RRGGBB » -> couleur reportlab (noir si la valeur est absente ou mal écrite)."""
    if isinstance(texte, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", texte):
        return HexColor(texte)
    return defaut


@functools.lru_cache(maxsize=64)
def chemins_symbole(nom):
    """
    Les sous-chemins d'un symbole : liste de commandes (lettre, [nombres]) en coordonnées absolues du
    viewBox 0 0 100 100 (y vers le bas). Seules M, L, Q, C, Z sont permises (contrats/symboles).
    """
    if not re.fullmatch(r"[a-z0-9_]+", nom or ""):
        raise SymboleInconnu(nom)
    fichier = Path(settings.PARTITIONS_CONTRATS) / "symboles" / f"{nom}.svg"
    if not fichier.is_file():
        raise SymboleInconnu(nom)
    contenu = fichier.read_text(encoding="utf-8")
    commandes = []
    for d in re.findall(r'<path[^>]*\sd="([^"]*)"', contenu):
        lettre, nombres = None, []
        for commande, nombre in _COMMANDE.findall(d):
            if commande:
                if lettre is not None:
                    commandes.append((lettre, nombres))
                lettre, nombres = commande, []
                if commande.islower():
                    raise SymboleInconnu(f"{nom} : commande relative « {commande} » non prise en charge")
            else:
                nombres.append(float(nombre))
        if lettre is not None:
            commandes.append((lettre, nombres))
    return tuple((lettre, tuple(nombres)) for lettre, nombres in commandes)


def _point(donnees, cle_x, cle_y, largeur, hauteur):
    return float(donnees[cle_x]) * largeur, (1.0 - float(donnees[cle_y])) * hauteur


def dessiner_trait(canvas, donnees, largeur, hauteur, *, surligneur=False):
    points = [p for p in donnees.get("points") or [] if isinstance(p, (list, tuple)) and len(p) >= 2]
    if not points:
        return
    teinte = couleur(donnees.get("couleur"))
    epaisseur = float(donnees.get("epaisseur") or 0.003)
    opacite = donnees.get("opacite")
    opacite = float(opacite) if isinstance(opacite, (int, float)) else (OPACITE_SURLIGNEUR if surligneur else 1.0)
    opacite = min(1.0, max(0.0, opacite))
    canvas.saveState()
    canvas.setStrokeColor(teinte)
    canvas.setFillColor(teinte)
    canvas.setStrokeAlpha(opacite)
    canvas.setFillAlpha(opacite)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    coords = [(float(p[0]) * largeur, (1.0 - float(p[1])) * hauteur) for p in points]
    pressions = [p[2] if len(p) > 2 else None for p in points]
    if len(coords) == 1:
        rayon = geometrie.largeur_trait(epaisseur, pressions[0], largeur) / 2
        canvas.circle(coords[0][0], coords[0][1], rayon, stroke=0, fill=1)
    elif surligneur or opacite < 1.0:
        # Transparent : un seul chemin (sinon les bouts des segments se superposent et foncent).
        moyenne = sum(1.0 if p is None else min(1.0, max(0.0, float(p))) for p in pressions) / len(pressions)
        canvas.setLineWidth(geometrie.largeur_trait(epaisseur, moyenne, largeur))
        chemin = canvas.beginPath()
        chemin.moveTo(*coords[0])
        for point in coords[1:]:
            chemin.lineTo(*point)
        canvas.drawPath(chemin, stroke=1, fill=0)
    else:
        # Opaque : un segment par paire de points, à la largeur de sa pression moyenne.
        for (a, b), (pa, pb) in zip(itertools.pairwise(coords), itertools.pairwise(pressions), strict=True):
            pression = None if pa is None and pb is None else ((1.0 if pa is None else float(pa)) + (1.0 if pb is None else float(pb))) / 2
            canvas.setLineWidth(geometrie.largeur_trait(epaisseur, pression, largeur))
            canvas.line(a[0], a[1], b[0], b[1])
    canvas.restoreState()


def dessiner_texte(canvas, donnees, largeur, hauteur):
    texte = str(donnees.get("texte") or "")
    if not texte.strip():
        return
    interligne = geometrie.taille_annotation(float(donnees.get("taille") or 0.025), largeur)
    corps = interligne / INTERLIGNE_SUR_CORPS
    x, y_haut = _point(donnees, "x", "y", largeur, hauteur)
    canvas.saveState()
    canvas.setFillColor(couleur(donnees.get("couleur")))
    canvas.setFont(enregistrer_police(), corps)
    for numero, ligne in enumerate(texte.splitlines()):
        canvas.drawString(x, y_haut - (numero + LIGNE_DE_BASE) * interligne, ligne)
    canvas.restoreState()


def dessiner_symbole(canvas, donnees, largeur, hauteur):
    try:
        commandes = chemins_symbole(str(donnees.get("symbole") or ""))
    except SymboleInconnu:
        return  # symbole inconnu (appli plus récente) : on n'invente pas de dessin
    cote = geometrie.taille_annotation(float(donnees.get("taille") or 0.04), largeur)
    k = cote / 100.0
    cx, cy = _point(donnees, "x", "y", largeur, hauteur)

    def place(sx, sy):
        return cx + (sx - 50.0) * k, cy - (sy - 50.0) * k

    chemin = canvas.beginPath()
    courant = (0.0, 0.0)
    for lettre, nombres in commandes:
        if lettre == "M":
            courant = (nombres[0], nombres[1])
            chemin.moveTo(*place(*courant))
            for i in range(2, len(nombres) - 1, 2):  # paires suivantes : des L implicites
                courant = (nombres[i], nombres[i + 1])
                chemin.lineTo(*place(*courant))
        elif lettre == "L":
            for i in range(0, len(nombres) - 1, 2):
                courant = (nombres[i], nombres[i + 1])
                chemin.lineTo(*place(*courant))
        elif lettre == "C":
            for i in range(0, len(nombres) - 5, 6):
                x1, y1, x2, y2, x, y = nombres[i : i + 6]
                chemin.curveTo(*place(x1, y1), *place(x2, y2), *place(x, y))
                courant = (x, y)
        elif lettre == "Q":
            for i in range(0, len(nombres) - 3, 4):
                qx, qy, x, y = nombres[i : i + 4]
                x0, y0 = courant  # quadratique -> cubique
                c1 = (x0 + 2 / 3 * (qx - x0), y0 + 2 / 3 * (qy - y0))
                c2 = (x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y))
                chemin.curveTo(*place(*c1), *place(*c2), *place(x, y))
                courant = (x, y)
        elif lettre == "Z":
            chemin.close()
    canvas.saveState()
    canvas.setFillColor(couleur(donnees.get("couleur")))
    canvas.drawPath(chemin, stroke=0, fill=1, fillMode=0)  # 0 = règle « nonzero »
    canvas.restoreState()


def dessiner_annotation(canvas, type_annotation, donnees, largeur, hauteur):
    """Dessine une annotation (type et données §5.5) ; une donnée illisible est ignorée sans erreur."""
    if not isinstance(donnees, dict):
        return
    try:
        if type_annotation in ("trait", "surligneur"):
            dessiner_trait(canvas, donnees, largeur, hauteur, surligneur=type_annotation == "surligneur")
        elif type_annotation == "texte":
            dessiner_texte(canvas, donnees, largeur, hauteur)
        elif type_annotation == "symbole":
            dessiner_symbole(canvas, donnees, largeur, hauteur)
        # « lien » : jamais dessiné.
    except (KeyError, TypeError, ValueError):
        return


def texte_pdf(texte):
    """
    Texte des en-têtes et des feuilles, comme les noms de fichiers (§3.1) : ♭ -> b, ♯ -> #, ♮ retiré,
    → -> », ♩ -> « noire » (signes absents de la police NotoSans).
    """
    return (
        str(texte or "")
        .replace("♭", "b")
        .replace("♯", "#")
        .replace("♮", "")
        .replace("→", "»")
        .replace("♩", "noire")
    )
