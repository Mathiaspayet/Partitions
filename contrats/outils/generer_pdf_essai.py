"""
Fabrique les PDF d'essai de contrats/pdf/ (architecture §5.3, §5.5 et §12.12) et leur description
contrats/pdf/essais.json :

- reperes.pdf : le contrat du repère des annotations (attendus dans contrats/reperes.json) ;
  6 pages en /Rotate 0, 90, 180, 270, dont 2 avec une CropBox décalée, puis une MediaBox hors de
  l'origine avec une CropBox qui la dépasse, et une page qui hérite son /Rotate et sa CropBox d'un
  nœud /Pages (MediaBox écrite à l'envers). Chaque page porte un carré noir et une barre grise en haut
  au milieu du repère.
- partie-essai.pdf : une partie de 3 pages (portées, notes), marges blanches, deuxième page décalée
  comme un scan, dernière page courte : rognage automatique, échelle commune, demi-page.
- tailles-mixtes.pdf : pages de tailles différentes (A4 portrait, A4 paysage, page scannée de côté
  qui demande une rotation d'affichage de 90°, carte « format marche »).

Les PDF sont écrits à la main (aucune date, aucun identifiant, flux non compressés) : le résultat est
identique octet pour octet d'une machine à l'autre, et un test du serveur le vérifie. Seule la police
Helvetica (une des 14 polices standard, non incorporée) est utilisée pour les titres.

Utilisation, depuis la racine du dépôt :
    python -I contrats/outils/generer_pdf_essai.py            (écrit dans contrats/pdf/)
    python ci/generer_rendus.py                                (refait les PNG de référence)
"""
import json
import os
import sys

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "pdf")


def nombre(valeur):
    """Nombre écrit de façon stable : au plus 3 décimales, sans zéros inutiles."""
    texte = f"{valeur:.3f}".rstrip("0").rstrip(".")
    return "0" if texte in ("-0", "") else texte


def nombres(*valeurs):
    return " ".join(nombre(v) for v in valeurs)


# ---------------------------------------------------------------------------
# Écriture d'un PDF
# ---------------------------------------------------------------------------


