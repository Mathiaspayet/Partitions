"""
Repère des annotations sur de vrais PDF (architecture §5.5, §12.12) : contrats/reperes.json et
contrats/pdf/ (reperes.pdf, PDF d'essai, rendus de référence de pypdfium2).
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy
import pypdf
import pypdfium2
from django.conf import settings
from django.test import SimpleTestCase
from PIL import Image

from bibliotheque import geometrie

CONTRATS = Path(settings.PARTITIONS_CONTRATS)
DOSSIER_PDF = CONTRATS / "pdf"
# Même règle que ci/generer_rendus.py : un pixel diffère au-delà de 32 niveaux ; 0,5 % au plus.
SEUIL_NIVEAU = 32
PART_MAX = 0.005


def charger(nom):
    with open(CONTRATS / nom, encoding="utf-8") as flux:
        return json.load(flux)


def boite_encre(image, seuil):
    """Boîte englobante [x0, y0, x1, y1] (pixels, x1 et y1 exclus) des pixels plus sombres que « seuil »."""
    gris = numpy.asarray(image.convert("L"))
    lignes, colonnes = numpy.nonzero(gris < seuil)
    if not len(lignes):
        return None
    return (int(colonnes.min()), int(lignes.min()), int(colonnes.max()) + 1, int(lignes.max()) + 1)


def rendre_page(chemin, index, echelle):
    document = pypdfium2.PdfDocument(str(chemin))
    try:
        page = document[index]
        return page.get_size(), page.render(scale=echelle).to_pil()
    finally:
        document.close()


class ReperesPdfTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("reperes.json")
        cls.chemin = CONTRATS / cls.contrat["fichier"]

    def test_six_pages_et_tous_les_rotate(self):
        pages = self.contrat["pages"]
        self.assertEqual([page["index"] for page in pages], list(range(6)))
        self.assertEqual({page["effectif"]["rotate"] for page in pages}, {0, 90, 180, 270})
        self.assertEqual(len(pypdf.PdfReader(self.chemin).pages), 6)

    def test_boites_lues_par_pypdf_avec_heritage(self):
        lecteur = pypdf.PdfReader(self.chemin)
        for attendu in self.contrat["pages"]:
            with self.subTest(page=attendu["nom"]):
                page = lecteur.pages[attendu["index"]]
                effectif = attendu["effectif"]
                self.assertEqual(geometrie.rotation_pdf(page.rotation), effectif["rotate"])
                self.assertEqual([float(v) for v in page.mediabox], [float(v) for v in effectif["mediabox"]])
                # pypdf recopie dans chaque page les attributs hérités des nœuds /Pages.
                cropbox = page.get("/CropBox")
                if effectif["cropbox"] is None:
                    self.assertIsNone(cropbox)
                else:
                    self.assertEqual([float(v) for v in page.cropbox], [float(v) for v in effectif["cropbox"]])
                visible = geometrie.boite_visible(page.mediabox, page.cropbox)
                self.assertEqual(list(visible), [float(v) for v in attendu["boite_visible"]])
                self.assertEqual(list(geometrie.taille_repere(visible, page.rotation)), attendu["taille_repere"])

    def test_calcul_de_l_export(self):
        # Ce que fait l'export annoté avec pypdf : coins du carré en points PDF -> repère des annotations.
        for attendu in self.contrat["pages"]:
            with self.subTest(page=attendu["nom"]):
                effectif = attendu["effectif"]
                visible = geometrie.boite_visible(effectif["mediabox"], effectif["cropbox"])
                x0, y0, x1, y1 = attendu["carre_pdf"]
                coins = [geometrie.pdf_vers_repere(p, visible, effectif["rotate"]) for p in ((x0, y0), (x1, y1))]
                carre = [min(c[0] for c in coins), min(c[1] for c in coins), max(c[0] for c in coins), max(c[1] for c in coins)]
                self.assertTrue(geometrie.egal(carre, attendu["carre_repere"]), carre)

    def test_rendu_pypdfium2(self):
        tolerance = self.contrat["tolerance_pixels"]
        for echelle in (1.0, 2.5):
            for attendu in self.contrat["pages"]:
                with self.subTest(page=attendu["nom"], echelle=echelle):
                    taille, image = rendre_page(self.chemin, attendu["index"], echelle)
                    for obtenu, valeur in zip(taille, attendu["taille_repere"], strict=True):
                        self.assertAlmostEqual(obtenu, valeur, delta=self.contrat["tolerance_points"])
                    largeur, hauteur = image.size
                    carre = boite_encre(image, 128)
                    x0, y0, x1, y1 = attendu["carre_repere"]
                    for obtenu, valeur in zip(carre, (x0 * largeur, y0 * hauteur, x1 * largeur, y1 * hauteur), strict=True):
                        self.assertLessEqual(abs(obtenu - valeur), tolerance, (carre, attendu["carre_repere"]))
                    # La barre grise (seule encre entre 100 et 200) est en haut, au milieu du repère.
                    gris = numpy.asarray(image.convert("L"))
                    lignes, colonnes = numpy.nonzero((gris > 100) & (gris < 160))
                    barre = (colonnes.min(), lignes.min(), colonnes.max() + 1, lignes.max() + 1)
                    b0, b1, b2, b3 = self.contrat["barre_repere"]
                    for obtenu, valeur in zip(barre, (b0 * largeur, b1 * hauteur, b2 * largeur, b3 * hauteur), strict=True):
                        self.assertLessEqual(abs(obtenu - valeur), tolerance + 1, (barre, self.contrat["barre_repere"]))


def generateur():
    """Le module contrats/outils/generer_pdf_essai.py (hors du projet Django)."""
    chemin = CONTRATS / "outils" / "generer_pdf_essai.py"
    specification = importlib.util.spec_from_file_location("generer_pdf_essai", chemin)
    module = importlib.util.module_from_spec(specification)
    ancien, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # rien d'écrit dans contrats/
    try:
        specification.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = ancien
    return module


class PdfEssaiTests(SimpleTestCase):
    def test_pdf_reproductibles(self):
        """Les PDF et essais.json versionnés sont exactement ceux que produit le générateur."""
        for nom, octets in generateur().tout_fabriquer().items():
            with self.subTest(fichier=nom):
                self.assertEqual((DOSSIER_PDF / nom).read_bytes(), octets, f"relancez contrats/outils/generer_pdf_essai.py ({nom})")

    def test_le_generateur_place_les_reperes_comme_le_contrat(self):
        module = generateur()
        contrat = charger("reperes.json")
        for page, attendu in zip(module.PAGES_REPERES, contrat["pages"], strict=True):
            with self.subTest(page=attendu["nom"]):
                self.assertEqual(page["mediabox"], attendu["pdf"]["mediabox"])
                self.assertEqual(page.get("cropbox"), attendu["pdf"]["cropbox"])
                self.assertEqual(page.get("rotate"), attendu["pdf"]["rotate"])
                self.assertEqual(page.get("herite"), attendu["herite"])
                self.assertEqual(page["carre"], attendu["carre_pdf"])

    def test_rendus_de_reference_a_jour(self):
        index = json.loads((DOSSIER_PDF / "rendus" / "index.json").read_text(encoding="utf-8"))
        attendus = []
        for chemin in sorted(DOSSIER_PDF.glob("*.pdf")):
            document = pypdfium2.PdfDocument(str(chemin))
            try:
                for numero in range(len(document)):
                    image = document[numero].render(scale=index["ppp"] / 72).to_pil()
                    nom = f"{chemin.stem}-p{numero}.png"
                    attendus.append({"pdf": chemin.name, "page": numero, "png": nom, "largeur": image.size[0],
                                     "hauteur": image.size[1]})
                    with self.subTest(rendu=nom):
                        reference = Image.open(DOSSIER_PDF / "rendus" / nom)
                        self.assertEqual(reference.size, image.size)
                        a = numpy.asarray(reference.convert("RGB"), dtype=numpy.int16)
                        b = numpy.asarray(image.convert("RGB"), dtype=numpy.int16)
                        part = float((numpy.abs(a - b).max(axis=2) > SEUIL_NIVEAU).mean())
                        self.assertLessEqual(part, PART_MAX, "relancez ci/generer_rendus.py")
            finally:
                document.close()
        self.assertEqual(index["rendus"], attendus)

    def test_rognage_auto_des_essais_contient_toute_l_encre(self):
        essais = charger("pdf/essais.json")
        for nom, description in essais["fichiers"].items():
            for numero, page in enumerate(description["pages"]):
                with self.subTest(fichier=nom, page=numero):
                    taille, image = rendre_page(DOSSIER_PDF / nom, numero, 1.0)
                    self.assertEqual(list(taille), page["taille"])
                    largeur, hauteur = image.size
                    x0, y0, x1, y1 = boite_encre(image, 200)
                    encre = (x0 / largeur, y0 / hauteur, x1 / largeur, y1 / hauteur)
                    boite = geometrie.boite_page(page)
                    # La boîte englobe l'encre, avec une marge d'au plus 3 % de chaque côté.
                    for cote in range(4):
                        marge = (encre[cote] - boite[cote]) if cote < 2 else (boite[cote] - encre[cote])
                        self.assertGreaterEqual(marge, -0.002, (encre, boite))
                        self.assertLessEqual(marge, 0.03, (encre, boite))

    def test_une_rotation_d_affichage_remet_la_page_scannee_a_l_endroit(self):
        essais = charger("pdf/essais.json")
        pages = essais["fichiers"]["tailles-mixtes.pdf"]["pages"]
        self.assertEqual([page["rotation"] for page in pages], [0, 0, 90, 0])
        # À l'endroit, la page scannée de côté est en paysage, comme la page 2.
        boite = geometrie.boite_vers_lecture(geometrie.boite_page(pages[2]), 90)
        largeur, hauteur = geometrie.taille_lecture(pages[2]["taille"], 90)
        self.assertGreater((boite[2] - boite[0]) * largeur, (boite[3] - boite[1]) * hauteur)
