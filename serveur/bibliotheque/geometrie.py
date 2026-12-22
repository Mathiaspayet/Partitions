"""
Géométrie des pages (architecture §5.3 et §5.5) : implémentation Python de référence.

Le noyau Kotlin (appli Android) et le lecteur web (JavaScript) refont exactement ces calculs ;
les cas de test communs sont dans contrats/geometrie_page.json et contrats/reperes.json.
Côté serveur, l'export annoté et le livret s'en servent pour placer les annotations dans le PDF.

Trois repères, tous normalisés de 0 à 1, (0, 0) en haut à gauche et (1, 1) en bas à droite :

1. le **repère PDF** (« espace utilisateur » du fichier) : en points, origine en bas à gauche ;
2. le **repère des annotations** (§5.5) : la page telle que la montrent PDFium et pdf.js, c'est-à-dire
   la partie visible (CropBox ∩ MediaBox) tournée selon le /Rotate propre au PDF ;
3. le **repère de lecture** (§5.3) : le repère des annotations tourné selon la rotation choisie par
   l'utilisateur (Partie.pages[i].rotation), page entière, avant le rognage. C'est la page « à
   l'endroit », comme le musicien la lit. La coupure de la demi-page et la hauteur visée par un lien
   (cible_y) sont des ordonnées de ce repère ; elles valent l'ordonnée du repère des annotations quand
   la page n'est pas tournée (rotation 0, le cas courant).

Rotations : toujours dans le sens des aiguilles d'une montre, en degrés (0, 90, 180, 270).
« Afficher = rogner puis tourner » : le rognage est une boîte du repère des annotations, qui tourne
avec la page.
"""
import math

ROTATIONS = (0, 90, 180, 270)
PAGE_ENTIERE = (0.0, 0.0, 1.0, 1.0)
COUPURE_PAR_DEFAUT = 0.5
DISPOSITIONS = ("une_page", "deux_pages", "defilement")


# ---------------------------------------------------------------------------
# Repère PDF -> repère des annotations (§5.5)
# ---------------------------------------------------------------------------


def rotation_pdf(valeur):
    """
    /Rotate lu dans le PDF -> 0, 90, 180 ou 270. Un multiple de 90 est ramené entre 0 et 359
    (-90 -> 270, 450 -> 90). Une valeur qui n'est pas un multiple de 90 (PDF non conforme) vaut 0,
    comme dans pdf.js.
    """
    if valeur is None:
        return 0
    valeur = int(valeur)
    if valeur % 90:
        return 0
    return valeur % 360


def normaliser_boite(boite):
    """[x0, y0, x1, y1] écrite dans n'importe quel ordre -> coins bas-gauche et haut-droit."""
    x0, y0, x1, y1 = (float(v) for v in boite)
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def boite_visible(mediabox, cropbox=None):
    """
    Partie visible d'une page, en points PDF : CropBox ∩ MediaBox (§5.5). Sans CropBox, ou si
    l'intersection est vide (PDF non conforme), la MediaBox. Les boîtes héritées d'un nœud /Pages
    doivent avoir été résolues avant (pypdf le fait ; pypdfium2.get_cropbox() ne le fait pas).
    """
    media = normaliser_boite(mediabox)
    if cropbox is None:
        return media
    crop = normaliser_boite(cropbox)
    intersection = (max(media[0], crop[0]), max(media[1], crop[1]), min(media[2], crop[2]), min(media[3], crop[3]))
    if intersection[2] <= intersection[0] or intersection[3] <= intersection[1]:
        return media
    return intersection


def taille_repere(boite, rotate):
    """(largeur, hauteur) en points de la page dans le repère des annotations : /Rotate 90 ou 270 échange."""
    x0, y0, x1, y1 = normaliser_boite(boite)
    largeur, hauteur = x1 - x0, y1 - y0
    if rotation_pdf(rotate) in (90, 270):
        return (hauteur, largeur)
    return (largeur, hauteur)


def _tourner(u, v, rotation):
    """Tourne un point normalisé d'une page de « rotation » degrés (sens horaire)."""
    if rotation == 90:
        return (1.0 - v, u)
    if rotation == 180:
        return (1.0 - u, 1.0 - v)
    if rotation == 270:
        return (v, 1.0 - u)
    return (u, v)


