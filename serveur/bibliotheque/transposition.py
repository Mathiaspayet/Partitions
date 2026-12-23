"""
Passer d'une feuille double à ses deux pages (architecture §5.3 « Page coupée » et §5.5).

Une feuille où deux pages sont imprimées côte à côte (A3 en paysage) peut être coupée en deux : une
NOUVELLE version de la partie, dont chaque page montre une moitié de feuille. Chaque objet de
Partie.pages de cette version porte alors la clé du serveur

    "decoupe": {"page": <index de la feuille dans la version précédente>, "boite": [x0, y0, x1, y1]}

(boîte dans le repère §5.5 de la feuille : la région montrée par cette page). Une page gardée entière dans
une partie coupée porte [0, 0, 1, 1]. Clé absente ou null : page ordinaire.

Ici, seulement des calculs (ni base, ni fichier) : ce que deviennent l'ordre de lecture, les réglages de
page et les annotations d'une version à l'autre.
"""
import copy
import itertools
import math

from . import geometrie

DECIMALES = 5  # comme les tablettes (noyau, Encre.normaliser)
TRAITS = ("trait", "surligneur")


def decoupe_de(reglages):
    """(index de la feuille, boîte) d'une page de version coupée, ou None (page ordinaire, clé mal formée)."""
    decoupe = (reglages or {}).get("decoupe") if isinstance(reglages, dict) else None
    if not isinstance(decoupe, dict):
        return None
    feuille = decoupe.get("page")
    boite = geometrie.boite_valide(decoupe.get("boite"))
    if boite is None or isinstance(feuille, bool) or not isinstance(feuille, int) or feuille < 0:
        return None
    return feuille, boite


def est_coupee(pages):
    """Vrai si ces réglages (Partie.pages) sont ceux d'une version coupée."""
    return any(decoupe_de(page) for page in pages or [])


def pages_par_feuille(pages):
    """{index de feuille: [(index de page, boîte)...]} d'une version coupée, dans l'ordre de ses pages."""
    resultat = {}
    for index, page in enumerate(pages or []):
        decoupe = decoupe_de(page)
        if decoupe:
            resultat.setdefault(decoupe[0], []).append((index, decoupe[1]))
    return resultat


def meme_format(taille, autre, tolerance=0.03):
    """Deux feuilles de même format (en points), l'une pouvant être tournée d'un quart de tour."""
    return all(abs(a - b) <= tolerance * max(a, b) for a, b in zip(sorted(taille), sorted(autre), strict=True))


def transposer_ordre(ordre, pages):
    """
    Ordre de lecture (§5.3) de la version coupée : chaque feuille est lue par ses pages, dans l'ordre.
    [0, 1, 0] devient [0, 1, 2, 3, 0, 1]. None (ordre naturel) reste None.
    """
    if not ordre:
        return None
    feuilles = pages_par_feuille(pages)
    return [index for feuille in ordre for index, _boite in feuilles.get(feuille, [])] or None


def transposer_reglages(anciennes, pages):
    """
    Partie.pages de la version coupée, avec ce qu'une personne avait réglé sur la feuille (§5.3) : le
    rognage manuel (la part qui tombe sur la page) et la coupure de la demi-page (une ordonnée du repère de
    lecture : la coupe est verticale, elle ne bouge pas). « pages » vient de la découpe, faite avec la
    rotation de la feuille (ou avec la bonne, si l'analyse l'avait mise à l'envers).
    """
    resultat = copy.deepcopy(list(pages))
    for page in resultat:
        decoupe = decoupe_de(page)
        if decoupe is None or decoupe[0] >= len(anciennes or []):
            continue
        ancienne, boite = anciennes[decoupe[0]] or {}, decoupe[1]
        page["rognage"] = transposer_boite(ancienne.get("rognage"), boite)
        coupure = ancienne.get("coupure")
        if coupure is not None and ((page.get("rotation") or 0) - (ancienne.get("rotation") or 0)) % 360 == 180:
            coupure = round(1.0 - coupure, 4)
        page["coupure"] = coupure
    return resultat


def transposer_boite(rognage, boite):
    """La part d'un rognage (repère §5.5 de la feuille) visible dans « boite », dans le repère de la page ; ou None."""
    rognage = geometrie.boite_valide(rognage)
    if rognage is None:
        return None
    x0, y0 = _vers_page((max(rognage[0], boite[0]), max(rognage[1], boite[1])), boite)
    x1, y1 = _vers_page((min(rognage[2], boite[2]), min(rognage[3], boite[3])), boite)
    # Un rognage qui ne garde presque rien de la page (la marge du milieu) n'a pas de sens sur elle.
    if x1 - x0 < 0.1 or y1 - y0 < 0.1:
        return None
    return [round(v, 4) for v in (x0, y0, x1, y1)]


def _vers_page(point, boite):
    x0, y0, x1, y1 = boite
    return ((float(point[0]) - x0) / (x1 - x0), (float(point[1]) - y0) / (y1 - y0))


def _borner(valeur):
    return round(min(1.0, max(0.0, valeur)), DECIMALES)


# ---------------------------------------------------------------------------------------------
# Annotations
# ---------------------------------------------------------------------------------------------


