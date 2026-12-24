"""La miniature « titre » (architecture §6.1) : le haut d'une page, sur toute sa largeur imprimée, quelle que soit la page."""
import io
import tempfile
from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen import canvas

from bibliotheque import cadrage, fichiers, miniatures
from bibliotheque.models import Fichier

from .outils import DossiersTemporaires

LARGEUR, HAUTEUR = 595, 842  # une page A4, en points
LICENCE = "This PDF is exclusively licensed to the band and may not be copied or sold. " * 2
MARGE = round(cadrage.MARGE * cadrage.TAILLE[0])  # 15 px


def page_de_musique(dessin, titre, *, x=0, largeur=LARGEUR, hauteur=HAUTEUR, corps=24, cote="Saxophone baryton", couleur=(0, 0, 0)):
    """Une page comme celles des éditeurs : le titre au centre, l'instrument et l'arrangeur sur les côtés, des portées."""
    milieu = x + largeur / 2
    dessin.setFont("Times-Roman", corps)
    dessin.setFillColorRGB(*couleur)
    dessin.drawCentredString(milieu, hauteur - 60, titre)
    dessin.setFillColorRGB(0, 0, 0)
    dessin.setFont("Times-Roman", 11)
    dessin.drawString(x + 40, hauteur - 80, cote)
    dessin.drawRightString(x + largeur - 40, hauteur - 85, "Arr. : Un arrangeur au nom assez long")
    dessin.setLineWidth(0.45)
    for haut in range(int(hauteur) - 130, 60, -70):
        for ligne in range(5):
            dessin.line(x + 40, haut - 5 * ligne, x + largeur - 40, haut - 5 * ligne)
        for note in range(12):
            gauche = x + 60 + note * (largeur - 120) / 12
            dessin.ellipse(gauche, haut - 12, gauche + 6, haut - 7, fill=1)
            dessin.line(gauche + 6, haut - 10, gauche + 6, haut + 8)


def pdf(dessiner, largeur=LARGEUR, hauteur=HAUTEUR):
    """Les octets d'un PDF d'une page, dessinée par dessiner(canvas)."""
    flux = io.BytesIO()
    dessin = canvas.Canvas(flux, pagesize=(largeur, hauteur))
    dessiner(dessin)
    dessin.showPage()
    dessin.save()
    return flux.getvalue()


def rendre(octets, **reglages):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fichier:
        fichier.write(octets)
        fichier.flush()
        return miniatures.rendre_titre(fichier.name, 0, **reglages)


def scan(octets, papier=(255, 255, 255), encre_a=0.0, largeur=900):
    """L'image d'une page scannée : ce papier, et une encre qui n'est pas tout à fait noire."""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fichier:
        fichier.write(octets)
        fichier.flush()
        clair = np.asarray(miniatures.rendre_page(fichier.name, 0, largeur)).astype(float) / 255
    return Image.fromarray(np.uint8((encre_a + (1 - encre_a) * clair) * papier))


def encre(image):
    return np.asarray(image.convert("L")) < 140


def bornes(noir):
    """(haut, bas, gauche, droite) de l'encre, en pixels."""
    rangees, colonnes = np.flatnonzero(noir.any(axis=1)), np.flatnonzero(noir.any(axis=0))
    return int(rangees[0]), int(rangees[-1]), int(colonnes[0]), int(colonnes[-1])


def bande_du_titre(image, bord=0):
    """Les bornes de la première bande d'encre de la miniature ; bord : largeur laissée de côté à gauche et à droite."""
    noir = encre(image)
    noir[:, :bord] = noir[:, image.width - bord :] = False
    rangees = np.flatnonzero(noir.any(axis=1))
    return bornes(noir[: rangees[np.flatnonzero(np.diff(rangees) > 5)[0]] + 1])