class Pdf:
    """Un PDF minimal : catalogue, arbre des pages (un sous-nœud possible pour l'héritage), pages."""

    def __init__(self):
        self.objets = [None, None]  # 1 = catalogue, 2 = racine des pages
        self.racine = []  # pages (ou sous-nœud) directement sous la racine
        self.police = None

    def ajouter(self, contenu):
        self.objets.append(contenu)
        return len(self.objets)

    def numero_police(self):
        if self.police is None:
            self.police = self.ajouter(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        return self.police

    def page(self, flux, *, mediabox=None, cropbox=None, rotate=None, parent=None, texte=False):
        """Ajoute une page ; « parent » = numéro d'un sous-nœud créé par sous_noeud()."""
        donnees = flux.encode("latin-1")
        contenu = self.ajouter(b"<< /Length %d >>\nstream\n" % len(donnees) + donnees + b"\nendstream")
        morceaux = [f"/Type /Page /Parent {parent or 2} 0 R"]
        if mediabox is not None:
            morceaux.append(f"/MediaBox [{nombres(*mediabox)}]")
        if cropbox is not None:
            morceaux.append(f"/CropBox [{nombres(*cropbox)}]")
        if rotate is not None:
            morceaux.append(f"/Rotate {rotate}")
        ressources = f"<< /Font << /F1 {self.numero_police()} 0 R >> >>" if texte else "<< >>"
        morceaux.append(f"/Resources {ressources} /Contents {contenu} 0 R")
        numero = self.ajouter(("<< " + " ".join(morceaux) + " >>").encode("latin-1"))
        if parent is None:
            self.racine.append(numero)
        else:
            self.objets[parent - 1]["enfants"].append(numero)
        return numero

    def sous_noeud(self, attributs):
        """Nœud /Pages intermédiaire dont les pages héritent « attributs » (/Rotate, /CropBox…)."""
        numero = self.ajouter({"attributs": attributs, "enfants": []})
        self.racine.append(numero)
        return numero

    def octets(self):
        objets = list(self.objets)
        objets[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        total = 0
        for numero, objet in enumerate(objets, 1):
            if isinstance(objet, dict):
                enfants = " ".join(f"{e} 0 R" for e in objet["enfants"])
                objets[numero - 1] = (
                    f"<< /Type /Pages /Parent 2 0 R /Kids [{enfants}] /Count {len(objet['enfants'])} "
                    f"{objet['attributs']} >>"
                ).encode("latin-1")
                total += len(objet["enfants"])
        total += sum(1 for numero in self.racine if not isinstance(self.objets[numero - 1], dict))
        enfants = " ".join(f"{e} 0 R" for e in self.racine)
        objets[1] = f"<< /Type /Pages /Kids [{enfants}] /Count {total} >>".encode("latin-1")

        sortie = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        positions = []
        for numero, objet in enumerate(objets, 1):
            positions.append(len(sortie))
            sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
        xref = len(sortie)
        sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
        for position in positions:
            sortie += f"{position:010d} 00000 n \n".encode()
        sortie += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(sortie)


# ---------------------------------------------------------------------------
# Dessin (avec la boîte englobante de ce qui est tracé, pour décrire les pages)
# ---------------------------------------------------------------------------


class Dessin:
    """
    Flux de contenu d'une page. Les coordonnées passent par transformer() (décalage d'un scan, page
    dessinée de côté), et la boîte englobante de l'encre est tenue à jour (en points PDF).
    """

    def __init__(self, transformer=None):
        self.operations = []
        self.transformer = transformer or (lambda x, y: (x, y))
        self.boite = None
        self.boites_systemes = []

    def _englober(self, *points):
        for x, y in points:
            x, y = self.transformer(x, y)
            if self.boite is None:
                self.boite = [x, y, x, y]
            else:
                self.boite = [min(self.boite[0], x), min(self.boite[1], y), max(self.boite[2], x), max(self.boite[3], y)]

    def _p(self, x, y):
        return nombres(*self.transformer(x, y))

    def gris(self, niveau):
        self.operations.append(f"{nombre(niveau)} g {nombre(niveau)} G")

    def trait(self, x0, y0, x1, y1, epaisseur):
        self.operations.append(f"{nombre(epaisseur)} w {self._p(x0, y0)} m {self._p(x1, y1)} l S")
        demi = epaisseur / 2
        self._englober((min(x0, x1) - demi, min(y0, y1) - demi), (max(x0, x1) + demi, max(y0, y1) + demi))

    def rectangle(self, x0, y0, x1, y1, englober=True):
        coins = [self.transformer(x0, y0), self.transformer(x1, y1)]
        gauche, bas = min(c[0] for c in coins), min(c[1] for c in coins)
        droite, haut = max(c[0] for c in coins), max(c[1] for c in coins)
        self.operations.append(f"{nombres(gauche, bas, droite - gauche, haut - bas)} re f")
        if englober:
            self._englober((x0, y0), (x1, y1))

    def ellipse(self, cx, cy, rx, ry):
        k = 0.5523  # approximation du cercle par quatre courbes de Bézier
        points = [
            (cx + rx, cy), (cx + rx, cy + k * ry), (cx + k * rx, cy + ry), (cx, cy + ry),
            (cx - k * rx, cy + ry), (cx - rx, cy + k * ry), (cx - rx, cy),
            (cx - rx, cy - k * ry), (cx - k * rx, cy - ry), (cx, cy - ry),
            (cx + k * rx, cy - ry), (cx + rx, cy - k * ry), (cx + rx, cy),
        ]  # fmt: skip
        morceaux = [f"{self._p(*points[0])} m"]
        for i in range(1, 13, 3):
            morceaux.append(f"{self._p(*points[i])} {self._p(*points[i + 1])} {self._p(*points[i + 2])} c")
        self.operations.append(" ".join(morceaux) + " f")
        self._englober((cx - rx, cy - ry), (cx + rx, cy + ry))

    def texte(self, x, y, taille, contenu):
        """Texte horizontal (Helvetica) ; la boîte englobante est estimée (0,55 × taille par caractère)."""
        a, b = self.transformer(0, 0), self.transformer(1, 0)
        c, d = (b[0] - a[0], b[1] - a[1]), None
        d = (-c[1], c[0])  # vecteur « vers le haut » de la ligne
        ox, oy = self.transformer(x, y)
        echappe = contenu.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.operations.append(
            f"BT /F1 {nombre(taille)} Tf {nombres(c[0], c[1], d[0], d[1], ox, oy)} Tm ({echappe}) Tj ET"
        )
        self._englober((x, y - 0.22 * taille), (x + 0.55 * taille * len(contenu), y + 0.75 * taille))

    def flux(self):
        return "\n".join(self.operations)


class Alea:
    """Générateur pseudo-aléatoire à graine fixe (même suite partout)."""

    def __init__(self, graine):
        self.etat = graine

    def entier(self, n):
        self.etat = (self.etat * 1103515245 + 12345) % 2**31
        return (self.etat >> 8) % n


def systeme(dessin, x0, x1, y_haut, alea, interligne=7.0, retrait=0.0):
    """Une portée de 5 lignes avec clé, barres de mesure et notes ; renvoie sa boîte englobante."""
    avant = dessin.boite
    dessin.boite = None
    x0 += retrait
    dessin.gris(0)
    for ligne in range(5):
        y = y_haut - ligne * interligne
        dessin.trait(x0, y, x1, y, 0.8)
    y_bas = y_haut - 4 * interligne
    dessin.rectangle(x0 + 4, y_bas - 5, x0 + 9, y_haut + 5)  # « clé »
    mesures = 4
    largeur = (x1 - x0 - 24) / mesures
    for mesure in range(mesures + 1):
        x = x0 + 24 + mesure * largeur
        dessin.trait(x, y_bas, x, y_haut, 1.0)
    for mesure in range(mesures):
        for temps in range(4):
            x = x0 + 24 + mesure * largeur + (temps + 0.6) * largeur / 4.4
            hauteur = alea.entier(9)  # de la ligne du bas (0) à celle du haut (8), en demi-interlignes
            y = y_bas + hauteur * interligne / 2
            dessin.ellipse(x, y, 3.6, 2.7)
            if hauteur < 4:
                dessin.trait(x + 3.3, y, x + 3.3, y + 3 * interligne, 0.9)
            else:
                dessin.trait(x - 3.3, y, x - 3.3, y - 3 * interligne, 0.9)
    boite = dessin.boite
    dessin.boites_systemes.append(boite)
    if avant is not None:
        dessin.boite = [min(avant[0], boite[0]), min(avant[1], boite[1]), max(avant[2], boite[2]), max(avant[3], boite[3])]
    return boite


# ---------------------------------------------------------------------------
# Description des pages (format de Partie.pages, §5.3)
# ---------------------------------------------------------------------------


def arrondi(valeur):
    return round(valeur, 4) + 0.0


def boite_normalisee(boite_pdf, largeur, hauteur, marge=0.02):
    """Boîte englobante (points PDF, page sans /Rotate) -> rognage automatique (repère §5.5) avec 2 % de marge."""
    x0, y0, x1, y1 = boite_pdf
    return [
        arrondi(max(0.0, x0 / largeur - marge)),
        arrondi(max(0.0, (hauteur - y1) / hauteur - marge)),
        arrondi(min(1.0, x1 / largeur + marge)),
        arrondi(min(1.0, (hauteur - y0) / hauteur + marge)),
    ]


def coupure_entre(systemes, hauteur, numero):
    """Milieu de la bande blanche entre le système « numero » et le suivant (ordonnée du repère)."""
    dessus, dessous = systemes[numero], systemes[numero + 1]
    return arrondi((hauteur - (dessus[1] + dessous[3]) / 2) / hauteur)


def description(taille, rognage_auto, coupure_auto, rotation=0):
    return {"taille": list(taille), "rotation": rotation, "rognage": None, "rognage_auto": rognage_auto,
            "coupure": None, "coupure_auto": coupure_auto}


# ---------------------------------------------------------------------------
# Les trois PDF
# ---------------------------------------------------------------------------

# Pages de reperes.pdf : boîtes et carré noir en points PDF (attendus dans contrats/reperes.json).
PAGES_REPERES = [
    {"mediabox": [0, 0, 600, 800], "carre": [60, 640, 180, 760]},
    {"mediabox": [0, 0, 600, 800], "cropbox": [100, 100, 500, 700], "rotate": 90, "carre": [150, 520, 250, 640]},
    {"mediabox": [0, 0, 600, 800], "cropbox": [50, 200, 550, 800], "rotate": 180, "carre": [100, 680, 200, 740]},
    {"mediabox": [0, 0, 600, 800], "rotate": 270, "carre": [60, 560, 180, 720]},
    {"mediabox": [100, 50, 700, 850], "cropbox": [0, 0, 400, 500], "carre": [130, 410, 190, 455]},
    {"mediabox": [600, 800, 0, 0], "herite": {"rotate": 90, "cropbox": [0, 0, 600, 400]}, "carre": [60, 300, 180, 360]},
]


def _vers_pdf(u, v, boite, rotate):
    """(u, v) du repère des annotations -> point PDF (même calcul que bibliotheque/geometrie.py)."""
    x0, y0, x1, y1 = min(boite[0], boite[2]), min(boite[1], boite[3]), max(boite[0], boite[2]), max(boite[1], boite[3])
    s, t = {0: (u, v), 90: (v, 1 - u), 180: (1 - u, 1 - v), 270: (1 - v, u)}[rotate % 360]
    return (x0 + s * (x1 - x0), y1 - t * (y1 - y0))


def reperes():
    pdf = Pdf()
    noeud = None
    for page in PAGES_REPERES:
        herite = page.get("herite", {})
        rotate = page.get("rotate", herite.get("rotate", 0))
        media = page["mediabox"]
        crop = page.get("cropbox", herite.get("cropbox"))
        if crop is None:
            visible = [min(media[0], media[2]), min(media[1], media[3]), max(media[0], media[2]), max(media[1], media[3])]
        else:
            visible = [max(min(media[0], media[2]), crop[0]), max(min(media[1], media[3]), crop[1]),
                       min(max(media[0], media[2]), crop[2]), min(max(media[1], media[3]), crop[3])]
        dessin = Dessin()
        # Cadre gris clair le long de la partie visible, barre grise en haut au milieu du repère.
        dessin.gris(0.8)
        dessin.operations.append(f"2 w {nombres(visible[0] + 2, visible[1] + 2, visible[2] - visible[0] - 4, visible[3] - visible[1] - 4)} re S")
        dessin.gris(0.55)
        a = _vers_pdf(0.4, 0.03, visible, rotate)
        b = _vers_pdf(0.6, 0.06, visible, rotate)
        dessin.rectangle(a[0], a[1], b[0], b[1], englober=False)
        dessin.gris(0)
        x0, y0, x1, y1 = page["carre"]
        dessin.rectangle(x0, y0, x1, y1, englober=False)
        options = {"mediabox": media}
        if "cropbox" in page:
            options["cropbox"] = page["cropbox"]
        if "rotate" in page:
            options["rotate"] = page["rotate"]
        if herite:
            if noeud is None:
                attributs = f"/Rotate {herite['rotate']} /CropBox [{nombres(*herite['cropbox'])}]"
                noeud = pdf.sous_noeud(attributs)
            options["parent"] = noeud
        pdf.page(dessin.flux(), **options)
    return pdf.octets(), None


def partie_essai():
    """Marche d'essai, Trompette en Sib 2 : 3 pages A4 (595 × 842)."""
    largeur, hauteur = 595, 842
    alea = Alea(20261221)
    pdf = Pdf()
    pages = []
    # Page 1 : titre, instrument, compositeur, 9 systèmes, bande blanche plus large au milieu.
    for numero, (decalage, nb_systemes) in enumerate(((0, 9), (12, 9), (0, 4))):
        dessin = Dessin(lambda x, y, d=decalage: (x + d, y))
        if numero == 0:
            dessin.texte(232, 790, 20, "Marche d'essai")
            dessin.texte(70, 760, 11, "Trompette en Sib 2")
            dessin.texte(420, 760, 10, "Partitions (essai)")
            haut = 720
        else:
            dessin.texte(70, 800, 9, f"Trompette en Sib 2 - Marche d'essai - {numero + 1}")
            haut = 770
        for systeme_numero in range(nb_systemes):
            retrait = 30 if numero == 0 and systeme_numero == 0 else 0
            systeme(dessin, 70, 525, haut, alea, retrait=retrait)
            dernier_haut = haut
            haut -= 92 if systeme_numero == 3 else 70
        if numero == 2:
            dessin.trait(521.5, dernier_haut - 28, 521.5, dernier_haut, 3.0)  # barre finale épaisse
        pdf.page(dessin.flux(), mediabox=[0, 0, largeur, hauteur], texte=True)
        coupure = coupure_entre(dessin.boites_systemes, hauteur, 3) if nb_systemes > 4 else None
        pages.append(description((largeur, hauteur), boite_normalisee(dessin.boite, largeur, hauteur), coupure))
    return pdf.octets(), {
        "titre": "Marche d'essai – Trompette en Sib 2",
        "usage": "Rognage automatique et alignement des bords (page 2 décalée de 12 points comme un scan), "
                 "échelle commune (page 3 plus courte), demi-page (bande blanche plus large au milieu).",
        "pages": pages,
    }


def tailles_mixtes():
    """Pages de tailles différentes, dont une scannée de côté."""
    alea = Alea(4242)
    pdf = Pdf()
    pages = []

    # A4 portrait.
    dessin = Dessin()
    dessin.texte(70, 790, 14, "A4 portrait")
    haut = 750
    for _ in range(6):
        systeme(dessin, 70, 525, haut, alea)
        haut -= 70
    pdf.page(dessin.flux(), mediabox=[0, 0, 595, 842], texte=True)
    pages.append(description((595, 842), boite_normalisee(dessin.boite, 595, 842), None))

    # A4 paysage.
    dessin = Dessin()
    dessin.texte(70, 550, 14, "A4 paysage")
    haut = 510
    for _ in range(5):
        systeme(dessin, 70, 772, haut, alea)
        haut -= 80
    pdf.page(dessin.flux(), mediabox=[0, 0, 842, 595], texte=True)
    pages.append(description((842, 595), boite_normalisee(dessin.boite, 842, 595), None))

    # A4 portrait scanné de côté : la musique (842 × 595 à l'endroit) est dessinée tournée d'un quart de
    # tour vers la gauche ; une rotation d'affichage de 90° (sens horaire) la remet à l'endroit.
    dessin = Dessin(lambda x, y: (595 - y, x))
    dessin.texte(70, 550, 14, "Page scannée de côté")
    haut = 510
    for _ in range(5):
        systeme(dessin, 70, 772, haut, alea)
        haut -= 80
    pdf.page(dessin.flux(), mediabox=[0, 0, 595, 842], texte=True)
    pages.append(description((595, 842), boite_normalisee(dessin.boite, 595, 842), None, rotation=90))

    # Carte « format marche » (14,8 × 10,5 cm).
    dessin = Dessin()
    dessin.texte(30, 270, 11, "Format marche")
    haut = 240
    for _ in range(3):
        systeme(dessin, 30, 390, haut, alea, interligne=5.5)
        haut -= 70
    pdf.page(dessin.flux(), mediabox=[0, 0, 420, 298], texte=True)
    pages.append(description((420, 298), boite_normalisee(dessin.boite, 420, 298), None))

    return pdf.octets(), {
        "titre": "Tailles mélangées",
        "usage": "Échelle commune entre pages de tailles différentes, page à afficher tournée de 90°, petite carte.",
        "pages": pages,
    }


FABRIQUES = {"reperes.pdf": reperes, "partie-essai.pdf": partie_essai, "tailles-mixtes.pdf": tailles_mixtes}


def tout_fabriquer():
    """{nom: octets du PDF} et la description (contenu de essais.json)."""
    fichiers, essais = {}, {}
    for nom, fabrique in FABRIQUES.items():
        octets, description_pdf = fabrique()
        fichiers[nom] = octets
        if description_pdf is not None:
            essais[nom] = description_pdf
    descriptif = {
        "version": 1,
        "description": (
            "PDF d'essai du lecteur (architecture §12.12) et leurs réglages de pages au format de Partie.pages "
            "(§5.3) : « taille » = taille du repère des annotations en points ; rognage_auto = boîte de l'encre "
            "plus 2 % de marge ; coupure_auto = milieu de la bande blanche entre les systèmes 4 et 5. Produits par "
            "contrats/outils/generer_pdf_essai.py ; rendus de référence dans rendus/ (ci/generer_rendus.py)."
        ),
        "fichiers": essais,
    }
    fichiers["essais.json"] = (json.dumps(descriptif, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    return fichiers


def main(dossier):
    os.makedirs(dossier, exist_ok=True)
    for nom, octets in tout_fabriquer().items():
        with open(os.path.join(dossier, nom), "wb") as sortie:
            sortie.write(octets)
        print(f"{nom} : {len(octets)} octets")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DOSSIER)
