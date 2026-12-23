"""
Couper une feuille double en deux pages (architecture §5.6.8) : où couper, et fabriquer le PDF.

Certaines éditions donnent deux pages A4 côte à côte sur une feuille A3 en paysage. Sur une tablette, on
n'en lit rien. Le PDF rangé montre alors chaque moitié comme une page.

**Sans perte.** La feuille est copiée DEUX fois telle quelle (rien n'est ré-encodé ni effacé), chaque copie
avec une CropBox qui ne montre que sa moitié. Le contenu, les images et les polices sont partagés entre les
deux copies : le fichier ne double pas de taille, et la feuille entière reste dedans. Le repère des annotations
étant la CropBox (§5.5), la tablette, le lecteur web, les livrets et l'export annoté n'y voient que des pages
ordinaires.

**Où couper.** Dans le repère de lecture (la feuille à l'endroit), au centre de la bande blanche verticale la
plus large entre 40 % et 60 % de la largeur. Une moitié toute blanche (« la page 1 est à droite ») n'est pas
montrée, sauf si la personne y a écrit.

Une feuille n'est coupée que si elle est en paysage et si rien ne traverse son milieu : une partition posée
en paysage, dont les portées vont d'un bord à l'autre, reste entière.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

from bibliotheque import geometrie, transposition

from . import analyse

ZONE = (0.40, 0.60)  # où chercher la pliure, en fraction de la largeur de la feuille
MILIEU = 0.5
MARGE = 0.01  # distance gardée entre la coupe et ce qui est imprimé, quand la bande blanche est large
BANDE_MIN = 0.004  # une bande plus étroite (6 px sur une feuille A3 à 150 ppp) est un simple interstice
GRAIN = 5  # px à 150 ppp : moins d'un millimètre
PAGE_ENTIERE = [0.0, 0.0, 1.0, 1.0]


class FeuilleIllisible(Exception):
    """PDFium n'ouvre pas ce PDF, ou n'affiche pas une de ses pages."""


@dataclass
class Moitie:
    """Une page à montrer : sa boîte (repère §5.5 de la feuille) et ce que l'analyse en dit (§5.3)."""

    boite: list
    vide: bool = False
    rognage: list = None
    coupure: float = None


@dataclass
class Feuille:
    """Ce qu'on fait d'une feuille : les pages à montrer (une seule, entière, si elle n'est pas coupée)."""

    index: int
    rotation: int = 0
    paysage: bool = False
    milieu: float = None  # abscisse de la coupe (repère de lecture) ; None : pas coupée
    moities: list = field(default_factory=list)
    traversee: bool = False  # des portées passent d'une moitié à l'autre : coupée, des notes le seraient

    @property
    def coupee(self):
        return self.milieu is not None


def est_en_paysage(largeur, hauteur, rotation=0):
    """Vrai si la page (taille du repère §5.5) est plus large que haute une fois à l'endroit."""
    largeur, hauteur = geometrie.taille_lecture((largeur, hauteur), rotation)
    return largeur > hauteur


# ---------------------------------------------------------------------------------------------
# Où couper
# ---------------------------------------------------------------------------------------------


def _image_a_l_endroit(page, rotation):
    """La feuille à 150 ppp, en gris, tournée dans le sens de la lecture."""
    return analyse.tourner(analyse._image_page(page, analyse.PPP_ANALYSE), rotation)


def _sans_bruit(binaire):
    """L'encre utile : sans les liserés noirs du scanner ni les grains isolés de moins d'un millimètre."""
    propre = analyse.retirer_bords(binaire)
    etiquettes, nombre = ndimage.label(propre, structure=np.ones((3, 3), dtype=bool))
    if not nombre:
        return propre
    garder = np.zeros(nombre + 1, dtype=bool)
    for numero, (ys, xs) in enumerate(ndimage.find_objects(etiquettes), start=1):
        garder[numero] = ys.stop - ys.start > GRAIN or xs.stop - xs.start > GRAIN
    return garder[etiquettes]