def _detourner(u, v, rotation):
    """Opération inverse de _tourner."""
    return _tourner(u, v, (360 - rotation) % 360)


def pdf_vers_repere(point, boite, rotate):
    """Point (x, y) en points PDF -> (u, v) dans le repère des annotations."""
    x0, y0, x1, y1 = normaliser_boite(boite)
    s = (float(point[0]) - x0) / (x1 - x0)
    t = (y1 - float(point[1])) / (y1 - y0)
    return _tourner(s, t, rotation_pdf(rotate))


def repere_vers_pdf(point, boite, rotate):
    """(u, v) du repère des annotations -> (x, y) en points PDF (export annoté, livret)."""
    x0, y0, x1, y1 = normaliser_boite(boite)
    s, t = _detourner(float(point[0]), float(point[1]), rotation_pdf(rotate))
    return (x0 + s * (x1 - x0), y1 - t * (y1 - y0))


# ---------------------------------------------------------------------------
# Repère des annotations <-> repère de lecture (rotation d'affichage, §5.3)
# ---------------------------------------------------------------------------


def verifier_rotation(rotation):
    rotation = int(rotation or 0)
    if rotation not in ROTATIONS:
        raise ValueError(f"Rotation {rotation} impossible : 0, 90, 180 ou 270 degrés.")
    return rotation


def vers_lecture(point, rotation):
    """(u, v) du repère des annotations -> (u, v) du repère de lecture."""
    return _tourner(float(point[0]), float(point[1]), verifier_rotation(rotation))


def depuis_lecture(point, rotation):
    """(u, v) du repère de lecture -> (u, v) du repère des annotations."""
    return _detourner(float(point[0]), float(point[1]), verifier_rotation(rotation))


def boite_vers_lecture(boite, rotation):
    """Boîte du repère des annotations -> boîte du repère de lecture (coins remis dans l'ordre)."""
    a = vers_lecture((boite[0], boite[1]), rotation)
    b = vers_lecture((boite[2], boite[3]), rotation)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def boite_depuis_lecture(boite, rotation):
    """Boîte du repère de lecture -> boîte du repère des annotations."""
    a = depuis_lecture((boite[0], boite[1]), rotation)
    b = depuis_lecture((boite[2], boite[3]), rotation)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def taille_lecture(taille, rotation):
    """(largeur, hauteur) en points du repère des annotations -> celles de la page à l'endroit."""
    largeur, hauteur = float(taille[0]), float(taille[1])
    if verifier_rotation(rotation) in (90, 270):
        return (hauteur, largeur)
    return (largeur, hauteur)


# ---------------------------------------------------------------------------
# Réglages d'une page (Partie.pages, §5.3)
# ---------------------------------------------------------------------------


def boite_valide(boite):
    """
    Une boîte de rognage utilisable, ou None. Les coordonnées sont d'abord ramenées entre 0 et 1 ;
    une boîte sans largeur ou sans hauteur (ou mal formée) ne compte pas.
    """
    if not isinstance(boite, (list, tuple)) or len(boite) != 4:
        return None
    try:
        x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in boite)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def boite_page(reglages):
    """Règle 1 du §5.3 : « rognage » sinon « rognage_auto » sinon la page entière (repère des annotations)."""
    reglages = reglages or {}
    return boite_valide(reglages.get("rognage")) or boite_valide(reglages.get("rognage_auto")) or PAGE_ENTIERE


def coupure_page(reglages):
    """Coupure de la demi-page (repère de lecture) : « coupure » sinon « coupure_auto » sinon 0,5."""
    reglages = reglages or {}
    for cle in ("coupure", "coupure_auto"):
        valeur = reglages.get(cle)
        if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) and 0.0 <= valeur <= 1.0:
            return float(valeur)
    return COUPURE_PAR_DEFAUT


# ---------------------------------------------------------------------------
# Mise en page (§5.3, règles 1 à 4)
# ---------------------------------------------------------------------------


