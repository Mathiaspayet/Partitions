"""Écrit contrats/geometrie_page.json : valeurs attendues calculées à la main (expressions ci-dessous)."""
import json
import sys

R = lambda x: round(float(x), 9) + 0.0  # noqa: E731


def L(*valeurs):
    return [R(v) for v in valeurs]


s18 = 25 / 18  # échelle commune des cas B (1000 / 720)

placement_B0 = {
    "boite": L(0.1, 0.05, 0.9, 0.95), "boite_lecture": L(0.1, 0.05, 0.9, 0.95), "echelle": R(s18),
    "x": R((1000 - 480 * s18) / 2), "y": 0.0, "largeur": R(480 * s18), "hauteur": R(720 * s18),
    "page_x": R((1000 - 480 * s18) / 2 - 0.1 * 600 * s18), "page_y": R(-0.05 * 800 * s18),
    "page_largeur": R(600 * s18), "page_hauteur": R(800 * s18),
    "matrice": L(s18, 0, 0, s18, (1000 - 480 * s18) / 2 - 0.1 * 600 * s18, -0.05 * 800 * s18),
}
placement_B1 = dict(placement_B0, boite=L(0.1, 0.05, 0.9, 0.5), boite_lecture=L(0.1, 0.05, 0.9, 0.5),
                    hauteur=R(360 * s18))
pages_B = [
    {"taille": [600, 800], "rotation": 0, "rognage": None, "rognage_auto": [0.1, 0.05, 0.9, 0.95]},
    {"taille": [600, 800], "rotation": 0, "rognage": None, "rognage_auto": [0.15, 0.05, 0.85, 0.5]},
]

s_e1 = 50 / 21
s_j = 800 / 480