def chercher_milieu(binaire):
    """
    (abscisse de la coupe, vrai si des portées la traversent) pour une feuille à l'endroit (tableau
    booléen). La coupe est au centre de la bande blanche verticale la plus large entre 40 % et 60 % ; une
    bande qui va jusqu'au bord de cette zone (une moitié blanche, une page dont la marge est large) n'a pas de
    vrai centre : on coupe alors au milieu de la feuille, à une marge de ce qui est imprimé.
    """
    hauteur, largeur = binaire.shape
    debut, fin = int(largeur * ZONE[0]), int(largeur * ZONE[1])
    # Tête et pied de feuille : une ligne de texte minuscule ou une trace n'est pas de la musique.
    corps = binaire[int(hauteur * 0.04) : int(hauteur * 0.97), :]
    encre = corps.sum(axis=0)
    # Un texte écrit de bas en haut dans la pliure, une trace fine : à peine quelques pixels par colonne.
    for seuil in (0, int(corps.shape[0] * 0.004)):
        bandes = [(a, b) for a, b in analyse._suites(encre[debut:fin] <= seuil) if b - a >= largeur * BANDE_MIN]
        if bandes:
            a, b = max(bandes, key=lambda bande: (bande[1] - bande[0], -abs((bande[0] + bande[1]) / 2 - (fin - debut) / 2)))
            a, b = debut + a, debut + b
            milieu = (a + b) / 2
            if a <= debut or b >= fin:
                marge = min(MARGE * largeur, (b - a) / 2)
                milieu = min(max(MILIEU * largeur, a + marge), b - marge)
            return round(milieu / largeur, 4), False
    # Pas de bande toute blanche (un texte ou une trace la barre) : celle que l'analyse voit entre les portées.
    milieu = analyse._milieu_de_feuille(binaire, [y for y, *_reste in analyse._lignes_longues(binaire)])
    if milieu is not None:
        return milieu, False
    return MILIEU, _portees_traversent(corps, int(largeur * MILIEU))


def _portees_traversent(corps, x):
    """Vrai si des lignes de portée passent d'un côté à l'autre de l'abscisse x (une seule page, posée en paysage)."""
    demi = max(4, int(corps.shape[1] * 0.03))
    bande = corps[:, max(0, x - demi) : x + demi]
    return int((bande.mean(axis=1) >= 0.95).sum()) >= 5


def est_vide(moitie):
    """
    Une moitié sans rien d'imprimé (tableau booléen d'une demi-feuille, sans bruit). Tolérés : le texte
    minuscule ou les traces en tête, au pied et sur les côtés, et quelques grains dans la page.
    """
    hauteur, largeur = moitie.shape
    corps = moitie[int(hauteur * 0.05) : int(hauteur * 0.95), int(largeur * 0.05) : int(largeur * 0.95)]
    return bool(corps.mean() < 0.0005)


def etudier_feuille(page, index, rotation=0, *, garder=()):
    """
    Que faire de la feuille « page » (pypdfium2), posée à l'endroit par « rotation » (Partie.pages) ?
    « garder » : les points (repère §5.5) où quelqu'un a écrit ; une moitié blanche annotée est gardée.
    Renvoie une Feuille.
    """
    largeur_pt, hauteur_pt = page.get_size()
    feuille = Feuille(index=index, rotation=rotation, paysage=est_en_paysage(largeur_pt, hauteur_pt, rotation))
    if not feuille.paysage:
        feuille.moities = [Moitie(boite=list(PAGE_ENTIERE))]
        return feuille
    image = _image_a_l_endroit(page, rotation)
    binaire = analyse.binariser(image)
    propre = _sans_bruit(binaire)
    milieu, feuille.traversee = chercher_milieu(propre)
    colonne = int(round(milieu * propre.shape[1]))
    tableaux = (propre[:, :colonne], propre[:, colonne:])
    vides = [est_vide(tableau) for tableau in tableaux]
    if feuille.traversee or all(vides):
        feuille.moities = [Moitie(boite=list(PAGE_ENTIERE), vide=all(vides))]
        return feuille
    feuille.milieu = milieu
    for (x0, x1), tableau, vide in zip(((0.0, milieu), (milieu, 1.0)), tableaux, vides):
        boite = geometrie.boite_depuis_lecture((x0, 0.0, x1, 1.0), rotation)
        if vide and not any(_dedans(point, boite) for point in garder):
            continue
        moitie = Moitie(boite=[round(v, 6) for v in boite], vide=vide)
        if not vide:
            moitie.rognage, moitie.coupure = _reglages_de(tableau, binaire, x0, x1, rotation)
        feuille.moities.append(moitie)
    return feuille


def _dedans(point, boite):
    return boite[0] <= point[0] <= boite[2] and boite[1] <= point[1] <= boite[3]


def _reglages_de(propre, binaire, x0, x1, rotation):
    """
    rognage_auto (§5.6.7, repère §5.5 de la page montrée) et coupure_auto (repère de lecture) d'une
    moitié. Le rognage part de l'encre sans bruit : une trace dans la marge du scan ne doit pas l'élargir.
    """
    rognage = analyse.rognage_auto(propre)
    if rognage is not None:
        rognage = [round(v, 4) for v in geometrie.boite_depuis_lecture(rognage, rotation)]
    largeur = binaire.shape[1]
    moitie = binaire[:, int(round(x0 * largeur)) : int(round(x1 * largeur))]
    return rognage, analyse.coupure(moitie, analyse.detecter_portees(moitie))


