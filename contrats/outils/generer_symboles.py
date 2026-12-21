"""
Régénère contrats/symboles/*.svg : glyphes de Bravura (SMuFL, licence OFL) et quelques dessins simples.
Sortie : viewBox 0 0 100 100, uniquement des <path d="..."> en commandes absolues M L Q C Z,
remplissage noir, règle « nonzero » (voir symboles/LISEZMOI.md).
Demande fontTools (hors requirements du serveur) et Bravura.otf (github.com/steinbergmedia/bravura) :
    python -I generer_symboles.py Bravura.otf ../symboles
"""
import math
import os
import sys

from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.boundsPen import BoundsPen

police = TTFont(sys.argv[1])
sortie = sys.argv[2]
glyphes = police.getGlyphSet()
cmap = police.getBestCmap()

def contours(code):
    stylo = RecordingPen()
    glyphes[cmap[code]].draw(stylo)
    bornes = BoundsPen(glyphes)
    glyphes[cmap[code]].draw(bornes)
    return stylo.value, bornes.bounds

def nombre(v):
    texte = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if texte in ("-0", "") else texte

def chemin_glyphe(enregistrement, echelle, dx, dy):
    """Coordonnées de police (y vers le haut) -> SVG (y vers le bas)."""
    def p(x, y):
        return f"{nombre(x * echelle + dx)} {nombre(-y * echelle + dy)}"
    morceaux = []
    for operation, points in enregistrement:
        if operation == "moveTo":
            morceaux.append("M" + p(*points[0]))
        elif operation == "lineTo":
            morceaux.append("L" + p(*points[0]))
        elif operation == "curveTo":
            morceaux.append("C" + " ".join(p(*pt) for pt in points))
        elif operation == "qCurveTo":
            # Suites de quadratiques TrueType : points implicites au milieu.
            pts = list(points)
            for i in range(len(pts) - 1):
                controle = pts[i]
                fin = pts[i + 1] if i == len(pts) - 2 else ((pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2)
                morceaux.append("Q" + p(*controle) + " " + p(*fin))
        elif operation in ("closePath", "endPath"):
            morceaux.append("Z")
        else:
            raise ValueError(operation)
    return "".join(morceaux)

def ecrire(nom, chemins, titre):
    corps = "".join(f'<path d="{d}"/>' for d in chemins)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" fill="#000000" fill-rule="nonzero">'
           f"<title>{titre}</title>{corps}</svg>\n")
    with open(os.path.join(sortie, f"{nom}.svg"), "w", encoding="utf-8") as f:
        f.write(svg)

def famille(elements, cote_max, titre_famille):
    """Même échelle pour toute la famille (les lettres d'un « p » et d'un « fff » ont la même taille)."""
    donnees = {nom: contours(code) for nom, (code, _) in elements.items()}
    largeur = max(b[2] - b[0] for _, b in donnees.values())
    hauteur = max(b[3] - b[1] for _, b in donnees.values())
    echelle = cote_max / max(largeur, hauteur)
    for nom, (enregistrement, (x0, y0, x1, y1)) in donnees.items():
        dx = 50 - (x0 + x1) / 2 * echelle
        dy = 50 + (y0 + y1) / 2 * echelle
        ecrire(nom, [chemin_glyphe(enregistrement, echelle, dx, dy)], elements[nom][1])

famille({
    "pp": (0xE52B, "pianissimo"), "p": (0xE520, "piano"), "mp": (0xE52C, "mezzo piano"),
    "mf": (0xE52D, "mezzo forte"), "f": (0xE522, "forte"), "ff": (0xE52F, "fortissimo"),
    "fff": (0xE530, "fortississimo"), "sfz": (0xE539, "sforzato"),
}, 92, "nuances")
famille({"diese": (0xE262, "dièse"), "bemol": (0xE260, "bémol"), "becarre": (0xE261, "bécarre")}, 88, "altérations")
famille({f"doigte_{n}": (0xED10 + n, f"doigté {n}") for n in range(1, 6)}, 80, "doigtés")
famille({"point_orgue": (0xE4C0, "point d'orgue")}, 90, "")
famille({"respiration": (0xE4CE, "respiration")}, 70, "")
famille({"accent": (0xE4A0, "accent")}, 80, "")