contrat = {
    "version": 1,
    "description": (
        "Géométrie des pages (architecture §5.3 et §5.5) : repère PDF -> repère des annotations -> repère de "
        "lecture, mise en page d'une partie (rognage, rotation, échelle commune), rectangles à dessiner pour "
        "chaque écran de la navigation (une page, deux pages, demi-page, défilement), point touché -> point "
        "normalisé, tailles des annotations. Python : bibliotheque/geometrie.py ; Kotlin : noyau ; "
        "JavaScript : lecteur web. Chaque section est une liste de cas {nom, entree, attendu}."
    ),
    "tolerance": 1e-6,
    "reperes": {
        "pdf": "Espace utilisateur du fichier, en points (1/72 de pouce), origine en bas à gauche, y vers le haut.",
        "annotations": (
            "§5.5 : boîte visible = CropBox ∩ MediaBox (boîtes normalisées, héritage des nœuds /Pages résolu ; "
            "sans CropBox ou intersection vide : MediaBox), tournée selon le /Rotate du PDF (sens horaire), "
            "/UserUnit ignoré ; (0, 0) en haut à gauche, (1, 1) en bas à droite. C'est ce que rendent PDFium "
            "(Android, pypdfium2) et pdf.js. Les annotations (§5.5) et les rognages (§5.3) sont dans ce repère."
        ),
        "lecture": (
            "§5.3 : le repère des annotations tourné de Partie.pages[i].rotation (sens horaire), page entière, "
            "avant rognage : la page à l'endroit. La coupure de la demi-page et le cible_y d'un lien sont des "
            "ordonnées de ce repère (égales à celles du repère des annotations quand rotation = 0)."
        ),
        "ecran": "Pixels de la zone d'affichage, (0, 0) en haut à gauche.",
    },
    "precisions": [
        "Tourner un point normalisé (u, v) de 90° : (1 − v, u) ; de 180° : (1 − u, 1 − v) ; de 270° : (v, 1 − u). "
        "Repère PDF -> annotations : s = (x − x0) / (x1 − x0), t = (y1 − y) / (y1 − y0), puis tourner (s, t) du "
        "/Rotate. Annotations -> lecture : tourner de la rotation d'affichage.",
        "/Rotate : multiple de 90 ramené entre 0 et 270 (−90 -> 270, 450 -> 90) ; valeur non multiple de 90 "
        "(PDF non conforme) : 0, comme pdf.js (PDFium s'en écarte au-delà de 90°, ces PDF ne sont pas pris en charge).",
        "Rognage d'une page : coordonnées ramenées entre 0 et 1, puis boîte ignorée si x1 ≤ x0 ou y1 ≤ y0 ; "
        "« rognage » sinon « rognage_auto » sinon [0, 0, 1, 1]. Coupure : « coupure » sinon « coupure_auto » "
        "sinon 0,5 (une valeur hors de [0, 1] est ignorée).",
        "Règle 2 (sauf rognage_independant) : dans le repère de lecture, x0 = minimum et x1 = maximum des boîtes "
        "« rognage_auto » valides des pages sans rognage manuel ; ces deux valeurs remplacent x0 et x1 de toutes "
        "les pages sans rognage manuel (y compris celles sans rognage_auto, qui gardent y0 = 0 et y1 = 1). Sans "
        "aucune boîte automatique, rien ne change. Le résultat « boite » est reconverti dans le repère des annotations.",
        "Règle 3 : dimensions d'une boîte en points = largeur et hauteur de la boîte de lecture × largeur et hauteur "
        "de la page à l'endroit (taille du repère des annotations, échangée pour une rotation de 90 ou 270). "
        "Échelle commune = min(largeur zone / plus grande largeur, hauteur zone / plus grande hauteur) ; en "
        "défilement : largeur zone / plus grande largeur. rognage_independant : la même formule, page par page.",
        "Règle 4 : x = (largeur zone − largeur affichée) / 2, y = 0 ; page_x = x − x0_lecture × page_largeur, "
        "page_y = y − y0_lecture × page_hauteur (la page entière à l'endroit, en pixels).",
        "Zone d'une page : l'écran entier (une page, demi-page, défilement) ou une moitié de largeur (deux pages : "
        "la page de droite est décalée de largeur écran / 2).",
        "matrice [a, b, c, d, e, f] (comme Canvas 2D setTransform ; Android : Matrix.setValues([a, c, e, b, d, f, "
        "0, 0, 1])) : envoie un point de la page en points du repère des annotations (origine en haut à gauche) "
        "sur l'écran : x = a·X + c·Y + e, y = b·X + d·Y + f. Rotation 0 : [s, 0, 0, s, page_x, page_y] ; 90 : "
        "[0, s, −s, 0, page_x + s·H, page_y] ; 180 : [−s, 0, 0, −s, page_x + s·L, page_y + s·H] ; 270 : "
        "[0, −s, s, 0, page_x, page_y + s·L] (L × H = taille du repère des annotations).",
        "Dessin : chaque morceau = la page entière placée (page_x, page_y, matrice) vue à travers « decoupe » "
        "[x0, y0, x1, y1] (pixels de l'écran). Une page : la boîte affichée. Défilement : la boîte décalée de y "
        "(donné par la navigation) et limitée à l'écran. Demi-page : ligne = y + (coupure de la page du bas, "
        "ramenée dans sa boîte, − y0_lecture) × page_hauteur ; la page du bas est à sa place, visible de la ligne "
        "à son bas ; la page du haut est à sa place pleine page, visible de 0 jusqu'à min(sa propre coupure "
        "ramenée dans sa boîte, ligne) ; un trait est tracé à « separation » = ligne.",
        "Point touché -> repère : lecture = ((x − page_x) / page_largeur, (y − page_y) / page_hauteur), puis "
        "rotation inverse. Le point peut sortir de [0, 1] ; « dans_boite » dit s'il tombe dans la boîte de la "
        "page (repère des annotations, bords compris).",
        "Tailles (§5.5) : largeur de page = largeur du repère des annotations (page entière, en points), quelle "
        "que soit la rotation d'affichage ou le rognage ; trait = épaisseur × (0,5 + 0,5 × pression) × largeur "
        "de page × échelle (pression absente : 1, ramenée entre 0 et 1) ; texte et symbole : hauteur = taille × "
        "largeur de page × échelle ; lien : x et largeur en fraction de la largeur, y et hauteur en fraction de "
        "la hauteur du repère des annotations.",
    ],
    "rotation_pdf": [
        {"entree": v, "attendu": a}
        for v, a in [(None, 0), (0, 0), (90, 90), (180, 180), (270, 270), (360, 0), (450, 90), (-90, 270),
                     (-180, 180), (-270, 90), (-360, 0), (45, 0), (-45, 0)]
    ],
    "boite_visible": [
        {"nom": "sans CropBox", "entree": {"mediabox": [0, 0, 600, 800], "cropbox": None}, "attendu": [0, 0, 600, 800]},
        {"nom": "CropBox décalée", "entree": {"mediabox": [0, 0, 600, 800], "cropbox": [100, 100, 500, 700]},
         "attendu": [100, 100, 500, 700]},
        {"nom": "CropBox qui dépasse une MediaBox hors origine", "entree": {"mediabox": [100, 50, 700, 850],
         "cropbox": [0, 0, 400, 500]}, "attendu": [100, 50, 400, 500]},
        {"nom": "MediaBox écrite à l'envers", "entree": {"mediabox": [600, 800, 0, 0], "cropbox": None},
         "attendu": [0, 0, 600, 800]},
        {"nom": "CropBox écrite à l'envers", "entree": {"mediabox": [0, 0, 600, 800], "cropbox": [500, 700, 100, 100]},
         "attendu": [100, 100, 500, 700]},
        {"nom": "CropBox plus grande que la MediaBox", "entree": {"mediabox": [0, 0, 600, 800],
         "cropbox": [-10, -10, 610, 810]}, "attendu": [0, 0, 600, 800]},
        {"nom": "CropBox hors de la MediaBox : MediaBox", "entree": {"mediabox": [0, 0, 600, 800],
         "cropbox": [700, 900, 800, 1000]}, "attendu": [0, 0, 600, 800]},
        {"nom": "intersection sans largeur : MediaBox", "entree": {"mediabox": [0, 0, 600, 800],
         "cropbox": [600, 0, 700, 800]}, "attendu": [0, 0, 600, 800]},
    ],
    "repere": [
        {"nom": "/Rotate 0", "entree": {"boite": [0, 0, 600, 800], "rotate": 0, "point_pdf": [60, 760]},
         "attendu": {"taille": [600, 800], "point": [0.1, 0.05]}},
        {"nom": "/Rotate 90, CropBox décalée", "entree": {"boite": [100, 100, 500, 700], "rotate": 90,
         "point_pdf": [150, 640]}, "attendu": {"taille": [600, 400], "point": [0.9, 0.125]},
         "explication": "s = 50/400 = 0,125 ; t = 60/600 = 0,1 ; 90° : (1 − t, s)."},
        {"nom": "/Rotate 90 : le coin haut gauche du PDF passe en haut à droite", "entree": {"boite": [100, 100, 500, 700],
         "rotate": 90, "point_pdf": [100, 700]}, "attendu": {"taille": [600, 400], "point": [1, 0]}},
        {"nom": "/Rotate 180, CropBox décalée", "entree": {"boite": [50, 200, 550, 800], "rotate": 180,
         "point_pdf": [100, 740]}, "attendu": {"taille": [500, 600], "point": [0.9, 0.9]}},
        {"nom": "/Rotate 270", "entree": {"boite": [0, 0, 600, 800], "rotate": 270, "point_pdf": [60, 720]},
         "attendu": {"taille": [800, 600], "point": [0.1, 0.9]}, "explication": "s = 0,1 ; t = 0,1 ; 270° : (t, 1 − s)."},
        {"nom": "/Rotate −90 = 270", "entree": {"boite": [0, 0, 600, 800], "rotate": -90, "point_pdf": [0, 800]},
         "attendu": {"taille": [800, 600], "point": [0, 1]}},
        {"nom": "boîte hors origine", "entree": {"boite": [100, 50, 400, 500], "rotate": 0, "point_pdf": [130, 455]},
         "attendu": {"taille": [300, 450], "point": [0.1, 0.1]}},
        {"nom": "boîte écrite à l'envers", "entree": {"boite": [400, 500, 100, 50], "rotate": 0, "point_pdf": [130, 455]},
         "attendu": {"taille": [300, 450], "point": [0.1, 0.1]}},
        {"nom": "point hors de la page", "entree": {"boite": [0, 0, 600, 800], "rotate": 0, "point_pdf": [-60, 880]},
         "attendu": {"taille": [600, 800], "point": [-0.1, -0.1]}},
    ],
    "lecture": [
        {"nom": f"point, rotation {r}", "entree": {"rotation": r, "point": [0.2, 0.1]}, "attendu": {"point": p}}
        for r, p in [(0, [0.2, 0.1]), (90, [0.9, 0.2]), (180, [0.8, 0.9]), (270, [0.1, 0.8])]
    ] + [
        {"nom": f"boîte, rotation {r}", "entree": {"rotation": r, "boite": [0.1, 0.2, 0.5, 0.6]}, "attendu": {"boite": b}}
        for r, b in [(0, [0.1, 0.2, 0.5, 0.6]), (90, [0.4, 0.1, 0.8, 0.5]), (180, [0.5, 0.4, 0.9, 0.8]),
                     (270, [0.2, 0.5, 0.6, 0.9])]
    ] + [
        {"nom": "rotation interdite", "entree": {"rotation": 45, "point": [0.2, 0.1]}, "attendu": {"erreur": "rotation"}},
    ],
    "reglages": [
        {"nom": "rien", "entree": {}, "attendu": {"boite": [0, 0, 1, 1], "coupure": 0.5}},
        {"nom": "le rognage manuel prime", "entree": {"rognage": [0.1, 0.1, 0.9, 0.9], "rognage_auto": [0.2, 0.2, 0.8, 0.8],
         "coupure": 0.6, "coupure_auto": 0.53}, "attendu": {"boite": [0.1, 0.1, 0.9, 0.9], "coupure": 0.6}},
        {"nom": "automatiques", "entree": {"rognage": None, "rognage_auto": [0.05, 0.04, 0.95, 0.96], "coupure": None,
         "coupure_auto": 0.53}, "attendu": {"boite": [0.05, 0.04, 0.95, 0.96], "coupure": 0.53}},
        {"nom": "rognage sans largeur ignoré", "entree": {"rognage": [0.5, 0.1, 0.5, 0.9], "rognage_auto": [0.2, 0.2, 0.8, 0.8]},
         "attendu": {"boite": [0.2, 0.2, 0.8, 0.8], "coupure": 0.5}},
        {"nom": "rognage à l'envers ignoré", "entree": {"rognage": [0.9, 0.1, 0.1, 0.9]},
         "attendu": {"boite": [0, 0, 1, 1], "coupure": 0.5}},
        {"nom": "rognage ramené dans la page", "entree": {"rognage": [-0.1, 0.1, 1.2, 0.9]},
         "attendu": {"boite": [0, 0.1, 1, 0.9], "coupure": 0.5}},
        {"nom": "coupure hors de la page ignorée", "entree": {"coupure": 1.5, "coupure_auto": -0.1},
         "attendu": {"boite": [0, 0, 1, 1], "coupure": 0.5}},
        {"nom": "coupure 0 acceptée", "entree": {"coupure": 0, "coupure_auto": 0.53},
         "attendu": {"boite": [0, 0, 1, 1], "coupure": 0}},
    ],
    "mise_en_page": [
        {
            "nom": "une page sans rognage",
            "entree": {"ecran": [1200, 800], "disposition": "une_page", "rognage_independant": False,
                       "pages": [{"taille": [600, 800], "rotation": 0, "rognage": None, "rognage_auto": None}]},
            "attendu": [{"boite": [0, 0, 1, 1], "boite_lecture": [0, 0, 1, 1], "echelle": 1, "x": 300, "y": 0,
                         "largeur": 600, "hauteur": 800, "page_x": 300, "page_y": 0, "page_largeur": 600,
                         "page_hauteur": 800, "matrice": [1, 0, 0, 1, 300, 0]}],
        },
        {
            "nom": "rognage automatique : bords alignés et échelle commune",
            "explication": "x0 = min(0,1 ; 0,15), x1 = max(0,9 ; 0,85) ; boîtes 480 × 720 et 480 × 360 points ; "
                           "échelle = min(1000/480, 1000/720) = 25/18 pour les deux pages.",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": pages_B},
            "attendu": [placement_B0, placement_B1],
        },
        {
            "nom": "le rognage manuel prime et ne s'aligne pas",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": [
                pages_B[0], dict(pages_B[1], rognage=[0.3, 0.2, 0.7, 0.6])]},
            "attendu": [
                dict(placement_B0, boite=L(0.1, 0.05, 0.9, 0.95)),
                {"boite": L(0.3, 0.2, 0.7, 0.6), "boite_lecture": L(0.3, 0.2, 0.7, 0.6), "echelle": R(s18),
                 "x": R((1000 - 240 * s18) / 2), "y": 0.0, "largeur": R(240 * s18), "hauteur": R(320 * s18),
                 "page_x": R((1000 - 240 * s18) / 2 - 0.3 * 600 * s18), "page_y": R(-0.2 * 800 * s18),
                 "page_largeur": R(600 * s18), "page_hauteur": R(800 * s18),
                 "matrice": L(s18, 0, 0, s18, (1000 - 240 * s18) / 2 - 0.3 * 600 * s18, -0.2 * 800 * s18)},
            ],
        },
        {
            "nom": "page sans rognage automatique alignée sur les autres",
            "explication": "La page 2 (sans boîte automatique) prend x0 = 0,1 et x1 = 0,9, et garde y0 = 0, y1 = 1 ; "
                           "échelle = min(1000/480, 1000/800) = 1,25.",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": [
                pages_B[0], {"taille": [600, 800], "rotation": 0, "rognage": None, "rognage_auto": None}]},
            "attendu": [
                {"boite": L(0.1, 0.05, 0.9, 0.95), "boite_lecture": L(0.1, 0.05, 0.9, 0.95), "echelle": 1.25,
                 "x": 200, "y": 0, "largeur": 600, "hauteur": 900, "page_x": 125, "page_y": -50,
                 "page_largeur": 750, "page_hauteur": 1000, "matrice": [1.25, 0, 0, 1.25, 125, -50]},
                {"boite": L(0.1, 0, 0.9, 1), "boite_lecture": L(0.1, 0, 0.9, 1), "echelle": 1.25,
                 "x": 200, "y": 0, "largeur": 600, "hauteur": 1000, "page_x": 125, "page_y": 0,
                 "page_largeur": 750, "page_hauteur": 1000, "matrice": [1.25, 0, 0, 1.25, 125, 0]},
            ],
        },
        {
            "nom": "rognage indépendant : chaque page a son échelle",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": True, "pages": pages_B},
            "attendu": [
                placement_B0,
                {"boite": L(0.15, 0.05, 0.85, 0.5), "boite_lecture": L(0.15, 0.05, 0.85, 0.5), "echelle": R(s_e1),
                 "x": 0, "y": 0, "largeur": 1000, "hauteur": R(360 * s_e1), "page_x": R(-0.15 * 600 * s_e1),
                 "page_y": R(-0.05 * 800 * s_e1), "page_largeur": R(600 * s_e1), "page_hauteur": R(800 * s_e1),
                 "matrice": L(s_e1, 0, 0, s_e1, -0.15 * 600 * s_e1, -0.05 * 800 * s_e1)},
            ],
        },
        {
            "nom": "pages de tailles différentes : même échelle, les petites restent petites",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": [
                {"taille": [600, 800], "rotation": 0, "rognage": None, "rognage_auto": None},
                {"taille": [800, 600], "rotation": 0, "rognage": None, "rognage_auto": None},
                {"taille": [300, 400], "rotation": 0, "rognage": None, "rognage_auto": None}]},
            "attendu": [
                {"boite": [0, 0, 1, 1], "boite_lecture": [0, 0, 1, 1], "echelle": 1.25, "x": 125, "y": 0,
                 "largeur": 750, "hauteur": 1000, "page_x": 125, "page_y": 0, "page_largeur": 750,
                 "page_hauteur": 1000, "matrice": [1.25, 0, 0, 1.25, 125, 0]},
                {"boite": [0, 0, 1, 1], "boite_lecture": [0, 0, 1, 1], "echelle": 1.25, "x": 0, "y": 0,
                 "largeur": 1000, "hauteur": 750, "page_x": 0, "page_y": 0, "page_largeur": 1000,
                 "page_hauteur": 750, "matrice": [1.25, 0, 0, 1.25, 0, 0]},
                {"boite": [0, 0, 1, 1], "boite_lecture": [0, 0, 1, 1], "echelle": 1.25, "x": 312.5, "y": 0,
                 "largeur": 375, "hauteur": 500, "page_x": 312.5, "page_y": 0, "page_largeur": 375,
                 "page_hauteur": 500, "matrice": [1.25, 0, 0, 1.25, 312.5, 0]},
            ],
        },
        {
            "nom": "rotation d'affichage 90° avec rognage",
            "explication": "Page à l'endroit 800 × 600 ; boîte de lecture [0,05 ; 0,1 ; 0,95 ; 0,9] = 720 × 480 points ; "
                           "échelle = min(1000/720, 1000/480) = 25/18 ; matrice e = page_x + s × 800.",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": [
                {"taille": [600, 800], "rotation": 90, "rognage": None, "rognage_auto": [0.1, 0.05, 0.9, 0.95]}]},
            "attendu": [{"boite": L(0.1, 0.05, 0.9, 0.95), "boite_lecture": L(0.05, 0.1, 0.95, 0.9),
                         "echelle": R(s18), "x": 0, "y": 0, "largeur": 1000, "hauteur": R(480 * s18),
                         "page_x": R(-0.05 * 800 * s18), "page_y": R(-0.1 * 600 * s18),
                         "page_largeur": R(800 * s18), "page_hauteur": R(600 * s18),
                         "matrice": L(0, s18, -s18, 0, -0.05 * 800 * s18 + 800 * s18, -0.1 * 600 * s18)}],
        },
        {
            "nom": "rotations mélangées : alignement dans le repère de lecture",
            "explication": "Page 2 tournée de 90° : boîte de lecture [0,2 ; 0,05 ; 0,8 ; 0,95], élargie à x0 = 0,1 et "
                           "x1 = 0,9 comme la page 1 ; dimensions 480 × 720 et 640 × 540 points ; échelle 25/18.",
            "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": [
                pages_B[0], {"taille": [600, 800], "rotation": 90, "rognage": None, "rognage_auto": [0.05, 0.2, 0.95, 0.8]}]},
            "attendu": [
                placement_B0,
                {"boite": L(0.05, 0.1, 0.95, 0.9), "boite_lecture": L(0.1, 0.05, 0.9, 0.95), "echelle": R(s18),
                 "x": R((1000 - 640 * s18) / 2), "y": 0, "largeur": R(640 * s18), "hauteur": R(540 * s18),
                 "page_x": R((1000 - 640 * s18) / 2 - 0.1 * 800 * s18), "page_y": R(-0.05 * 600 * s18),
                 "page_largeur": R(800 * s18), "page_hauteur": R(600 * s18),
                 "matrice": L(0, s18, -s18, 0, (1000 - 640 * s18) / 2 - 0.1 * 800 * s18 + 800 * s18, -0.05 * 600 * s18)},
            ],
        },
        {
            "nom": "deux pages : chaque page dans une moitié d'écran",
            "entree": {"ecran": [2000, 1000], "disposition": "deux_pages", "rognage_independant": False, "pages": pages_B},
            "attendu": [placement_B0, placement_B1],
        },
        {
            "nom": "défilement : la largeur est remplie",
            "explication": "échelle = 800 / 480 (plus grande largeur de boîte) ; la hauteur n'est pas limitée.",
            "entree": {"ecran": [800, 1000], "disposition": "defilement", "rognage_independant": False, "pages": pages_B},
            "attendu": [
                {"boite": L(0.1, 0.05, 0.9, 0.95), "boite_lecture": L(0.1, 0.05, 0.9, 0.95), "echelle": R(s_j),
                 "x": 0, "y": 0, "largeur": 800, "hauteur": R(720 * s_j), "page_x": R(-0.1 * 600 * s_j),
                 "page_y": R(-0.05 * 800 * s_j), "page_largeur": R(600 * s_j), "page_hauteur": R(800 * s_j),
                 "matrice": L(s_j, 0, 0, s_j, -0.1 * 600 * s_j, -0.05 * 800 * s_j)},
                {"boite": L(0.1, 0.05, 0.9, 0.5), "boite_lecture": L(0.1, 0.05, 0.9, 0.5), "echelle": R(s_j),
                 "x": 0, "y": 0, "largeur": 800, "hauteur": R(360 * s_j), "page_x": R(-0.1 * 600 * s_j),
                 "page_y": R(-0.05 * 800 * s_j), "page_largeur": R(600 * s_j), "page_hauteur": R(800 * s_j),
                 "matrice": L(s_j, 0, 0, s_j, -0.1 * 600 * s_j, -0.05 * 800 * s_j)},
            ],
        },
        {
            "nom": "rognage sans largeur ignoré au profit du rognage automatique",
            "entree": {"ecran": [800, 800], "disposition": "une_page", "rognage_independant": False, "pages": [
                {"taille": [600, 800], "rotation": 0, "rognage": [0.5, 0.1, 0.5, 0.9], "rognage_auto": [0.1, 0.1, 0.9, 0.9]}]},
            "attendu": [{"boite": L(0.1, 0.1, 0.9, 0.9), "boite_lecture": L(0.1, 0.1, 0.9, 0.9), "echelle": 1.25,
                         "x": 100, "y": 0, "largeur": 600, "hauteur": 800, "page_x": 25, "page_y": -100,
                         "page_largeur": 750, "page_hauteur": 1000, "matrice": [1.25, 0, 0, 1.25, 25, -100]}],
        },
    ],
}


