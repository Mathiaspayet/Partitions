"""
Mémoire du worker pendant l'analyse (architecture §3.5, §5.1).

- Photos de téléphone : chaque photo devient une page A4 sans perte (le JPEG est inséré tel quel), et
  aucun rendu de page ne dépasse le plafond de pixels, si grande que soit la page. Sans cela, une photo
  de 12 Mpx à 72 ppp donnait une page de 1,42 m rendue à 300 ppp (212 Mpx, 1,6 Go de mémoire, au-delà
  de la limite du worker), et un en-tête mal lu.
- Gros scans : le document est rouvert toutes les PAGES_PAR_OUVERTURE pages, ce qui vide le cache de
  PDFium (1,7 Mo par page d'un scan à 300 ppp).
"""
import io
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import pypdfium2 as pdfium
from django.test import SimpleTestCase
from PIL import Image

from importation import analyse, services

A4 = (595.3, 841.9)


def photo_de_telephone(largeur=4032, hauteur=3024, *, orientation=None):
    """Un JPEG comme ceux d'un téléphone : 72 ppp notés dans l'EXIF seulement."""
    image = Image.new("RGB", (largeur, hauteur), (235, 235, 230))
    exif = Image.Exif()
    exif[0x011A] = 72.0
    exif[0x011B] = 72.0
    exif[0x0128] = 2
    if orientation:
        exif[0x0112] = orientation
    tampon = io.BytesIO()
    image.save(tampon, "JPEG", quality=70, exif=exif.tobytes())
    return tampon.getvalue()


def taille_page(contenu, index=0):
    document = pdfium.PdfDocument(contenu)
    try:
        return document[index].get_size()
    finally:
        document.close()


class PhotosSurPageA4Tests(SimpleTestCase):
    def ecrire(self, nom, contenu):
        dossier = Path(tempfile.mkdtemp(prefix="partitions-photos-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        chemin = dossier / nom
        chemin.write_bytes(contenu)
        return chemin

    def test_photo_72_ppp_sur_une_page_a4_sans_perte(self):
        octets = photo_de_telephone()
        pdf = services.photos_en_pdf([self.ecrire("IMG_1.jpg", octets)])
        largeur, hauteur = taille_page(pdf)
        self.assertAlmostEqual(largeur, A4[1], delta=1)  # photo en largeur : A4 paysage
        self.assertAlmostEqual(hauteur, A4[0], delta=1)
        self.assertIn(octets, pdf, "Le JPEG est inséré octet pour octet (aucun ré-encodage).")

    def test_photo_tournee_par_l_exif_en_a4_portrait(self):
        octets = photo_de_telephone(orientation=6)
        pdf = services.photos_en_pdf([self.ecrire("IMG_2.jpg", octets)])
        largeur, hauteur = taille_page(pdf)
        self.assertAlmostEqual(largeur, A4[0], delta=1)
        self.assertAlmostEqual(hauteur, A4[1], delta=1)
        self.assertIn(octets, pdf)

    def test_plusieurs_photos_et_png_toutes_en_a4(self):
        png = io.BytesIO()
        Image.new("RGBA", (3000, 4000), (255, 255, 255, 0)).save(png, "PNG")
        chemins = [self.ecrire("IMG_1.jpg", photo_de_telephone(3024, 4032)), self.ecrire("IMG_2.png", png.getvalue())]
        pdf = services.photos_en_pdf(chemins)
        for index in range(2):
            largeur, hauteur = taille_page(pdf, index)
            self.assertAlmostEqual(largeur, A4[0], delta=1)
            self.assertAlmostEqual(hauteur, A4[1], delta=1)

    def test_l_analyse_d_une_photo_reste_sous_le_plafond(self):
        pdf = services.photos_en_pdf([self.ecrire("IMG_1.jpg", photo_de_telephone(5712, 4284))])  # 24 Mpx
        rendus = []
        vrai = analyse._image_page

        def mesurer(page, ppp):
            image = vrai(page, ppp)
            rendus.append(image.width * image.height)
            return image

        with mock.patch.object(analyse, "_image_page", side_effect=mesurer):
            analyse.analyser(self.ecrire("photos.pdf", pdf))
        self.assertTrue(rendus)
        # Une page A4 à 300 ppp : 2480 × 3508 px, soit 8,7 Mpx (au lieu de 425 Mpx avant).
        self.assertLessEqual(max(rendus), 2481 * 3509)


class PlafondDuRenduTests(SimpleTestCase):
    def page_blanche(self, largeur_pt, hauteur_pt):
        from pypdf import PdfWriter

        ecrivain = PdfWriter()
        ecrivain.add_blank_page(width=largeur_pt, height=hauteur_pt)
        tampon = io.BytesIO()
        ecrivain.write(tampon)
        return pdfium.PdfDocument(tampon.getvalue())

    def test_pages_ordinaires_rendues_a_la_resolution_demandee(self):
        self.assertEqual(analyse.ppp_plafonne(*A4, 300), 300)
        self.assertEqual(analyse.ppp_plafonne(1190.6, 1683.8, 300), 300, "Une page A2 à 300 ppp passe encore.")

    def test_page_demesuree_rendue_sous_le_plafond(self):
        document = self.page_blanche(4032, 3024)  # une photo de 12 Mpx à 72 ppp, d'avant la correction
        try:
            page = document[0]
            ppp = analyse.ppp_plafonne(4032, 3024, analyse.PPP_OCR)
            self.assertLess(ppp, analyse.PPP_OCR)
            image = analyse._image_page(page, analyse.PPP_OCR)
            self.assertLessEqual(image.width * image.height, analyse.PIXELS_MAX_RENDU * 1.01)
            self.assertGreater(image.width * image.height, analyse.PIXELS_MAX_RENDU * 0.98)
        finally:
            document.close()


class GrosScanTests(SimpleTestCase):
    """Le cache de PDFium est vidé en cours de route : la mémoire d'un gros scan ne grandit pas avec lui."""

    def test_document_rouvert_toutes_les_n_pages(self):
        from pypdf import PdfWriter

        ecrivain = PdfWriter()
        for _page in range(7):
            ecrivain.add_blank_page(width=200, height=280)
        dossier = Path(tempfile.mkdtemp(prefix="partitions-scan-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        chemin = dossier / "scan.pdf"
        with open(chemin, "wb") as flux:
            ecrivain.write(flux)

        ouverts = []
        vrai = analyse._ouvrir

        def ouvrir(chemin_pdf):
            document = vrai(chemin_pdf)
            ouverts.append(document)
            return document

        with mock.patch.object(analyse, "PAGES_PAR_OUVERTURE", 3), mock.patch.object(analyse, "_ouvrir", side_effect=ouvrir):
            resultat = analyse.analyser(chemin)
        self.assertEqual(len(resultat["pages"]), 7)
        self.assertEqual(len(ouverts), 3, "Ouvert pour les pages 1-3, 4-6 puis 7.")
        self.assertTrue(all(document.raw is None for document in ouverts), "Chaque document a été refermé.")
