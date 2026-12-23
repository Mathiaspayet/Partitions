"""
Feuilles doubles fabriquées (aucun test ici) : deux pages côte à côte sur une feuille A3 en paysage, avec ce
qu'on trouve sur les vrais scans (texte de bas en haut dans la pliure, liseré noir, traces au pied).
"""
import io
import re

from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.pdfgen import canvas

A3_PAYSAGE = landscape(A3)
A4_PORTRAIT = A4


def _page(c, x0, x1, hauteur, numero, portees=9):
    """Une page imprimée entre x0 et x1 : numéro, portées et quelques notes."""
    c.setFont("Helvetica", 14)
    c.drawString(x0 + 30, hauteur - 60, f"Page {numero}")
    for rang in range(portees):
        y = hauteur - 110 - rang * 70
        for ligne in range(5):
            c.line(x0 + 30, y - ligne * 5, x1 - 30, y - ligne * 5)
        for note in range(8):
            c.circle(x0 + 60 + note * (x1 - x0 - 110) / 8, y - 5 * (note % 5), 3, fill=1)


def _mot(c, x0, hauteur, texte, corps=12):
    """Une page où il n'y a qu'un mot : « TACET », « V.S. »…"""
    c.setFont("Helvetica", corps)
    c.drawString(x0 + 200, hauteur / 2, texte)


def _conducteur(c, largeur, hauteur, portees=14, trait=0.5):
    """Une seule page posée en paysage : des portées d'un bord à l'autre, avec leurs barres de mesure."""
    c.setLineWidth(trait)
    for rang in range(portees):
        y = hauteur - 90 - rang * 50
        for ligne in range(5):
            c.line(60, y - ligne * 5, largeur - 40, y - ligne * 5)
        for mesure in range(9):
            x = 60 + mesure * (largeur - 100) / 8
            c.line(x, y, x, y - 20)
        for note in range(24):
            x, tete = 80 + note * (largeur - 140) / 24, y - 5 * (note % 5)
            c.circle(x, tete, 2.6, fill=1)
            c.line(x + 2.6, tete, x + 2.6, tete + 15)
    c.setLineWidth(1)


def _orienter(c, taille, tournee):
    """Dessine la feuille à l'endroit sur une page posée de côté : à tourner de « tournee » degrés pour la lire."""
    largeur, hauteur = taille
    c.setPageSize((hauteur, largeur) if tournee in (90, 270) else taille)
    if tournee == 90:
        c.translate(hauteur, 0)
    elif tournee == 180:
        c.translate(largeur, hauteur)
    elif tournee == 270:
        c.translate(0, largeur)
    c.rotate(tournee)


def pdf_feuilles(feuilles, *, taille=A3_PAYSAGE, tournee=0, milieu=0.5, scan=True):
    """
    Un PDF d'une feuille par élément de « feuilles » : (numéro à gauche, numéro à droite), None pour une moitié
    blanche, un texte pour une page où il n'y a que lui ; un entier : une page A4 en portrait, ordinaire ;
    « traverse » ou « conducteur » (ou un nombre de portées, ("conducteur", 2)) : des portées d'un bord à l'autre.
    """
    tampon = io.BytesIO()
    c = canvas.Canvas(tampon, pagesize=taille, invariant=1)
    largeur, hauteur = taille
    for feuille in feuilles:
        if isinstance(feuille, int):
            c.setPageSize(A4_PORTRAIT)
            _page(c, 0, A4_PORTRAIT[0], A4_PORTRAIT[1], feuille)
            c.showPage()
            continue
        _orienter(c, taille, tournee)
        if feuille == "traverse":
            _page(c, 0, largeur, hauteur, 1, portees=int((hauteur - 150) / 70))
            c.showPage()
            continue
        if feuille == "conducteur" or feuille[0] == "conducteur":
            _conducteur(c, largeur, hauteur, *([] if feuille == "conducteur" else feuille[1:]))
            c.showPage()
            continue
        pli = milieu * largeur
        for numero, (x0, x1) in zip(feuille, ((0, pli), (pli, largeur)), strict=True):
            if isinstance(numero, str):
                _mot(c, x0, hauteur, numero)
            elif numero is not None:
                _page(c, x0, x1, hauteur, numero)
        if scan:
            c.setFont("Helvetica", 4)
            c.drawString(largeur * 0.7, hauteur - 10, "Scan 2026 - page numérisée")  # minuscule, en tête
            c.setFillGray(0.1)
            c.rect(0, 0, largeur, 3, fill=1, stroke=0)  # liseré noir du scanner
            c.setFillColorRGB(1, 0.85, 0)
            c.rect(largeur * 0.1, 4, 60, 8, fill=1, stroke=0)  # trace jaune
            c.setFillGray(0)
            c.saveState()  # mention verticale de l'éditeur, tout contre la pliure, à gauche
            c.translate(pli - 14, 90)
            c.rotate(90)
            c.setFont("Helvetica", 5)
            c.drawString(0, 0, "Imprimé avec l'accord de l'éditeur")
            c.restoreState()
        c.showPage()
    c.save()
    return tampon.getvalue()


def scanner(contenu, angle=0.0, *, ppp=150):
    """Le même PDF passé au scanner, posé de travers de « angle » degrés : une image par page, avec du grain."""
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image

    document, images = pdfium.PdfDocument(contenu), []
    for page in document:
        image = page.render(scale=ppp / 72).to_pil().convert("L")
        gris = np.asarray(image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255), dtype=float)
        gris = gris + np.random.default_rng(0).normal(0, 6, gris.shape)
        images.append(Image.fromarray(np.clip(gris, 0, 255).astype("uint8")))
        page.close()
    document.close()
    tampon = io.BytesIO()
    images[0].save(tampon, "PDF", resolution=ppp, save_all=True, append_images=images[1:])
    return tampon.getvalue()


def poser(contenu, *, rotate=None, cropbox=None):
    """Le même PDF avec un /Rotate ou une CropBox sur chaque page."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, NumberObject, RectangleObject

    ecrivain = PdfWriter()
    for page in PdfReader(io.BytesIO(contenu)).pages:
        page = ecrivain.add_page(page)
        if rotate is not None:
            page[NameObject("/Rotate")] = NumberObject(rotate)
        if cropbox is not None:
            page[NameObject("/CropBox")] = RectangleObject(cropbox)
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


def numeros_montres(contenu):
    """Pour chaque page du PDF, les numéros « Page N » que sa partie visible (CropBox) montre."""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(contenu)
    try:
        resultat = []
        for page in document:
            texte = page.get_textpage()
            x0, y0, x1, y1 = page.get_cropbox()
            lu = texte.get_text_bounded(left=x0, bottom=y0, right=x1, top=y1)
            resultat.append([int(n) for n in re.findall(r"Page (\d+)", lu)])
            texte.close()
            page.close()
        return resultat
    finally:
        document.close()


def tailles_montrees(contenu):
    """(largeur, hauteur) en points de chaque page telle qu'elle s'affiche."""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(contenu)
    try:
        return [document.get_page_size(index) for index in range(len(document))]
    finally:
        document.close()