def morceau(position, page, place, placement, decoupe, dx=0.0, dy=0.0):
    a, b, c, d, e, f = placement["matrice"]
    return {"position": position, "page": page, "place": place, "page_x": R(placement["page_x"] + dx),
            "page_y": R(placement["page_y"] + dy), "page_largeur": placement["page_largeur"],
            "page_hauteur": placement["page_hauteur"], "echelle": placement["echelle"],
            "matrice": L(a, b, c, d, e + dx, f + dy), "decoupe": L(*decoupe)}


xB = (1000 - 480 * s18) / 2
haut_page = 800 * s18  # page_hauteur des cas B
dJ0 = {"page_x": -0.1 * 600 * s_j, "page_y": -0.05 * 800 * s_j, "page_largeur": R(600 * s_j),
       "page_hauteur": R(800 * s_j), "echelle": R(s_j), "matrice": [s_j, 0, 0, s_j, -0.1 * 600 * s_j, -0.05 * 800 * s_j]}

contrat["dessin"] = [
    {
        "nom": "une page",
        "entree": {"ecran": [1200, 800], "disposition": "une_page", "rognage_independant": False,
                   "pages": contrat["mise_en_page"][0]["entree"]["pages"], "coupures": [0.5],
                   "ecran_navigation": [{"position": 0, "page": 0, "place": "entiere"}]},
        "attendu": {"separation": None, "morceaux": [
            {"position": 0, "page": 0, "place": "entiere", "page_x": 300, "page_y": 0, "page_largeur": 600,
             "page_hauteur": 800, "echelle": 1, "matrice": [1, 0, 0, 1, 300, 0], "decoupe": [300, 0, 900, 800]}]},
    },
    {
        "nom": "deux pages : la page de droite décalée d'une demi-largeur",
        "entree": {"ecran": [2000, 1000], "disposition": "deux_pages", "rognage_independant": False, "pages": pages_B,
                   "coupures": [0.5, 0.5],
                   "ecran_navigation": [{"position": 0, "page": 0, "place": "gauche"},
                                        {"position": 1, "page": 1, "place": "droite"}]},
        "attendu": {"separation": None, "morceaux": [
            morceau(0, 0, "gauche", placement_B0, (xB, 0, xB + 480 * s18, 1000)),
            morceau(1, 1, "droite", placement_B1, (xB + 1000, 0, xB + 1000 + 480 * s18, 360 * s18), dx=1000)]},
    },
    {
        "nom": "demi-page : haut de la page suivante jusqu'à sa coupure, bas de la page en cours à sa place",
        "explication": "ligne = (0,5 − 0,05) × 1111,11 = 500 ; haut visible jusqu'à (0,3 − 0,05) × 1111,11 = 277,78.",
        "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": pages_B,
                   "coupures": [0.5, 0.3],
                   "ecran_navigation": [{"position": 1, "page": 1, "place": "haut"},
                                        {"position": 0, "page": 0, "place": "bas"}]},
        "attendu": {"separation": R((0.5 - 0.05) * haut_page), "morceaux": [
            morceau(1, 1, "haut", placement_B1, (xB, 0, xB + 480 * s18, (0.3 - 0.05) * haut_page)),
            morceau(0, 0, "bas", placement_B0, (xB, (0.5 - 0.05) * haut_page, xB + 480 * s18, 1000))]},
    },
    {
        "nom": "demi-page : le haut est rogné à la ligne de séparation",
        "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": pages_B,
                   "coupures": [0.2, 0.45],
                   "ecran_navigation": [{"position": 1, "page": 1, "place": "haut"},
                                        {"position": 0, "page": 0, "place": "bas"}]},
        "attendu": {"separation": R((0.2 - 0.05) * haut_page), "morceaux": [
            morceau(1, 1, "haut", placement_B1, (xB, 0, xB + 480 * s18, (0.2 - 0.05) * haut_page)),
            morceau(0, 0, "bas", placement_B0, (xB, (0.2 - 0.05) * haut_page, xB + 480 * s18, 1000))]},
    },
    {
        "nom": "demi-page : coupures hors des boîtes ramenées à leurs bords",
        "explication": "Coupure du bas 0,98 ramenée à 0,95 (ligne = 1000) ; coupure du haut 0,6 ramenée à 0,5 (500).",
        "entree": {"ecran": [1000, 1000], "disposition": "une_page", "rognage_independant": False, "pages": pages_B,
                   "coupures": [0.98, 0.6],
                   "ecran_navigation": [{"position": 1, "page": 1, "place": "haut"},
                                        {"position": 0, "page": 0, "place": "bas"}]},
        "attendu": {"separation": R((0.95 - 0.05) * haut_page), "morceaux": [
            morceau(1, 1, "haut", placement_B1, (xB, 0, xB + 480 * s18, (0.5 - 0.05) * haut_page)),
            morceau(0, 0, "bas", placement_B0, (xB, (0.95 - 0.05) * haut_page, xB + 480 * s18, 1000))]},
    },
    {
        "nom": "défilement : pages empilées, découpées par l'écran",
        "explication": "Décalage 300 : la page 1 (1200 px de haut) commence à −300, la page 2 à 900.",
        "entree": {"ecran": [800, 1000], "disposition": "defilement", "rognage_independant": False, "pages": pages_B,
                   "coupures": [0.5, 0.5],
                   "ecran_navigation": [{"position": 0, "page": 0, "place": "defilement", "y": -300},
                                        {"position": 1, "page": 1, "place": "defilement", "y": 900}]},
        "attendu": {"separation": None, "morceaux": [
            morceau(0, 0, "defilement", dJ0, (0, 0, 800, 900), dy=-300),
            morceau(1, 1, "defilement", dJ0, (0, 900, 800, 1000), dy=900)]},
    },
]