def _matrice(rotation, taille, echelle, page_x, page_y):
    """
    Matrice [a, b, c, d, e, f] (au sens de Canvas 2D setTransform) qui envoie un point de la page en
    points du repère des annotations (X, Y), origine en haut à gauche, sur l'écran :
    x_ecran = a·X + c·Y + e ; y_ecran = b·X + d·Y + f.
    """
    largeur, hauteur = taille
    s = echelle
    if rotation == 90:
        return [0.0, s, -s, 0.0, page_x + s * hauteur, page_y]
    if rotation == 180:
        return [-s, 0.0, 0.0, -s, page_x + s * largeur, page_y + s * hauteur]
    if rotation == 270:
        return [0.0, -s, s, 0.0, page_x, page_y + s * largeur]
    return [s, 0.0, 0.0, s, page_x, page_y]


def mise_en_page(pages, largeur_zone, hauteur_zone, *, rognage_independant=False, defilement=False):
    """
    Place chaque page d'une partie dans une zone d'affichage (l'écran, ou sa moitié en mode deux pages).

    pages : une entrée par page de la partie, {"taille": [largeur, hauteur] en points du repère des
    annotations, "rotation", "rognage", "rognage_auto"} (mêmes clés que Partie.pages).
    Défilement : l'échelle remplit la largeur (la hauteur n'est pas limitée).

    Renvoie, pour chaque page : "boite" (repère des annotations, après l'alignement de la règle 2),
    "boite_lecture", "echelle", la boîte affichée ("x", "y", "largeur", "hauteur" en pixels, relatifs
    au coin haut gauche de la zone), la page entière à l'endroit ("page_x", "page_y", "page_largeur",
    "page_hauteur") et "matrice" (§ _matrice).
    """
    rotations = [verifier_rotation((page or {}).get("rotation", 0)) for page in pages]
    tailles = [taille_lecture(page["taille"], rotation) for page, rotation in zip(pages, rotations, strict=True)]
    manuelles = [boite_valide((page or {}).get("rognage")) is not None for page in pages]
    boites = [boite_vers_lecture(boite_page(page), rotation) for page, rotation in zip(pages, rotations, strict=True)]

    # Règle 2 : les pages sans rognage manuel prennent la même largeur (min et max des boîtes
    # automatiques, dans le repère de lecture) pour que les bords des portées restent alignés.
    if not rognage_independant:
        automatiques = [
            boite_vers_lecture(boite_valide(page.get("rognage_auto")), rotation)
            for page, rotation, manuelle in zip(pages, rotations, manuelles, strict=True)
            if not manuelle and boite_valide((page or {}).get("rognage_auto"))
        ]
        if automatiques:
            gauche = min(boite[0] for boite in automatiques)
            droite = max(boite[2] for boite in automatiques)
            boites = [
                boite if manuelle else (gauche, boite[1], droite, boite[3])
                for boite, manuelle in zip(boites, manuelles, strict=True)
            ]

    # Règle 3 : une échelle commune, calculée sur les dimensions des boîtes en points.
    dimensions = [((b[2] - b[0]) * t[0], (b[3] - b[1]) * t[1]) for b, t in zip(boites, tailles, strict=True)]

    def echelle_pour(largeur, hauteur):
        if defilement:
            return largeur_zone / largeur
        return min(largeur_zone / largeur, hauteur_zone / hauteur)

    if rognage_independant:
        echelles = [echelle_pour(largeur, hauteur) for largeur, hauteur in dimensions]
    else:
        commune = echelle_pour(max(d[0] for d in dimensions), max(d[1] for d in dimensions))
        echelles = [commune] * len(pages)

    # Règle 4 : chaque page cadrée sur sa boîte, alignée en haut, centrée horizontalement.
    resultats = []
    for page, rotation, taille, boite, (largeur, hauteur), echelle in zip(
        pages, rotations, tailles, boites, dimensions, echelles, strict=True
    ):
        largeur_px, hauteur_px = largeur * echelle, hauteur * echelle
        x = (largeur_zone - largeur_px) / 2
        y = 0.0
        page_x = x - boite[0] * taille[0] * echelle
        page_y = y - boite[1] * taille[1] * echelle
        resultats.append(
            {
                "boite": list(boite_depuis_lecture(boite, rotation)),
                "boite_lecture": list(boite),
                "echelle": echelle,
                "x": x,
                "y": y,
                "largeur": largeur_px,
                "hauteur": hauteur_px,
                "page_x": page_x,
                "page_y": page_y,
                "page_largeur": taille[0] * echelle,
                "page_hauteur": taille[1] * echelle,
                "matrice": _matrice(rotation, [float(v) for v in page["taille"]], echelle, page_x, page_y),
            }
        )
    return resultats


