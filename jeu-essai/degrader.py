#!/usr/bin/env python3
"""
Variantes « scannées » des PDF du jeu d'essai (architecture §13), calculées à la demande, graine fixe.

- scan300 : 300 ppp en niveaux de gris, inclinaison de ±1°, bruit (σ 6), JPEG qualité 85 ;
- scan200_degrade : 200 ppp, inclinaison de ±2,5°, flou (0,8), bruit (σ 15), JPEG qualité 60,
  bord noir de scanner, 3 pages tournées à 180° et 1 à 90°.

Chaque page devient une image JPEG insérée telle quelle dans un PDF (img2pdf), comme le produit
un scanner : il n'y a plus aucun texte dans le PDF, la lecture passe par l'OCR.

Usage en ligne de commande (pour regarder les variantes) :

    python jeu-essai/degrader.py jeu-essai/pdf/harmonie-40p.pdf scan300 /tmp/harmonie-scan300.pdf

Depuis Python : degrader(octets_pdf, variante, graine) -> (octets_pdf, rotations) où rotations donne,
pour chaque page, la rotation horaire à appliquer pour la lire (0, 90, 180 ou 270).
"""
import io
import random
import sys
import zlib

VARIANTES = {
    "scan300": {"ppp": 300, "inclinaison": 1.0, "flou": 0.0, "bruit": 6.0, "qualite": 85, "bord": False,
                "pages_180": 0, "pages_90": 0},
    "scan200_degrade": {"ppp": 200, "inclinaison": 2.5, "flou": 0.8, "bruit": 15.0, "qualite": 60, "bord": True,
                        "pages_180": 3, "pages_90": 1},
}

VERSION = 1  # à changer si le calcul des variantes change (invalide les caches)


def graine_de(nom, variante):
    """Graine fixe tirée du nom du fichier et de la variante."""
    return zlib.crc32(f"{nom}:{variante}:{VERSION}".encode("utf-8"))


def _bord_noir(image, rng):
    """Bande noire irrégulière sur un ou deux bords (couvercle du scanner mal fermé)."""
    from PIL import ImageDraw

    dessin = ImageDraw.Draw(image)
    largeur, hauteur = image.size
    cotes = rng.sample(["gauche", "droite", "haut", "bas"], 2)
    for cote in cotes:
        epaisseur = int(rng.uniform(0.008, 0.02) * min(largeur, hauteur))
        gris = rng.randint(10, 40)
        if cote == "gauche":
            dessin.rectangle([0, 0, epaisseur, hauteur], fill=gris)
        elif cote == "droite":
            dessin.rectangle([largeur - epaisseur, 0, largeur, hauteur], fill=gris)
        elif cote == "haut":
            dessin.rectangle([0, 0, largeur, epaisseur], fill=gris)
        else:
            dessin.rectangle([0, hauteur - epaisseur, largeur, hauteur], fill=gris)


def degrader_page(image, reglages, rng, rotation=0):
    """Une image Pillow « L » de page -> octets JPEG de la page scannée."""
    import numpy as np
    from PIL import Image, ImageFilter

    angle = rng.uniform(-reglages["inclinaison"], reglages["inclinaison"])
    image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255, expand=False)
    if reglages["flou"]:
        image = image.filter(ImageFilter.GaussianBlur(reglages["flou"]))
    # Papier légèrement gris et encre pas tout à fait noire, puis bruit gaussien.
    tableau = np.asarray(image, dtype=np.float32)
    tableau = 18 + tableau * (232 - 18) / 255
    generateur = np.random.default_rng(rng.randrange(2**32))
    tableau += generateur.normal(0, reglages["bruit"], tableau.shape).astype(np.float32)
    image = Image.fromarray(np.clip(tableau, 0, 255).astype(np.uint8), "L")
    if reglages["bord"]:
        _bord_noir(image, rng)
    if rotation:
        # La page a été posée à l'envers ou de côté sur le scanner : il faut la tourner de
        # « rotation » degrés dans le sens horaire pour la lire, donc l'image est tournée dans l'autre sens.
        image = image.rotate(rotation, expand=True)
    sortie = io.BytesIO()
    image.save(sortie, "JPEG", quality=reglages["qualite"], dpi=(reglages["ppp"], reglages["ppp"]))
    return sortie.getvalue()


def degrader(octets_pdf, variante, graine):
    """Renvoie (octets du PDF scanné, rotation à appliquer pour lire chaque page)."""
    import img2pdf
    import pypdfium2 as pdfium

    reglages = VARIANTES[variante]
    rng = random.Random(graine)
    document = pdfium.PdfDocument(octets_pdf)
    try:
        nb = len(document)
        rotations = [0] * nb
        indices = list(range(nb))
        rng.shuffle(indices)
        for i in indices[: min(reglages["pages_180"], nb)]:
            rotations[i] = 180
        for i in indices[reglages["pages_180"]: reglages["pages_180"] + min(reglages["pages_90"], max(0, nb - 3))]:
            rotations[i] = rng.choice([90, 270])
        jpegs = []
        for i in range(nb):
            image = document[i].render(scale=reglages["ppp"] / 72, grayscale=True).to_pil().convert("L")
            jpegs.append(degrader_page(image, reglages, rng, rotations[i]))
    finally:
        document.close()
    ppp = reglages["ppp"]
    octets = img2pdf.convert(jpegs, layout_fun=img2pdf.get_fixed_dpi_layout_fun((ppp, ppp)))
    return octets, rotations


def main():
    if len(sys.argv) != 4 or sys.argv[2] not in VARIANTES:
        sys.exit(f"Usage : degrader.py <source.pdf> <{'|'.join(VARIANTES)}> <sortie.pdf>")
    source, variante, sortie = sys.argv[1:]
    from pathlib import Path

    octets, rotations = degrader(Path(source).read_bytes(), variante, graine_de(Path(source).stem, variante))
    Path(sortie).write_bytes(octets)
    print(f"{sortie} : {len(rotations)} pages, rotations {rotations}")


if __name__ == "__main__":
    main()