contrat["point_touche"] = [
    {
        "nom": "page simple",
        "entree": {"pdf": {"mediabox": [0, 0, 600, 800], "cropbox": None, "rotate": 0},
                   "reglages": {"rotation": 0, "rognage": None, "rognage_auto": None}, "ecran": [1200, 800],
                   "toucher": [360, 40]},
        "attendu": {"repere": [0.1, 0.05], "pdf": [60, 760], "dans_boite": True},
    },
    {
        "nom": "toucher hors de la page",
        "entree": {"pdf": {"mediabox": [0, 0, 600, 800], "cropbox": None, "rotate": 0},
                   "reglages": {"rotation": 0, "rognage": None, "rognage_auto": None}, "ecran": [1200, 800],
                   "toucher": [100, 400]},
        "attendu": {"repere": L(-1 / 3, 0.5), "pdf": [-200, 400], "dans_boite": False},
    },
    {
        "nom": "/Rotate 90, CropBox décalée, rotation d'affichage 90 et rognage manuel",
        "explication": "Repère 600 × 400, page à l'endroit 400 × 600, boîte de lecture [0,5 ; 0,5 ; 1 ; 1] = "
                       "200 × 300 points, échelle 10/3, page_x = −500, page_y = −1000 ; lecture (0,75 ; 0,75) -> "
                       "repère (0,75 ; 0,25) -> PDF (200 ; 550).",
        "entree": {"pdf": {"mediabox": [0, 0, 600, 800], "cropbox": [100, 100, 500, 700], "rotate": 90},
                   "reglages": {"rotation": 90, "rognage": [0.5, 0, 1, 0.5], "rognage_auto": None}, "ecran": [1000, 1000],
                   "toucher": [500, 500]},
        "attendu": {"repere": [0.75, 0.25], "pdf": [200, 550], "dans_boite": True},
    },
    {
        "nom": "/Rotate 270 et rognage automatique",
        "explication": "Repère 800 × 600 ; boîte 640 × 480 points ; échelle 1,5625 ; page_x = −125, page_y = −93,75 ; "
                       "lecture (0,4 ; 0,5) = repère ; PDF : (s, t) = (0,5 ; 0,4) -> (300 ; 480).",
        "entree": {"pdf": {"mediabox": [0, 0, 600, 800], "cropbox": None, "rotate": 270},
                   "reglages": {"rotation": 0, "rognage": None, "rognage_auto": [0.1, 0.1, 0.9, 0.9]}, "ecran": [1000, 1000],
                   "toucher": [375, 375]},
        "attendu": {"repere": [0.4, 0.5], "pdf": [300, 480], "dans_boite": True},
    },
    {
        "nom": "/Rotate 180 compensé par une rotation d'affichage de 180",
        "entree": {"pdf": {"mediabox": [0, 0, 600, 800], "cropbox": [50, 200, 550, 800], "rotate": 180},
                   "reglages": {"rotation": 180, "rognage": None, "rognage_auto": None}, "ecran": [500, 600],
                   "toucher": [100, 60]},
        "attendu": {"repere": [0.8, 0.9], "pdf": [150, 740], "dans_boite": True},
    },
]