def transposer_annotation(genre, feuille, donnees, pages):
    """
    Une annotation de la feuille « feuille », telle qu'elle doit être sur la version coupée :
    (index de page, donnees), ou None si rien ne la montre (sa moitié, blanche, n'a pas été gardée ; dessin
    illisible) : elle reste alors sur l'ancienne version.

    Un trait à cheval sur la pliure va sur la page qui en contient le plus (en longueur) ; ce qui dépasse
    est coupé au bord. Un texte, un symbole, un lien : la page où il est posé. Les tailles (épaisseur,
    taille du texte...) sont des fractions de la largeur de page : elles grandissent quand la page rétrécit,
    le dessin garde sa taille sur le papier.
    """
    cibles = pages_par_feuille(pages).get(feuille) or []
    if not cibles or not isinstance(donnees, dict):
        return None
    try:
        if genre in TRAITS:
            return _transposer_trait(donnees, cibles)
        return _transposer_objet(genre, donnees, cibles, pages)
    except (TypeError, ValueError, KeyError, IndexError):
        return None


def _transposer_trait(donnees, cibles):
    points = [[float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 1.0] for p in donnees["points"]]
    if not points:
        return None

    def presence(cible):
        _index, boite = cible
        longueur = sum(_longueur_dans(a, b, boite) for a, b in itertools.pairwise(points))
        return (longueur, sum(1 for p in points if _dedans(p, boite)), -abs(_centre(points) - (boite[0] + boite[2]) / 2))

    index, boite = max(cibles, key=presence)
    transposes = []
    for point in _couper_trait(points, boite):
        u, v = _vers_page(point, boite)
        nouveau = [_borner(u), _borner(v), point[2]]
        if not transposes or transposes[-1] != nouveau:
            transposes.append(nouveau)
    if not transposes:
        return None
    resultat = copy.deepcopy(donnees)
    resultat["points"] = transposes
    _agrandir(resultat, "epaisseur", boite[2] - boite[0])
    return index, resultat


def _transposer_objet(genre, donnees, cibles, pages):
    x, y = float(donnees["x"]), float(donnees["y"])
    # Un lien est une zone à toucher : c'est son milieu qui dit sur quelle page il est.
    repere = (x, y)
    if genre == "lien":
        repere = (x + float(donnees.get("largeur") or 0) / 2, y + float(donnees.get("hauteur") or 0) / 2)
    index, boite = min(cibles, key=lambda cible: _ecart(repere, cible[1]))
    if _ecart(repere, boite) > 0.02:
        return None  # sur la moitié blanche qui n'a pas été gardée
    largeur, hauteur = boite[2] - boite[0], boite[3] - boite[1]
    resultat = copy.deepcopy(donnees)
    u, v = _vers_page((x, y), boite)
    resultat["x"], resultat["y"] = _borner(u), _borner(v)
    _agrandir(resultat, "taille", largeur)
    if genre == "lien":
        _agrandir(resultat, "largeur", largeur, maximum=1.0 - resultat["x"])
        _agrandir(resultat, "hauteur", hauteur, maximum=1.0 - resultat["y"])
        if isinstance(donnees.get("cible_page"), int):
            # « Retour à la feuille n » : à sa première page. cible_y est une ordonnée du repère de
            # lecture : la coupe étant verticale, la même hauteur vaut sur chaque moitié.
            destinations = pages_par_feuille(pages).get(donnees["cible_page"])
            if not destinations:
                return None
            resultat["cible_page"] = destinations[0][0]
    return index, resultat


def _agrandir(donnees, nom, part, maximum=1.0):
    valeur = donnees.get(nom)
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        donnees[nom] = round(min(maximum, valeur / part), 6)


def _centre(points):
    return sum(p[0] for p in points) / len(points)


def _dedans(point, boite):
    return boite[0] <= point[0] <= boite[2] and boite[1] <= point[1] <= boite[3]


def _ecart(point, boite):
    """Distance d'un point à une boîte (0 dedans)."""
    dx = max(boite[0] - point[0], 0.0, point[0] - boite[2])
    dy = max(boite[1] - point[1], 0.0, point[1] - boite[3])
    return math.hypot(dx, dy)


def _part_dans(a, b, boite):
    """(t0, t1) : la part du segment [a, b] qui est dans la boîte (Liang-Barsky), ou None."""
    t0, t1 = 0.0, 1.0
    for axe in (0, 1):
        depart, delta = a[axe], b[axe] - a[axe]
        for pas, marge in ((-delta, depart - boite[axe]), (delta, boite[axe + 2] - depart)):
            if pas == 0:
                if marge < 0:
                    return None
            elif pas < 0:
                t0 = max(t0, marge / pas)
            else:
                t1 = min(t1, marge / pas)
    return (t0, t1) if t0 <= t1 else None


def _longueur_dans(a, b, boite):
    part = _part_dans(a, b, boite)
    return 0.0 if part is None else (part[1] - part[0]) * math.hypot(b[0] - a[0], b[1] - a[1])


def _couper_trait(points, boite):
    """Les points du trait dans la boîte, avec les points de passage à son bord (pression comprise)."""
    if len(points) == 1:
        return points if _dedans(points[0], boite) else []
    resultat = []
    for a, b in itertools.pairwise(points):
        part = _part_dans(a, b, boite)
        if part is None:
            continue
        for t in part:
            resultat.append([a[k] + t * (b[k] - a[k]) for k in range(3)] if 0 < t < 1 else list(a if t <= 0 else b))
    return resultat