def etudier(chemin_pdf, debut, fin, *, rotations, doubles=(), formats=(), garder=None, relire=None):
    """
    Les feuilles à couper parmi les pages debut..fin d'un PDF : {index: Feuille}, seulement celles qui le
    sont vraiment. Une page en paysage est coupée si son format est celui d'une feuille reconnue double
    (« doubles » : index dans le PDF ; « formats » : tailles en points relevées ailleurs) : la première
    feuille d'une partie, dont la moitié gauche est blanche, n'est pas reconnue mais accompagne les autres.
    Sans aucune feuille reconnue (la personne le demande quand même) : toutes les pages en paysage.

    rotations : {index: rotation d'affichage} ; garder : {index: [points annotés]} (etudier_feuille) ;
    relire(index) (facultatif) : le sens relu d'une feuille que l'analyse avait retournée. Coupée à l'envers,
    ses deux pages seraient dans le mauvais ordre.
    """
    import pypdfium2 as pdfium

    feuilles = {}
    try:
        document = pdfium.PdfDocument(str(chemin_pdf))
    except pdfium.PdfiumError as erreur:
        raise FeuilleIllisible(str(erreur)) from erreur
    try:
        tailles = {index: document.get_page_size(index) for index in range(debut, fin + 1)}
        voulus = [*formats, *(tailles[index] for index in doubles if index in tailles)]
        for index, taille in tailles.items():
            rotation = rotations.get(index) or 0
            if not est_en_paysage(*taille, rotation) or (voulus and not any(transposition.meme_format(taille, v) for v in voulus)):
                continue
            if rotation and relire is not None:
                rotation = relire(index)
            page = document[index]
            try:
                feuille = etudier_feuille(page, index, rotation, garder=(garder or {}).get(index, ()))
            finally:
                page.close()
            if feuille.coupee:
                feuilles[index] = feuille
    except pdfium.PdfiumError as erreur:
        raise FeuilleIllisible(str(erreur)) from erreur
    finally:
        document.close()
    return feuilles


def pages_coupees(pages, feuilles, debut=0):
    """
    Partie.pages (§5.3) de la version coupée, dans l'ordre des pages du PDF : « pages » (réglages des
    feuilles) et « feuilles » (etudier(), index dans le PDF dont la partie commence à « debut »). Chaque page
    porte « decoupe », même celles qui restent entières.
    """
    resultat = []
    for index, page in enumerate(pages):
        feuille = feuilles.get(debut + index)
        if feuille is None:
            resultat.append({**page, "decoupe": {"page": index, "boite": list(PAGE_ENTIERE)}})
            continue
        for moitie in feuille.moities:
            resultat.append(
                {
                    "rotation": feuille.rotation,
                    "rognage": None,
                    "rognage_auto": moitie.rognage,
                    "coupure": None,
                    "coupure_auto": moitie.coupure,
                    "decoupe": {"page": index, "boite": list(moitie.boite)},
                }
            )
    return resultat


# ---------------------------------------------------------------------------------------------
# Le PDF
# ---------------------------------------------------------------------------------------------


def boite_en_points(boite, visible, rotate):
    """Une boîte du repère §5.5 de la feuille -> CropBox [x0, y0, x1, y1] en points PDF."""
    a = geometrie.repere_vers_pdf((boite[0], boite[1]), visible, rotate)
    b = geometrie.repere_vers_pdf((boite[2], boite[3]), visible, rotate)
    return [round(v, 3) for v in (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))]


def montrer(page, boite):
    """Ne montre plus de « page » (pypdf) que « boite » (repère §5.5) : seule sa CropBox change."""
    from pypdf.generic import NameObject, RectangleObject

    if list(boite) == PAGE_ENTIERE:
        return
    media = [float(v) for v in page.mediabox]
    crop = [float(v) for v in page.cropbox]
    visible = geometrie.boite_visible(media, crop)
    rectangle = RectangleObject(boite_en_points(boite, visible, page.rotation))
    page[NameObject("/CropBox")] = rectangle
    # TrimBox, BleedBox et ArtBox (feuille entière) sortiraient de la CropBox : elles ne disent plus rien de vrai.
    for nom in ("/TrimBox", "/BleedBox", "/ArtBox"):
        if nom in page:
            del page[nom]