# ----------------------------------------------------------------- dessins simples
def polygone(points):
    return "M" + "L".join(f"{nombre(x)} {nombre(y)}" for x, y in points) + "Z"

def cercle(cx, cy, r, sens_horaire=True):
    """Cercle en 4 cubiques ; le sens permet de creuser un anneau (règle nonzero)."""
    k = 0.5522847498 * r
    if sens_horaire:  # haut -> droite -> bas -> gauche (y vers le bas)
        return (f"M{nombre(cx)} {nombre(cy - r)}"
                f"C{nombre(cx + k)} {nombre(cy - r)} {nombre(cx + r)} {nombre(cy - k)} {nombre(cx + r)} {nombre(cy)}"
                f"C{nombre(cx + r)} {nombre(cy + k)} {nombre(cx + k)} {nombre(cy + r)} {nombre(cx)} {nombre(cy + r)}"
                f"C{nombre(cx - k)} {nombre(cy + r)} {nombre(cx - r)} {nombre(cy + k)} {nombre(cx - r)} {nombre(cy)}"
                f"C{nombre(cx - r)} {nombre(cy - k)} {nombre(cx - k)} {nombre(cy - r)} {nombre(cx)} {nombre(cy - r)}Z")
    return (f"M{nombre(cx)} {nombre(cy - r)}"
            f"C{nombre(cx - k)} {nombre(cy - r)} {nombre(cx - r)} {nombre(cy - k)} {nombre(cx - r)} {nombre(cy)}"
            f"C{nombre(cx - r)} {nombre(cy + k)} {nombre(cx - k)} {nombre(cy + r)} {nombre(cx)} {nombre(cy + r)}"
            f"C{nombre(cx + k)} {nombre(cy + r)} {nombre(cx + r)} {nombre(cy + k)} {nombre(cx + r)} {nombre(cy)}"
            f"C{nombre(cx + r)} {nombre(cy - k)} {nombre(cx + k)} {nombre(cy - r)} {nombre(cx)} {nombre(cy - r)}Z")

def anneau(cx, cy, r, epaisseur):
    return cercle(cx, cy, r, True) + cercle(cx, cy, r - epaisseur, False)

def soufflet(ouvert_a_droite):
    """Crescendo « < » ou decrescendo « > » : deux traits qui se rejoignent en pointe."""
    pointe, bout, demi_ouverture, demi_epaisseur = 8.0, 94.0, 22.0, 2.1
    pente = demi_ouverture / (bout - pointe)
    vertical = demi_epaisseur * math.sqrt(1 + pente * pente)
    decalage = vertical / pente
    points = [
        (bout, 50 - demi_ouverture - vertical), (bout, 50 - demi_ouverture + vertical),
        (pointe + decalage, 50), (bout, 50 + demi_ouverture - vertical),
        (bout, 50 + demi_ouverture + vertical), (pointe - decalage, 50),
    ]
    if not ouvert_a_droite:
        points = [(100 - x, y) for x, y in points]
    return polygone(points)

ecrire("crescendo", [soufflet(True)], "crescendo")
ecrire("decrescendo", [soufflet(False)], "decrescendo")
ecrire("cercle", [anneau(50, 50, 44, 5.5)], "cercle")
fleche = [(50, 6), (80, 42), (55, 42), (55, 94), (45, 94), (45, 42), (20, 42)]
ecrire("fleche_haut", [polygone(fleche)], "flèche vers le haut")
ecrire("fleche_bas", [polygone([(x, 100 - y) for x, y in reversed(fleche)])], "flèche vers le bas")
# Lunettes (« regarder le chef ») : deux verres, un pont, deux branches.
pont = "M44 50C46 44 54 44 56 50L52.6 51.6C51.6 48.8 48.4 48.8 47.4 51.6Z"
branche_gauche = polygone([(9.6, 52), (3.4, 36), (7.2, 34.6), (13.4, 50.6)])
branche_droite = polygone([(x, y) for x, y in reversed([(100 - x, y) for x, y in [(9.6, 52), (3.4, 36), (7.2, 34.6), (13.4, 50.6)]])])
ecrire("regard", [anneau(28, 56, 17, 5), anneau(72, 56, 17, 5), pont, branche_gauche, branche_droite], "regard (lunettes)")
print("ok")