class CadrageTests(SimpleTestCase):
    def assert_titre_entier(self, image, largeur_mini=60, bord=0):
        self.assertEqual((image.size, image.mode), (cadrage.TAILLE, "L"))
        haut, bas, gauche, droite = bande_du_titre(image, bord)
        self.assertTrue(8 <= haut <= 30, f"une petite marge au-dessus du titre : {haut}")
        self.assertLess(bas, 120)
        self.assertTrue(gauche >= 8 and droite <= image.width - 8, f"titre rogné : {gauche} à {droite}")
        self.assertGreater(droite - gauche, largeur_mini)
        return haut, bas, gauche, droite

    def assert_marges_regulieres(self, image, ecart=3):
        """Tout ce qui est imprimé, d'un côté à l'autre, avec la même petite marge des deux côtés et en haut."""
        haut, _bas, gauche, droite = bornes(encre(image))
        for marge in (haut, gauche, image.width - 1 - droite):
            self.assertLessEqual(abs(marge - MARGE), ecart, f"haut {haut}, gauche {gauche}, droite {droite}")

    def assert_presque_pareilles(self, une, autre):
        """Au même endroit et à la même taille ; réduites, car une ligne fine décalée d'un pixel fait un grand écart."""
        petites = [np.asarray(image.convert("L").resize((56, 73), Image.Resampling.BOX)).astype(int) for image in (une, autre)]
        self.assertLess(np.abs(petites[0] - petites[1]).mean(), 5)

    def test_toute_la_largeur_imprimee(self):
        """Le titre au milieu, l'instrument et l'arrangeur sur les côtés, puis des portées entières."""
        image = rendre(pdf(lambda d: page_de_musique(d, "Été à l'Étang", corps=32)))
        self.assert_marges_regulieres(image)
        _haut, bas, gauche, droite = self.assert_titre_entier(image, 140, bord=170)
        self.assertLess(abs((gauche + droite) / 2 - image.width / 2), 12, "le titre est au milieu")
        noir = encre(image)
        self.assertTrue(noir[: bas + 40, MARGE - 3 : 100].any() and noir[: bas + 40, -100:].any(), "instrument et arrangeur")
        portees = noir[bas + 1 :].mean(axis=1) > 0.9
        self.assertGreaterEqual(int(portees.sum()), 20, "au moins quatre portées de cinq lignes")

    def test_un_texte_plus_large_que_les_portees_elargit_le_cadre(self):
        image = rendre(pdf(lambda d: page_de_musique(d, "Un très long titre qui dépasse des portées", corps=30)))
        self.assert_titre_entier(image, 500)
        self.assert_marges_regulieres(image)

    def test_un_petit_texte_au_dessus_du_titre_reste_entier(self):
        """« Main theme from… », « Words and Music by… » : juste au-dessus, comme chez les éditeurs."""

        def dessiner(d):
            page_de_musique(d, "LE PRINTEMPS")
            d.setFont("Times-Bold", 10)
            d.drawCentredString(LARGEUR / 2, HAUTEUR - 32, "Main theme from the motion picture")

        image = rendre(pdf(dessiner))
        haut, bas, *_ = self.assert_titre_entier(image, 150)
        self.assertLess(bas - haut, 16, "la première bande est le petit texte, pas le titre")
        self.assert_marges_regulieres(image)

    def test_une_mention_loin_au_dessus_du_titre_est_ecartee(self):
        def dessiner(d):
            page_de_musique(d, "LE PRINTEMPS", hauteur=HAUTEUR - 60)
            d.setFont("Helvetica", 7)
            d.drawCentredString(LARGEUR / 2, HAUTEUR - 20, "Copie de La Formation")

        image = rendre(pdf(dessiner))
        self.assert_presque_pareilles(image, rendre(pdf(lambda d: page_de_musique(d, "LE PRINTEMPS"))))

    def test_un_titre_a_gauche(self):
        def dessiner(d):
            page_de_musique(d, "", cote="")
            d.setFont("Times-Bold", 26)
            d.drawString(40, HAUTEUR - 60, "Titre à gauche")

        _haut, _bas, gauche, _droite = self.assert_titre_entier(rendre(pdf(dessiner)), 140)
        self.assertLessEqual(abs(gauche - MARGE), 4)

    def test_la_mention_de_licence_rouge_disparait(self):
        """À travers le titre et le long de la page, comme les vrais fichiers ; même à côté d'un tampon rouge."""

        def dessiner(d, licence=True, tampon=False):
            page_de_musique(d, "LE PRINTEMPS")
            d.setFillColorRGB(1, 0, 0)
            d.setFont("Helvetica", 6)
            if licence:
                d.drawCentredString(LARGEUR / 2, HAUTEUR - 50, LICENCE)
                d.saveState()
                d.translate(LARGEUR - 12, 200)
                d.rotate(90)
                d.drawString(0, 0, LICENCE)
                d.restoreState()
            if tampon:
                d.rect(120, HAUTEUR - 82, 60, 24, fill=1)

        for tampon in (False, True):
            with self.subTest(tampon=tampon):
                image, sans = (rendre(pdf(lambda d, vue=vue: dessiner(d, vue, tampon))) for vue in (True, False))
                self.assert_marges_regulieres(image)
                ecarts = np.abs(np.asarray(image).astype(int) - np.asarray(sans))
                self.assertLess(float((ecarts > 60).mean()), 0.002, "il n'en reste ni lettre ni ombre")
                self.assertEqual(bool(encre(image)[MARGE : MARGE + 40, 90:140].mean() > 0.4), tampon, "le tampon reste")

    def test_un_titre_en_couleur_reste(self):
        image = rendre(pdf(lambda d: page_de_musique(d, "TITRE ROUGE", couleur=(1, 0, 0))))
        self.assert_titre_entier(image, 140, bord=170)

    def test_le_papier_devient_blanc_et_les_traits_fins_restent(self):
        """Un scan gris ou jauni, à l'encre pâle : papier blanc, et des portées qui se voient une fois réduites."""
        page = pdf(lambda d: page_de_musique(d, "Le Vieux Papier"))
        for papier in ((214, 214, 214), (238, 224, 178), (255, 255, 255)):
            with self.subTest(papier=papier):
                image = cadrage.image_titre(scan(page, papier, encre_a=0.35))
                pixels = np.asarray(image)
                self.assert_marges_regulieres(image)
                self.assertEqual(int(pixels[:8].min()), 255)
                self.assertGreater(float((pixels == 255).mean()), 0.7)
                for largeur, hauteur in ((118, 94), (172, 125)):
                    reduite = image.resize((largeur, round(image.height * largeur / image.width)), Image.Resampling.BOX)
                    bas = np.asarray(reduite)[hauteur // 3 : hauteur, 10:-10]
                    portees = bas.mean(axis=1)
                    self.assertLess(float(portees.min()), 190, f"portées à peine visibles à {largeur} × {hauteur}")
                    self.assertGreater(float(portees.max()), 250, "et du blanc entre elles")

    def test_une_page_deja_noire_n_est_pas_noircie(self):
        """Un trait déjà sombre ne grossit pas : seuls les traits pâles sont foncés."""
        page = Image.new("L", cadrage.TAILLE, 255)
        page.paste(60, (100, 100, 460, 200))
        papier = Image.new("L", (140, 182), 255)
        image = np.asarray(cadrage._composer(page, (0, 0, cadrage.TAILLE[0]), papier))
        self.assertEqual((int(image[150, 280]), int(image[300, 280])), (60, 255))

    def test_le_bord_d_une_feuille_scannee_n_elargit_pas_le_cadre(self):
        """L'ombre du capot tout au bord, ou le trait fin du bord de la feuille près des portées."""
        page = scan(pdf(lambda d: page_de_musique(d, "Le Bord")))
        propre = cadrage.image_titre(page)
        for nom, boite in (("ombre à gauche", (0, 0, 14, 1273)), ("ombre en haut", (0, 0, 900, 12)), ("trait", (872, 0, 875, 1273))):
            with self.subTest(nom):
                sale = page.copy()
                sale.paste((40, 40, 40), boite)
                self.assert_presque_pareilles(cadrage.image_titre(sale), propre)

    def test_une_page_couchee_est_redressee(self):
        def couchee(d):  # il faut la tourner de 90° dans le sens horaire pour la lire
            d.translate(HAUTEUR, 0)
            d.rotate(90)
            page_de_musique(d, "La Couchée")

        droite = rendre(pdf(lambda d: page_de_musique(d, "La Couchée")))
        self.assert_presque_pareilles(rendre(pdf(couchee, HAUTEUR, LARGEUR), rotation=90), droite)

    def test_une_feuille_double_montre_la_page_du_titre(self):
        """Deux pages A4 sur une feuille A3, le titre à gauche, ou à droite dans un livret plié."""

        def double(gauche, droite):
            def dessiner(d):
                page_de_musique(d, gauche)
                page_de_musique(d, droite, x=LARGEUR)

            return pdf(dessiner, 2 * LARGEUR)

        seule = rendre(pdf(lambda d: page_de_musique(d, "La Page une")))
        self.assert_presque_pareilles(rendre(double("La Page une", "")), seule)
        self.assert_presque_pareilles(rendre(double("", "La Page une")), seule)
        self.assert_presque_pareilles(rendre(double("La Page une", "La Page deux"), zone=(0, 500)), seule)
        self.assert_presque_pareilles(rendre(double("La Page deux", "La Page une"), zone=(500, 1000)), seule)

    def test_une_feuille_double_a_moitie_blanche(self):
        page = pdf(lambda d: page_de_musique(d, "La Page une"), 2 * LARGEUR)
        self.assert_presque_pareilles(rendre(page), rendre(pdf(lambda d: page_de_musique(d, "La Page une"))))

    def test_une_page_deja_coupee_par_le_nas_ne_montre_que_sa_moitie(self):
        """§5.6.8 : la moitié est dans le PDF (CropBox) ; l'adresse n'a pas besoin de « zone »."""

        def dessiner(d):
            page_de_musique(d, "La Page une")
            page_de_musique(d, "UNE AUTRE PAGE", x=LARGEUR, corps=30)

        sortie, flux = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf(dessiner, 2 * LARGEUR)))), io.BytesIO()
        sortie.pages[0].cropbox = RectangleObject((0, 0, LARGEUR, HAUTEUR))
        sortie.write(flux)
        self.assert_presque_pareilles(rendre(flux.getvalue()), rendre(pdf(lambda d: page_de_musique(d, "La Page une"))))

    def test_une_page_de_paroles_garde_ses_phrases_entieres(self):
        def dessiner(d):
            d.setFont("Times-Bold", 22)
            d.drawCentredString(LARGEUR / 2, HAUTEUR - 70, "La Ville")
            d.setFont("Times-Roman", 12)
            for numero in range(30):
                d.drawString(50, HAUTEUR - 130 - 18 * numero, "Une phrase qui commence tout à gauche de la page")

        image = rendre(pdf(dessiner))
        self.assert_titre_entier(image)
        self.assertFalse(encre(image)[:, :6].any(), "les phrases ne sont pas coupées à gauche")

    def test_une_page_de_garde_montre_son_titre(self):
        def dessiner(d):
            d.rect(30, 30, LARGEUR - 60, HAUTEUR - 60)
            d.setFont("Times-Bold", 30)
            d.drawCentredString(LARGEUR / 2, HAUTEUR * 0.55, "Marche de printemps")

        noir = encre(rendre(pdf(dessiner)))[:, 60:-60]  # sans le cadre de la page
        self.assertTrue(noir[:90].any() and not noir[:4].any())

    def test_une_page_courte_est_completee_en_blanc(self):
        image = rendre(pdf(lambda d: page_de_musique(d, "Le Carnet", hauteur=300, corps=18), LARGEUR, 300))
        self.assert_titre_entier(image)
        self.assertEqual(image.getpixel((280, 720)), 255)

    def test_une_photo_ombree_un_peu_de_travers(self):
        droite = np.asarray(scan(pdf(lambda d: page_de_musique(d, "La Photo")))).astype(float)
        hauteur, largeur = droite.shape[:2]
        ombre = np.linspace(0.4, 1, largeur)[None, :, None] * np.linspace(1, 0.7, hauteur)[:, None, None]
        photo = Image.fromarray((droite * ombre * (0.95, 0.9, 0.78)).astype("uint8"))
        photo = photo.rotate(1.2, resample=Image.Resampling.BICUBIC, fillcolor=(90, 70, 50))
        image = cadrage.image_titre(photo)
        pixels = np.asarray(image)
        self.assertGreater(int((pixels[:75, 170:390] < 90).sum()), 300, "le titre est en haut du cadre")
        self.assertGreater(float((pixels == 255).mean()), 0.6, "l'ombre a disparu avec le papier")

    def test_un_scan_trame_n_examine_pas_chaque_point(self):
        """Des milliers de points, comparés deux à deux, prenaient une demi-minute ; le titre au milieu reste trouvé."""
        for cote, pas in ((2, 4), (5, 8)):  # plus petits qu'une lettre, puis de la taille d'une lettre
            with self.subTest(cote=cote):
                point = np.zeros((pas, pas), dtype=bool)
                point[:cote, :cote] = True
                encre = np.kron(np.ones((480 // pas, 640 // pas), dtype=bool), point)
                encre[90:150, 180:470] = False
                for lettre in range(8):
                    encre[100:140, 200 + 32 * lettre : 220 + 32 * lettre] = True
                encre = np.vstack([encre, np.zeros((420, 640), dtype=bool)])
                lignes = cadrage._lignes_de_texte(encre, 480)
                self.assertLessEqual(len(lignes), cadrage.MORCEAUX_MAX)
                self.assertLessEqual(sum(len(ligne.hauteurs) for ligne in lignes), 2 * cadrage.MORCEAUX_MAX)
                titre = cadrage._titre(lignes, 640, 480, 640 / cadrage.MM_PETIT_COTE)
                self.assertEqual([(ligne.y0, ligne.corps) for ligne in titre], [(100, 40)])

    def test_aucune_image_ne_fait_echouer_le_cadrage(self):
        hasard = np.random.default_rng(1).integers(0, 255, (900, 700, 3), dtype="uint8")
        images = {
            "blanche": Image.new("RGB", (900, 1273), "white"),
            "noire": Image.new("RGB", (900, 1273)),
            "bruit": Image.fromarray(hasard),
            "un pixel": Image.new("RGB", (1, 1)),
            "ruban": Image.new("L", (3, 2000), 200),
            "transparente": Image.new("RGBA", (400, 500), (0, 0, 0, 0)),
        }
        for nom, image in images.items():
            with self.subTest(nom), self.assertNoLogs("partitions.miniatures", "WARNING"):
                self.assertEqual(cadrage.image_titre(image).size, cadrage.TAILLE)

    def test_un_defaut_du_cadrage_montre_le_haut_de_la_page(self):
        page = Image.new("RGB", (900, 1273), "white")
        page.paste((10, 20, 30), (0, 0, 900, 40))
        with mock.patch.object(cadrage, "_cadrer", side_effect=ZeroDivisionError), self.assertLogs("partitions.miniatures", "WARNING"):
            image = cadrage.image_titre(page)
        self.assertEqual((image.size, image.mode), (cadrage.TAILLE, "L"))
        self.assertEqual((image.getpixel((280, 3)), image.getpixel((280, 300))), (18, 255))


class MiniatureTitreTests(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        contenu = pdf(lambda d: page_de_musique(d, "Le Printemps"))
        chemin = fichiers.ecrire_nouveau("Bibliothèque/Essai/Essai.pdf", contenu)
        self.sha256 = fichiers.sha256_fichier(self.bibliotheque / chemin)
        Fichier.objects.create(sha256=self.sha256, chemin=chemin, taille=len(contenu), mtime=0.0, nb_pages=1)

    def test_rendu_puis_cache(self):
        chemin = miniatures.miniature_titre(self.sha256, 0)
        self.assertEqual(chemin, miniatures.dossier_cache() / self.sha256[:2] / self.sha256 / "0-titre.jpg")
        with Image.open(chemin) as image:
            self.assertEqual((image.format, image.size), ("JPEG", cadrage.TAILLE))
        with mock.patch.object(miniatures, "rendre_titre") as rendu:
            self.assertEqual(miniatures.miniature_titre(self.sha256, 0), chemin)
        rendu.assert_not_called()
        self.assertEqual(miniatures.miniature_titre(self.sha256, 0, 90, (0, 510)).name, "0-titre-r90-z0-510.jpg")

    def test_erreurs(self):
        for page in (-1, 1):
            with self.subTest(page), self.assertRaises(miniatures.PageIntrouvable):
                miniatures.miniature_titre(self.sha256, page)
        with self.assertRaises(Fichier.DoesNotExist):
            miniatures.miniature_titre("0" * 64, 0)


class AdresseTests(SimpleTestCase):
    def test_lire_cadre(self):
        for rotation, zone, attendu in (
            ("", "", (0, None)),
            ("0", "0-1000", (0, None)),
            ("90", "", (90, None)),
            ("270", "490-1000", (270, (490, 1000))),
            ("", "0-510", (0, (0, 510))),
        ):
            with self.subTest(rotation=rotation, zone=zone):
                self.assertEqual(miniatures.lire_cadre(rotation, zone), attendu)
        for rotation, zone in (
            *(("45", ""), ("-90", ""), ("x", "")),
            *(("", zone) for zone in ("510", "510-0", "0-1001", "0-50", "0,5-1", "200-800", "0-513")),
        ):
            with self.subTest(rotation=rotation, zone=zone), self.assertRaises(ValueError):
                miniatures.lire_cadre(rotation, zone)

    def test_premiere_page(self):
        pages = [{"rotation": 0}, {"rotation": 270}]
        for pages_lues, ordre, attendu in (
            (pages, None, (0, 0)),
            (pages, [], (0, 0)),
            (pages, [1, 0, 1], (1, 270)),
            ([{"rotation": 90}], None, (0, 90)),
            ([], None, (0, 0)),
            (None, None, (0, 0)),
            (pages, [7], (7, 0)),  # l'adresse répondra 404, comme pour toute page absente
            ([{"rotation": 45}], None, (0, 0)),
            ([None], ["x"], (0, 0)),
        ):
            with self.subTest(pages=pages_lues, ordre=ordre):
                self.assertEqual(miniatures.premiere_page(pages_lues, ordre), attendu)