def zone_affichage(disposition, ecran):
    """Taille de la zone d'une page : l'écran, ou sa moitié gauche ou droite en mode deux pages."""
    largeur, hauteur = float(ecran[0]), float(ecran[1])
    if disposition == "deux_pages":
        return (largeur / 2, hauteur)
    if disposition not in DISPOSITIONS:
        raise ValueError(f"Disposition inconnue : {disposition}")
    return (largeur, hauteur)


def mettre_en_page(pages, ecran, disposition="une_page", rognage_independant=False):
    """mise_en_page() avec la zone qui correspond à la disposition (demi-page : une_page)."""
    largeur, hauteur = zone_affichage(disposition, ecran)
    return mise_en_page(
        pages,
        largeur,
        hauteur,
        rognage_independant=rognage_independant,
        defilement=disposition == "defilement",
    )


def pages_defilement(placements):
    """Ce que la navigation en défilement doit savoir de chaque page : hauteur affichée et bornes de la boîte."""
    return [
        {"hauteur": p["hauteur"], "y0": p["boite_lecture"][1], "y1": p["boite_lecture"][3]} for p in placements
    ]


# ---------------------------------------------------------------------------
# Ce qu'on dessine à l'écran (navigation + mise en page)
# ---------------------------------------------------------------------------


def _decaler(placement, dx, dy):
    """Copie d'un placement déplacé de (dx, dy) pixels."""
    resultat = dict(placement)
    for cle in ("x", "page_x"):
        resultat[cle] = placement[cle] + dx
    for cle in ("y", "page_y"):
        resultat[cle] = placement[cle] + dy
    a, b, c, d, e, f = placement["matrice"]
    resultat["matrice"] = [a, b, c, d, e + dx, f + dy]
    return resultat


def _morceau(element, placement, decoupe):
    """Un rectangle à dessiner : la page entière placée (et sa matrice), vue à travers « decoupe »."""
    return {
        "position": element["position"],
        "page": element["page"],
        "place": element["place"],
        "page_x": placement["page_x"],
        "page_y": placement["page_y"],
        "page_largeur": placement["page_largeur"],
        "page_hauteur": placement["page_hauteur"],
        "echelle": placement["echelle"],
        "matrice": placement["matrice"],
        "decoupe": [float(v) for v in decoupe],
    }


def dessin(ecran_navigation, placements, ecran, disposition="une_page", coupures=None):
    """
    Traduit un écran de la navigation (contrats/modes_de_page.json) en rectangles à dessiner.

    ecran_navigation : liste d'éléments {"position", "page", "place"} (« entiere », « gauche »,
    « droite », « haut », « bas », « defilement » avec « y »). placements : mise_en_page() de la
    partie pour cette disposition (la demi-page utilise celle d'une page). coupures : coupure de
    chaque page (repère de lecture) pour la demi-page.

    Renvoie {"morceaux": [...], "separation": ordonnée du trait de la demi-page ou None}. Chaque
    morceau donne où tombe la page entière (page_x, page_y, matrice) et le rectangle d'écran
    réellement visible ("decoupe" = [x0, y0, x1, y1]) : on dessine la page puis on ne garde que ce
    rectangle.
    """
    largeur_ecran, hauteur_ecran = float(ecran[0]), float(ecran[1])
    morceaux = []
    separation = None
    places = {element["place"]: element for element in ecran_navigation}

    if "haut" in places and "bas" in places:
        haut, bas = places["haut"], places["bas"]
        p_bas, p_haut = placements[bas["page"]], placements[haut["page"]]
        coupures = coupures or {}

        def ligne_de(placement, page):
            # Ordonnée d'écran de la coupure, ramenée dans la boîte affichée.
            y0, y1 = placement["boite_lecture"][1], placement["boite_lecture"][3]
            coupure = min(max(coupures.get(page, COUPURE_PAR_DEFAUT), y0), y1)
            return placement["y"] + (coupure - y0) * placement["page_hauteur"]

        separation = ligne_de(p_bas, bas["page"])
        bas_haut = min(ligne_de(p_haut, haut["page"]), separation)
        morceaux.append(
            _morceau(haut, p_haut, (p_haut["x"], p_haut["y"], p_haut["x"] + p_haut["largeur"], bas_haut))
        )
        morceaux.append(
            _morceau(
                bas, p_bas, (p_bas["x"], separation, p_bas["x"] + p_bas["largeur"], p_bas["y"] + p_bas["hauteur"])
            )
        )
        return {"morceaux": morceaux, "separation": separation}

    for element in ecran_navigation:
        placement = placements[element["page"]]
        if element["place"] == "droite":
            placement = _decaler(placement, largeur_ecran / 2, 0.0)
        elif element["place"] == "defilement":
            placement = _decaler(placement, 0.0, float(element["y"]))
        decoupe = (
            placement["x"],
            max(placement["y"], 0.0),
            placement["x"] + placement["largeur"],
            min(placement["y"] + placement["hauteur"], hauteur_ecran),
        )
        morceaux.append(_morceau(element, placement, decoupe))
    return {"morceaux": morceaux, "separation": separation}


