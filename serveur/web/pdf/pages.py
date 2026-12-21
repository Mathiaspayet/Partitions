"""
Pose d'une page de partition sur une page A4 (livret, export annoté), sans perte.

La page d'origine n'est jamais ré-encodée ni modifiée : son contenu (vectoriel ou image) est recopié
dans la nouvelle page par pypdf (merge_transformed_page), avec une matrice qui :
1. passe de l'espace du PDF au repère des annotations (§5.5 : CropBox ∩ MediaBox, /Rotate appliqué),
   calculée par bibliotheque.geometrie.pdf_vers_repere ;
2. applique la rotation d'affichage choisie (Partie.pages[i].rotation, §5.3), jamais le rognage ;
3. met la page à l'échelle dans la zone utile de l'A4 (alignée en haut, centrée).

Les annotations sont dessinées par reportlab dans le repère des annotations (web.pdf.dessin), puis
posées par la même matrice (étapes 2 et 3) : elles tombent exactement sur la musique.
"""
from dataclasses import dataclass

from pypdf.generic import NameObject, RectangleObject
from reportlab.lib.pagesizes import A4

from bibliotheque import geometrie

MARGE = 22.0  # points : marges gauche, droite et basse
MARGE_HAUTE = 34.0  # bande de l'en-tête « 3/14 · Titre · Partie · p. 1/2 »


def _ajuster(fonction):
    """Matrice affine (a, b, c, d, e, f) au sens PDF (x' = a·x + c·y + e, y' = b·x + d·y + f) d'une fonction affine."""
    e, f = fonction(0.0, 0.0)
    x1, y1 = fonction(1.0, 0.0)
    x2, y2 = fonction(0.0, 1.0)
    return (x1 - e, y1 - f, x2 - e, y2 - f, e, f)


def composer(m1, m2):
    """m2 ∘ m1 : appliquer m1 puis m2."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a2 * a1 + c2 * b1,
        b2 * a1 + d2 * b1,
        a2 * c1 + c2 * d1,
        b2 * c1 + d2 * d1,
        a2 * e1 + c2 * f1 + e2,
        b2 * e1 + d2 * f1 + f2,
    )


def appliquer(matrice, x, y):
    a, b, c, d, e, f = matrice
    return a * x + c * y + e, b * x + d * y + f


@dataclass
class Placement:
    """Où tombe une page de partition sur la feuille A4."""

    largeur_feuille: float
    hauteur_feuille: float
    boite: tuple  # partie visible, en points PDF (CropBox ∩ MediaBox)
    rotate: int  # /Rotate du PDF
    rotation: int  # rotation d'affichage (§5.3)
    largeur_repere: float  # taille du repère des annotations, en points
    hauteur_repere: float
    echelle: float
    vers_feuille: tuple  # repère des annotations (points, y vers le haut) -> feuille
    contenu_vers_feuille: tuple  # espace du PDF d'origine -> feuille


def boite_et_rotate(page):
    """(boîte visible en points, /Rotate) d'une page pypdf (boîtes et /Rotate hérités résolus par pypdf)."""
    media = [float(v) for v in page.mediabox]
    crop = [float(v) for v in page.cropbox]
    return geometrie.boite_visible(media, crop), geometrie.rotation_pdf(page.rotation)


def placer(page, rotation=0, *, marge_haute=MARGE_HAUTE, marge=MARGE):
    """Calcule le Placement d'une page pypdf sur une feuille A4 (portrait ou paysage selon la page lue)."""
    boite, rotate = boite_et_rotate(page)
    rotation = geometrie.verifier_rotation(rotation)
    largeur_r, hauteur_r = geometrie.taille_repere(boite, rotate)
    largeur_l, hauteur_l = geometrie.taille_lecture((largeur_r, hauteur_r), rotation)
    largeur_a4, hauteur_a4 = A4
    if largeur_l > hauteur_l:
        largeur_a4, hauteur_a4 = hauteur_a4, largeur_a4  # page à l'italienne : feuille en paysage
    zone_l = largeur_a4 - 2 * marge
    zone_h = hauteur_a4 - marge_haute - marge
    echelle = min(zone_l / largeur_l, zone_h / hauteur_l)
    gauche = (largeur_a4 - largeur_l * echelle) / 2
    haut = hauteur_a4 - marge_haute

    def repere_vers_feuille(x, y):
        # (x, y) : points du repère des annotations, y vers le haut -> (u, v) normalisés, puis lecture.
        u, v = x / largeur_r, 1.0 - y / hauteur_r
        lu, lv = geometrie.vers_lecture((u, v), rotation)
        return gauche + lu * largeur_l * echelle, haut - lv * hauteur_l * echelle

    def pdf_vers_feuille(x, y):
        u, v = geometrie.pdf_vers_repere((x, y), boite, rotate)
        return repere_vers_feuille(u * largeur_r, (1.0 - v) * hauteur_r)

    return Placement(
        largeur_feuille=largeur_a4,
        hauteur_feuille=hauteur_a4,
        boite=boite,
        rotate=rotate,
        rotation=rotation,
        largeur_repere=largeur_r,
        hauteur_repere=hauteur_r,
        echelle=echelle,
        vers_feuille=_ajuster(repere_vers_feuille),
        contenu_vers_feuille=_ajuster(pdf_vers_feuille),
    )


def poser(feuille, page, placement):
    """
    Recopie le contenu de « page » (pypdf, lue en mémoire) dans « feuille » (page vierge d'un
    PdfWriter), découpé à la partie visible. La page d'origine n'est modifiée qu'en mémoire : ses
    annotations PDF (liens, formulaires) sont retirées, sa CropBox ramenée à la partie visible.
    """
    if "/Annots" in page:
        del page[NameObject("/Annots")]
    x0, y0, x1, y1 = placement.boite
    page[NameObject("/CropBox")] = RectangleObject([x0, y0, x1, y1])
    feuille.merge_transformed_page(page, placement.contenu_vers_feuille)