contrat["tailles"] = [
    {"nom": "trait, pression 1", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 1, "taille_page": [600, 800], "echelle": 1}, "attendu": 1.8},
    {"nom": "trait, pression 0", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 0, "taille_page": [600, 800], "echelle": 1}, "attendu": 0.9},
    {"nom": "trait, pression 0,5", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 0.5, "taille_page": [600, 800], "echelle": 1}, "attendu": R(0.003 * 0.75 * 600)},
    {"nom": "trait, pression absente = 1", "entree": {"type": "trait", "epaisseur": 0.003, "pression": None, "taille_page": [600, 800], "echelle": 1}, "attendu": 1.8},
    {"nom": "trait, pression ramenée à 1", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 1.5, "taille_page": [600, 800], "echelle": 1}, "attendu": 1.8},
    {"nom": "trait à l'écran, échelle 2", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 1, "taille_page": [600, 800], "echelle": 2}, "attendu": 3.6},
    {"nom": "trait sur une page en paysage : largeur du repère des annotations", "entree": {"type": "trait", "epaisseur": 0.003, "pression": 1, "taille_page": [800, 600], "echelle": 1}, "attendu": 2.4},
    {"nom": "texte", "entree": {"type": "texte", "taille": 0.025, "taille_page": [600, 800], "echelle": 1.25}, "attendu": 18.75},
    {"nom": "symbole", "entree": {"type": "symbole", "taille": 0.04, "taille_page": [600, 800], "echelle": 1}, "attendu": 24},
    {"nom": "lien", "entree": {"type": "lien", "donnees": {"x": 0.5, "y": 0.25, "largeur": 0.1, "hauteur": 0.05}, "taille_page": [600, 800], "echelle": 1}, "attendu": [300, 200, 60, 40]},
]

texte = json.dumps(contrat, ensure_ascii=False, indent=1) + "\n"
open(sys.argv[1], "w", encoding="utf-8").write(texte)
print(len(texte))