# ---------------------------------------------------------------------------
# Point touché et tailles des annotations (§5.5)
# ---------------------------------------------------------------------------


def ecran_vers_repere(point, placement, rotation):
    """
    Point de l'écran (pixels) -> (u, v) du repère des annotations. Le point peut sortir de [0, 1] ;
    dans_boite() dit s'il tombe dans la boîte de la page. « placement » : un morceau de dessin() ou
    un résultat de mise_en_page().
    """
    lecture = (
        (float(point[0]) - placement["page_x"]) / placement["page_largeur"],
        (float(point[1]) - placement["page_y"]) / placement["page_hauteur"],
    )
    return depuis_lecture(lecture, rotation)


def dans_boite(point, boite):
    """Le point (u, v) est-il dans la boîte [x0, y0, x1, y1], bords compris ?"""
    return boite[0] <= point[0] <= boite[2] and boite[1] <= point[1] <= boite[3]


def repere_vers_ecran(point, placement, rotation):
    """(u, v) du repère des annotations -> point de l'écran (pixels)."""
    lu, lv = vers_lecture(point, rotation)
    return (placement["page_x"] + lu * placement["page_largeur"], placement["page_y"] + lv * placement["page_hauteur"])


def largeur_trait(epaisseur, pression, largeur_page, echelle=1.0):
    """
    Largeur dessinée d'un trait (§5.5) : épaisseur × (0,5 + 0,5 × pression) × largeur de la page.
    La largeur de la page est celle du repère des annotations (en points), quelle que soit la
    rotation d'affichage ; « echelle » convertit en pixels (1 pour des points, dans l'export).
    Pression absente : 1. Pression ramenée entre 0 et 1.
    """
    pression = 1.0 if pression is None else min(1.0, max(0.0, float(pression)))
    return float(epaisseur) * (0.5 + 0.5 * pression) * float(largeur_page) * float(echelle)


def taille_annotation(taille, largeur_page, echelle=1.0):
    """Hauteur d'un texte ou d'un symbole : « taille » est une fraction de la largeur de la page."""
    return float(taille) * float(largeur_page) * float(echelle)


def rectangle_lien(donnees, taille_page, echelle=1.0):
    """
    Rectangle d'un lien en points (ou pixels avec « echelle ») du repère des annotations :
    (x, y, largeur, hauteur) ; « largeur » est une fraction de la largeur de la page, « hauteur »
    une fraction de sa hauteur.
    """
    largeur_page, hauteur_page = float(taille_page[0]), float(taille_page[1])
    return (
        float(donnees["x"]) * largeur_page * echelle,
        float(donnees["y"]) * hauteur_page * echelle,
        float(donnees["largeur"]) * largeur_page * echelle,
        float(donnees["hauteur"]) * hauteur_page * echelle,
    )


def egal(a, b, tolerance=1e-6):
    """Comparaison de nombres (ou de listes de nombres) à la tolérance des contrats."""
    if isinstance(a, (list, tuple)):
        return isinstance(b, (list, tuple)) and len(a) == len(b) and all(egal(x, y, tolerance) for x, y in zip(a, b, strict=True))
    if a is None or b is None:
        return a is b
    return math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=tolerance)
