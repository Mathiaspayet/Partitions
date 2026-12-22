"""
Rendus de référence des PDF d'essai (architecture §12.12) : chaque page de contrats/pdf/*.pdf est
rendue par pypdfium2 (PDFium, le même moteur qu'Android) dans contrats/pdf/rendus/<nom>-p<n>.png
(n = index de la page, 0 = première), avec l'index contrats/pdf/rendus/index.json.

Ces PNG servent :
- au lecteur Android dans les tests Robolectric/Roborazzi (MoteurPdfImages dessine ces images) ;
- aux tests sur émulateur (moteur seul et chemin du lecteur), qui comparent le rendu réel de PdfRenderer
  à ces PNG par carrés de 4 × 4 pixels (écart de plus de 40 niveaux sur au plus 3 % des carrés, §12.12) ;
- au test du serveur, qui vérifie qu'ils correspondent toujours à ce que rend pypdfium2.

Utilisation, depuis la racine du dépôt (Python du serveur, avec pypdfium2, Pillow et numpy) :
    python ci/generer_rendus.py              refait les PNG et l'index
    python ci/generer_rendus.py --verifier   compare sans rien écrire (code de sortie 1 si écart)

Rendu : 100 pixels par pouce (échelle 100/72), taille = arrondi supérieur de taille × échelle (comme
pypdfium2), fond blanc, annotations du PDF dessinées, page tournée selon son /Rotate. Une page sans
couleur est enregistrée en niveaux de gris.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy
import pypdfium2
from PIL import Image

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_PDF = RACINE / "contrats" / "pdf"
PPP = 100
# Un pixel « diffère » au-delà de 32 niveaux sur 255 ; au plus 0,5 % de pixels différents (même moteur).
SEUIL_NIVEAU = 32
PART_MAX = 0.005


def rendre(chemin_pdf, ppp=PPP):
    """Liste des images (Pillow) des pages d'un PDF, à « ppp » pixels par pouce."""
    document = pypdfium2.PdfDocument(str(chemin_pdf))
    try:
        images = []
        for index in range(len(document)):
            page = document[index]
            image = page.render(scale=ppp / 72, draw_annots=True).to_pil().convert("RGB")
            tableau = numpy.asarray(image)
            if (tableau[..., 0] == tableau[..., 1]).all() and (tableau[..., 1] == tableau[..., 2]).all():
                image = image.convert("L")
            images.append(image)
            page.close()
        return images
    finally:
        document.close()


def part_differente(image_a, image_b):
    """Part des pixels qui diffèrent de plus de SEUIL_NIVEAU (1.0 si les tailles diffèrent)."""
    if image_a.size != image_b.size:
        return 1.0
    a = numpy.asarray(image_a.convert("RGB"), dtype=numpy.int16)
    b = numpy.asarray(image_b.convert("RGB"), dtype=numpy.int16)
    return float((numpy.abs(a - b).max(axis=2) > SEUIL_NIVEAU).mean())


def nom_rendu(chemin_pdf, index):
    return f"{Path(chemin_pdf).stem}-p{index}.png"


def index_des_rendus(dossier_pdf=DOSSIER_PDF):
    """Contenu de rendus/index.json et images à écrire : ({...}, {nom du PNG: image})."""
    rendus, images = [], {}
    for chemin in sorted(Path(dossier_pdf).glob("*.pdf")):
        for index, image in enumerate(rendre(chemin)):
            nom = nom_rendu(chemin, index)
            images[nom] = image
            rendus.append({"pdf": chemin.name, "page": index, "png": nom, "largeur": image.size[0],
                           "hauteur": image.size[1]})
    contenu = {
        "version": 1,
        "description": (
            "Rendus de référence des PDF d'essai par pypdfium2 (ci/generer_rendus.py) : <nom>-p<n>.png, n = index "
            "de la page (0 = première). Taille en pixels = arrondi supérieur de la taille du repère des annotations "
            "(points) × ppp / 72. Comparaison : un pixel diffère au-delà de 32 niveaux sur 255 ; tolérance 0,5 % "
            "des pixels pour pypdfium2, 2 % pour le rendu réel d'Android (§12.12)."
        ),
        "ppp": PPP,
        "rendus": rendus,
    }
    return contenu, images


def main(arguments=None):
    lecteur = argparse.ArgumentParser(description="Rendus de référence des PDF d'essai (contrats/pdf/rendus/).")
    lecteur.add_argument("--verifier", action="store_true", help="comparer sans rien écrire")
    options = lecteur.parse_args(arguments)
    dossier_rendus = DOSSIER_PDF / "rendus"
    contenu, images = index_des_rendus()

    if options.verifier:
        ecarts = []
        ancien = json.loads((dossier_rendus / "index.json").read_text(encoding="utf-8"))
        if ancien["rendus"] != contenu["rendus"]:
            ecarts.append("index.json ne correspond plus aux PDF")
        for nom, image in images.items():
            chemin = dossier_rendus / nom
            if not chemin.exists():
                ecarts.append(f"{nom} manque")
                continue
            part = part_differente(Image.open(chemin), image)
            if part > PART_MAX:
                ecarts.append(f"{nom} : {part:.2%} de pixels différents")
        for ecart in ecarts:
            print(ecart)
        print("Rendus à jour." if not ecarts else "Relancez : python ci/generer_rendus.py")
        return 1 if ecarts else 0

    dossier_rendus.mkdir(exist_ok=True)
    for nom, image in images.items():
        image.save(dossier_rendus / nom, optimize=True)
    (dossier_rendus / "index.json").write_text(json.dumps(contenu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(images)} rendus écrits dans {dossier_rendus.relative_to(RACINE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
